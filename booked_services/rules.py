"""The lifecycle rules, as pure functions over one booking record.

A booking record is the small, protocol-neutral view described in
`docs/booking-record.md`. Every rule returns a `Result`. Nothing here talks
to a network; the runner fetches records and calls these functions.

The one rule underneath all of them:

    F = max(arrival window close + contest window, withdrawal period end)

F is the earliest instant a booked sale can be final. It is a floor: a stated
F later than the derived one is fine, an earlier one is not. Anything that
moves the arrival window restates F, and every rule that depends on F runs
again on the new version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import holidays

_DUR = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")

# How long an online card authorization can be captured, in days, as Stripe
# documents it (read 8 Dec 2026):
#   https://docs.stripe.com/payments/place-a-hold-on-a-payment-method  (standard: 7 days online, Visa and Mastercard)
#   https://docs.stripe.com/payments/extended-authorization  (extended: Mastercard 30 days, all merchant categories,
#       not Maestro or Cirrus; Visa 30 days for lodging, vehicle rental and cruise lines, and for other
#       categories with an extra fee)
# Stripe itself says to read `capture_before` on the charge for the real window, because these rules change.
# Other processors, card-present payments and other countries differ.
AUTH_VALIDITY_DAYS = {
    "visa_online_authorization": 7,
    "visa_extended_authorization": 30,
    "mastercard_online_authorization": 7,
    "mastercard_extended_authorization": 30,
}


@dataclass
class Result:
    rule: str
    ok: bool
    detail: str
    data: dict = field(default_factory=dict)


def duration_parts(s: str) -> tuple[int, timedelta]:
    """(days, exact time part). Days are kept apart from hours because a day is a
    calendar day, not always 24 hours (see add_calendar)."""
    m = _DUR.match(s or "")
    if not m or s == "P":
        raise ValueError(f"unsupported ISO 8601 duration {s!r}")
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d, timedelta(hours=h, minutes=mi, seconds=se)


def duration(s: str) -> timedelta:
    m = _DUR.match(s or "")
    if not m or s == "P":
        raise ValueError(f"unsupported ISO 8601 duration {s!r}")
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return timedelta(days=d, hours=h, minutes=mi, seconds=se)


def instant(s: str) -> datetime:
    """An RFC 3339 instant. A value without a UTC offset is not an instant."""
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        raise ValueError(f"{s!r} has no UTC offset, so it is not an instant")
    return dt


def is_instant(s) -> bool:
    try:
        instant(s)
        return True
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------- withdrawal


def _public_holidays(jurisdiction: str, years: list[int]) -> set[date]:
    country, _, subdiv = jurisdiction.partition("-")
    return set(holidays.country_holidays(country, subdiv=subdiv or None, years=years))


def withdrawal_end(rule: str, concluded_at: datetime, jurisdiction: str, tz: str) -> datetime | None:
    """End of the withdrawal period, as an exclusive instant (the first moment
    the buyer can no longer withdraw). None when the rule gives no right.

    eu-2011-83-art9  Directive 2011/83/EU Art. 9(1)-(2)(a): 14 days from the
                     conclusion of a service contract. Reg. (EEC, Euratom)
                     1182/71 Art. 3(1): the day of conclusion is not counted;
                     Art. 3(4): a period ending on a Saturday, Sunday or public
                     holiday runs to the end of the next working day.
    us-16cfr429      16 CFR 429.1(a): until midnight of the third business day
                     after the transaction; 429.0(f): every day except Sunday
                     and federal holidays counts, so Saturdays count.
    none             no statutory withdrawal (for example EU Art. 16(l):
                     leisure services booked for a specific date).
    """
    if rule == "none":
        return None
    zone = ZoneInfo(tz)
    day = concluded_at.astimezone(zone).date()
    hol = _public_holidays(jurisdiction, [day.year, day.year + 1])
    if rule == "eu-2011-83-art9":
        d = day + timedelta(days=14)
        while d.weekday() >= 5 or d in hol:
            d += timedelta(days=1)
    elif rule == "us-16cfr429":
        d, counted = day, 0
        while counted < 3:
            d += timedelta(days=1)
            if d.weekday() != 6 and d not in hol:
                counted += 1
    else:
        raise ValueError(f"unknown withdrawal rule {rule!r}")
    return datetime.combine(d + timedelta(days=1), time(0), zone)


# ---------------------------------------------------------------- F


def window_close(timing: dict) -> datetime:
    return instant(timing["starts_at"]) + duration(timing["arrival_window"]["closes_after"])


def resolve_wall(wall: datetime, zone: ZoneInfo) -> datetime:
    """The instant of a naive wall-clock time in `zone`, resolved like Temporal's
    ZonedDateTime with disambiguation "compatible" (the default): a wall time that
    occurs twice (clocks go back) takes the earlier instant; a wall time that never
    occurs (clocks go forward) is read with the offset in effect before the change,
    which moves it forward by the gap.
    https://tc39.es/proposal-temporal/docs/zoneddatetime.html#disambiguation
    Python's PEP 495 fold is not consulted here: both candidate offsets are tried, so the
    result does not depend on the fold of `wall`.
    """
    as_utc = wall.replace(tzinfo=UTC)
    # Offsets in effect within a day on either side. No zone changes its offset twice
    # within 24 hours, so this sees both sides of any gap or overlap.
    offsets = {(as_utc + timedelta(hours=h)).astimezone(zone).utcoffset() for h in range(-24, 25)}
    valid = {as_utc - o for o in offsets if (as_utc - o).astimezone(zone).replace(tzinfo=None) == wall}
    if valid:
        return min(valid)  # one instant, or the earlier of the two
    before = (as_utc - timedelta(hours=24)).astimezone(zone).utcoffset()
    return as_utc - before  # in the gap: pre-transition offset


def add_calendar(dt: datetime, iso: str, tz: str | None) -> datetime:
    """dt plus an ISO 8601 duration, with days as calendar days in `tz`: same wall-clock
    time N days later, however many hours that is. ISO 8601 calls weeks and days nominal
    durations, and RFC 5545 s.3.3.6 says a day's length "depends on its position in the
    calendar" across a daylight-saving change, so P2D is 47 or 49 hours, not 48. Hours,
    minutes and seconds stay exact and are added after the days (RFC 5545: greatest unit
    first). The result is expressed in `tz`. Without `tz`, days are 24 hours and the result
    keeps dt's offset."""
    days, exact = duration_parts(iso)
    if not tz or not days:
        return dt + timedelta(days=days) + exact
    zone = ZoneInfo(tz)
    wall = dt.astimezone(zone).replace(tzinfo=None) + timedelta(days=days)
    return (resolve_wall(wall, zone) + exact).astimezone(zone)


