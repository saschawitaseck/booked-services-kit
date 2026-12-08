"""In-memory booking store behind both transports (MCP and plain HTTP).

`faults` switches on one deliberate mistake at a time, so the test suite can
prove the runner catches each rule instead of passing everything.
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from booked_services.rules import AUTH_VALIDITY_DAYS, derived_f, duration, withdrawal_end

CATALOG = json.loads((Path(__file__).parent / "catalog.json").read_text())["offers"]

FAULTS = {
    "naive_withdrawal": "withdrawal deadline = conclusion + 14 calendar days, never rolled past holidays",
    "f_too_early": "final_not_before leaves out the contest window",
    "stale_f": "a reschedule keeps the old final_not_before",
    "no_lapse_clause": "terms say nothing about an instrument that lapses before F",
    "overstated_expiry": "instrument expiry stated as 60 days, past the documented 30-day window",
    "double_hold": "a second hold on a held slot is granted",
    "balance_early": "the balance falls due at booking",
    "no_attendance_source": "no-show terms do not say who records attendance",
    "no_annotations": "tools carry no title or safety hints",
    "write_not_destructive": "place_hold, a write tool, is annotated destructiveHint: false",
}


class Error(Exception):
    pass


class Store:
    def __init__(self, now: str | None = None, faults: set[str] | None = None):
        self._now = datetime.fromisoformat(now) if now else None
        self.faults = faults or set()
        unknown = self.faults - FAULTS.keys()
        if unknown:
            raise ValueError(f"unknown faults: {sorted(unknown)}")
        self.holds: dict[str, dict] = {}
        self.bookings: dict[str, dict] = {}
        self.taken: set[tuple[str, str]] = set()

    def now(self) -> datetime:
        return self._now or datetime.now().astimezone()

    @staticmethod
    def _offer(offer_id: str) -> dict:
        for o in CATALOG:
            if o["offer_id"] == offer_id:
                return o
        raise Error(f"unknown offer_id {offer_id!r}")

    def _slot(self, offer: dict, slot_id: str) -> dict:
        for s in offer["slots"]:
            if s["slot_id"] == slot_id:
                return s
        raise Error(f"unknown slot_id {slot_id!r} for {offer['offer_id']}")

    # ------------------------------------------------------------ reads

    def availability(self) -> dict:
        return {
            "offers": [
                {k: o[k] for k in ("offer_id", "business", "trade", "place", "price")}
                | {"slots": [s for s in o["slots"] if (o["offer_id"], s["slot_id"]) not in self.taken]}
                for o in CATALOG
            ]
        }

    def terms(self, offer_id: str) -> dict:
        o = self._offer(offer_id)
        return {
            k: o[k]
            for k in (
                "offer_id",
                "price",
                "deposit_amount",
                "arrival_window",
                "contest_window",
                "withdrawal",
                "on_instrument_lapse",
                "no_show",
            )
        } | {"instrument_type": (o["instrument"] or {}).get("type")}

    # ------------------------------------------------------------ writes

    def hold(self, offer_id: str, slot_id: str) -> dict:
        o = self._offer(offer_id)
        self._slot(o, slot_id)
        key = (offer_id, slot_id)
        if key in self.taken and "double_hold" not in self.faults:
            raise Error(f"slot {slot_id} is not available")
        self.taken.add(key)
        hold_id = f"hold_{len(self.holds) + 1}"
        h = {
            "hold_id": hold_id,
            "offer_id": offer_id,
            "slot_id": slot_id,
            "expires_at": (self.now() + timedelta(minutes=15)).isoformat(),
        }
        self.holds[hold_id] = h
        return h

    def _record(self, o: dict, slot: dict, concluded_at: datetime, base: dict | None = None) -> dict:
        timing = {
            "starts_at": slot["starts_at"],
            "arrival_window": o["arrival_window"],
            "contest_window": o["contest_window"],
        }
        w = dict(o["withdrawal"])
        if "naive_withdrawal" in self.faults and w["rule"] == "eu-2011-83-art9":
            d = concluded_at.date() + timedelta(days=14)
            w["deadline"] = datetime.combine(
                d + timedelta(days=1), datetime.min.time(), concluded_at.tzinfo
            ).isoformat()
        else:
            end = withdrawal_end(w["rule"], concluded_at, w["jurisdiction"], w["tz"])
            w["deadline"] = end.isoformat() if end else None
        close = datetime.fromisoformat(slot["starts_at"]) + duration(o["arrival_window"]["closes_after"])
        balance_due = concluded_at if "balance_early" in self.faults else close
        price = o["price"]["amount"]
        schedules = [
            {"kind": "deposit", "amount": o["deposit_amount"], "due_at": concluded_at.isoformat()},
            {"kind": "balance", "amount": price - o["deposit_amount"], "due_at": balance_due.isoformat()},
        ]
        instr = None
        if o["instrument"]:
            instr = copy.deepcopy(base["payment"]["instrument"]) if base else None
            if instr is None:
                auth = concluded_at
                days = 60 if "overstated_expiry" in self.faults else AUTH_VALIDITY_DAYS[o["instrument"]["type"]]
                amount = (
                    (price - o["deposit_amount"])
                    if o["instrument"]["backs"] == "balance"
                    else o["no_show"]["fee"]["amount"]
                )
                instr = {
                    "type": o["instrument"]["type"],
                    "amount": amount,
                    "authorized_at": auth.isoformat(),
                    "expires_at": (auth + timedelta(days=days)).isoformat(),
                }
        lapse = None if "no_lapse_clause" in self.faults else o["on_instrument_lapse"]
        no_show = copy.deepcopy(o["no_show"])
        if "no_attendance_source" in self.faults:
            no_show.pop("attendance_recorded_by")
        rec = {
            "offer_id": o["offer_id"],
            "slot_id": slot["slot_id"],
            "concluded_at": concluded_at.isoformat(),
            "price": o["price"],
            "timing": timing,
            "withdrawal": w,
            "payment": {"schedules": schedules, "instrument": instr, "on_instrument_lapse": lapse},
            "no_show": no_show,
        }
        f = derived_f(rec)
        if "f_too_early" in self.faults:
            f = close
        rec["final_not_before"] = f.isoformat()
        return rec

    def convert(self, hold_id: str) -> dict:
        h = self.holds.pop(hold_id, None)
        if h is None:
            raise Error(f"unknown or already converted hold {hold_id!r}")
        if datetime.fromisoformat(h["expires_at"]) < self.now():
            raise Error(f"hold {hold_id} expired at {h['expires_at']}")
        o = self._offer(h["offer_id"])
        local_now = self.now().astimezone(ZoneInfo(o["withdrawal"]["tz"]))
        rec = self._record(o, self._slot(o, h["slot_id"]), local_now)
        rec["booking_id"] = f"bk_{len(self.bookings) + 1}"
        rec["version"] = 1
        self.bookings[rec["booking_id"]] = rec
        return rec

    def reschedule(self, booking_id: str, slot_id: str) -> dict:
        old = self.bookings.get(booking_id)
        if old is None:
            raise Error(f"unknown booking_id {booking_id!r}")
        o = self._offer(old["offer_id"])
        slot = self._slot(o, slot_id)
        if (o["offer_id"], slot_id) in self.taken:
            raise Error(f"slot {slot_id} is not available")
        rec = self._record(o, slot, datetime.fromisoformat(old["concluded_at"]), base=old)
        if "stale_f" in self.faults:
            rec["final_not_before"] = old["final_not_before"]
        rec |= {"booking_id": booking_id, "version": old["version"] + 1, "restated_at": self.now().isoformat()}
        self.taken.discard((o["offer_id"], old["slot_id"]))
        self.taken.add((o["offer_id"], slot_id))
        self.bookings[booking_id] = rec
        return rec