def derived_f(rec: dict) -> datetime:
    """F = max(arrival window close + contest window, withdrawal period end). The contest
    window's days are calendar days in the event's zone, timing.tz."""
    f = add_calendar(window_close(rec["timing"]), rec["timing"]["contest_window"], rec["timing"].get("tz"))
    wd = (rec.get("withdrawal") or {}).get("deadline")
    return max(f, instant(wd)) if wd else f


def effective_f(rec: dict) -> datetime:
    """The stated F is a floor: use the later of stated and derived."""
    stated = rec.get("final_not_before")
    return max(derived_f(rec), instant(stated)) if stated else derived_f(rec)


# ---------------------------------------------------------------- rules


def check_hold(hold: dict, second_attempt: dict | None) -> Result:
    """H1: a hold reserves the slot until a stated instant, and the same slot
    cannot be held twice."""
    if not is_instant(hold.get("expires_at")):
        return Result("H1 hold", False, f"hold.expires_at {hold.get('expires_at')!r} is not an instant")
    if second_attempt is not None and "hold_id" in second_attempt:
        return Result("H1 hold", False, "a second hold on the same slot was granted (double booking)")
    return Result("H1 hold", True, f"held until {hold['expires_at']}; second hold refused")


def check_deposit_balance(rec: dict) -> Result:
    """D1: deposit now, balance later, as one sale. The schedules cover the
    price exactly, and no balance falls due before the service window closes."""
    sched = rec["payment"]["schedules"]
    total = sum(s["amount"] for s in sched)
    if total != rec["price"]["amount"]:
        return Result("D1 deposit+balance", False, f"schedules sum to {total}, price is {rec['price']['amount']}")
    close = window_close(rec["timing"])
    for s in sched:
        if s.get("kind") == "balance" and instant(s["due_at"]) < close:
            return Result(
                "D1 deposit+balance", False, f"balance due {s['due_at']}, before the window closes {close.isoformat()}"
            )
    kinds = [s.get("kind") for s in sched]
    return Result(
        "D1 deposit+balance", True, " + ".join(f"{s.get('kind')} {s['amount']}" for s in sched), {"kinds": kinds}
    )


def check_withdrawal(rec: dict) -> Result:
    """W1: the withdrawal deadline is an instant, and it is the instant the
    named rule gives for this contract's conclusion and place."""
    w = rec.get("withdrawal") or {}
    rule = w.get("rule")
    if rule is None:
        return Result("W1 withdrawal", False, "no withdrawal rule stated (say 'none' if there is no right)")
    expected = withdrawal_end(rule, instant(rec["concluded_at"]), w["jurisdiction"], w["tz"])
    if expected is None:
        ok = w.get("deadline") is None
        return Result("W1 withdrawal", ok, "no statutory right" if ok else "rule 'none' but a deadline is stated")
    if not is_instant(w.get("deadline")):
        return Result("W1 withdrawal", False, f"deadline {w.get('deadline')!r} is not an instant")
    got = instant(w["deadline"])
    if got != expected:
        return Result(
            "W1 withdrawal",
            False,
            f"deadline {got.isoformat()}, {rule} gives {expected.isoformat()}",
            {"expected": expected.isoformat()},
        )
    return Result("W1 withdrawal", True, f"ends {got.isoformat()} ({rule}, {w['jurisdiction']})")


def check_final_not_before(rec: dict) -> Result:
    """F1: the record states F, and the stated F is not earlier than the derived F."""
    stated, d = rec.get("final_not_before"), derived_f(rec)
    if not is_instant(stated):
        return Result("F1 final_not_before", False, f"no final_not_before instant (derived F is {d.isoformat()})")
    if instant(stated) < d:
        return Result("F1 final_not_before", False, f"stated {stated} is before derived {d.isoformat()}")
    return Result("F1 final_not_before", True, f"F = {stated}", {"F": stated})


def instrument_expiry(instr: dict) -> datetime:
    """The latest instant the documented window allows, capped by what the server states."""
    limit = instant(instr["authorized_at"]) + timedelta(days=AUTH_VALIDITY_DAYS[instr["type"]])
    stated = instr.get("expires_at")
    return min(limit, instant(stated)) if stated else limit


def check_instrument(rec: dict, made_at: datetime | None = None) -> Result:
    """R3: whatever backs the commitment is still usable at F. If it lapses
    first, the terms must say how it is renewed (only possible before it
    lapses) or fall back to an agreed fee. Otherwise reject."""
    instr = rec["payment"].get("instrument")
    f = effective_f(rec)
    if instr is None:
        return Result("R3 instrument", True, "nothing to lapse (no held instrument)", {"outcome": "covered"})
    if instr["type"] not in AUTH_VALIDITY_DAYS:
        return Result("R3 instrument", False, f"unknown instrument type {instr['type']!r}")
    stated = instr.get("expires_at")
    limit = instant(instr["authorized_at"]) + timedelta(days=AUTH_VALIDITY_DAYS[instr["type"]])
    if stated and instant(stated) > limit:
        return Result("R3 instrument", False, f"states expiry {stated}, documented window is {limit.isoformat()}")
    exp = instrument_expiry(instr)
    if exp >= f:
        return Result(
            "R3 instrument", True, f"usable until {exp.isoformat()} >= F {f.isoformat()}", {"outcome": "covered"}
        )
    lapse = rec["payment"].get("on_instrument_lapse") or {}
    if "renew" in lapse and (made_at is None or made_at < exp):
        return Result(
            "R3 instrument",
            True,
            f"lapses {exp.isoformat()} before F; terms renew it by then",
            {"outcome": "renew", "renew_by": exp.isoformat()},
        )
    if lapse.get("fallback") == "agreed_fee":
        return Result(
            "R3 instrument",
            True,
            f"lapses {exp.isoformat()} before F; falls back to the agreed fee",
            {"outcome": "fallback"},
        )
    why = "already lapsed when this version was made" if "renew" in lapse else "no renewal or fallback in the terms"
    return Result(
        "R3 instrument", False, f"lapses {exp.isoformat()} before F {f.isoformat()}; {why}", {"outcome": "reject"}
    )


def check_restatement(before: dict, after: dict, made_at: datetime | None = None) -> list[Result]:
    """S1: a reschedule keeps the sale and restates F. If the window moved and
    the stated F did not, the stated F is stale. R3 runs again on the new version."""
    try:
        return _check_restatement(before, after, made_at)
    except (KeyError, TypeError, ValueError) as e:
        return [Result("S1 reschedule", False, f"cannot evaluate: {type(e).__name__}: {e}")]


def _check_restatement(before: dict, after: dict, made_at: datetime | None) -> list[Result]:
    moved = before["timing"] != after["timing"]
    same_f = before.get("final_not_before") == after.get("final_not_before")
    out = []
    if after.get("booking_id") != before.get("booking_id"):
        out.append(Result("S1 reschedule", False, "reschedule created a different booking"))
    elif moved and same_f and derived_f(after) != derived_f(before):
        out.append(
            Result(
                "S1 reschedule",
                False,
                f"window moved but final_not_before stayed {after.get('final_not_before')} "
                f"(derived F is now {derived_f(after).isoformat()})",
            )
        )
    else:
        out.append(
            Result(
                "S1 reschedule", True, f"F restated {before.get('final_not_before')} -> {after.get('final_not_before')}"
            )
        )
    out.append(guarded("F1 final_not_before", check_final_not_before, after))
    r3 = guarded("R3 instrument", check_instrument, after, made_at)
    r3.rule = "R3 instrument (after reschedule)"
    out.append(r3)
    return out


def check_no_show(rec: dict) -> Result:
    """N1: no-show terms name the fee, the grace period and who records
    attendance, and the fee is backed until F (by the instrument or an
    agreed-fee fallback)."""
    ns = rec.get("no_show")
    if not ns:
        return Result("N1 no-show", False, "no no-show terms")
    missing = [k for k in ("fee", "grace_period", "attendance_recorded_by") if not ns.get(k)]
    if missing:
        return Result("N1 no-show", False, f"missing {', '.join(missing)}")
    duration(ns["grace_period"])
    pay = rec["payment"]
    instr = pay.get("instrument")
    fee = ns["fee"]["amount"]
    deposit = sum(s["amount"] for s in pay["schedules"] if s.get("kind") == "deposit")
    backed = deposit + (instr["amount"] if instr else 0)
    if fee > backed and (pay.get("on_instrument_lapse") or {}).get("fallback") != "agreed_fee":
        return Result("N1 no-show", False, f"fee {fee} exceeds what backs it ({backed})")
    return Result(
        "N1 no-show", True, f"fee {fee}, grace {ns['grace_period']}, attendance by {ns['attendance_recorded_by']}"
    )


def guarded(rule: str, fn, *args) -> Result:
    """Run one rule; malformed input fails that rule instead of stopping the run."""
    try:
        return fn(*args)
    except (KeyError, TypeError, ValueError) as e:
        return Result(rule, False, f"cannot evaluate: {type(e).__name__}: {e}")


def check_booking(rec: dict) -> list[Result]:
    return [
        guarded("D1 deposit+balance", check_deposit_balance, rec),
        guarded("W1 withdrawal", check_withdrawal, rec),
        guarded("F1 final_not_before", check_final_not_before, rec),
        guarded("R3 instrument", check_instrument, rec),
        guarded("N1 no-show", check_no_show, rec),
    ]
