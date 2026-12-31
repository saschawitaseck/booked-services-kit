"""Writes vectors/*.json. Every expected value below is written by hand from
the rule text (see the comments), not computed by the code under test."""

import copy
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "vectors"
ATTEST = "https://attest.example/.well-known/attendance"


def kitchen(**kw):
    """Kitchen job in Austria: booked Fri 18 Dec 2026 10:00, fitted Mon 11 Jan 2027 08:00-12:00."""
    r = {
        "booking_id": "bk_kitchen",
        "concluded_at": "2026-12-18T10:00:00+01:00",
        "price": {"amount": 120000, "currency": "EUR"},
        "timing": {
            "starts_at": "2027-01-11T08:00:00+01:00",
            "arrival_window": {"opens_before": "PT0M", "closes_after": "PT4H"},
            "contest_window": "P2D",
        },
        "withdrawal": {
            "rule": "eu-2011-83-art9",
            "jurisdiction": "AT",
            "tz": "Europe/Vienna",
            "deadline": "2027-01-05T00:00:00+01:00",
        },
        "payment": {
            "schedules": [
                {"kind": "deposit", "amount": 24000, "due_at": "2026-12-18T10:00:00+01:00"},
                {"kind": "balance", "amount": 96000, "due_at": "2027-01-11T12:00:00+01:00"},
            ],
            "instrument": {
                "type": "mastercard_extended_authorization",
                "amount": 96000,
                "authorized_at": "2026-12-18T10:00:00+01:00",
                "expires_at": "2027-01-17T10:00:00+01:00",
            },
            "on_instrument_lapse": {"fallback": "agreed_fee"},
        },
        "no_show": {
            "fee": {"amount": 15000, "currency": "EUR"},
            "grace_period": "PT30M",
            "attendance_recorded_by": ATTEST,
        },
        "final_not_before": "2027-01-13T12:00:00+01:00",
    }
    return _set(r, kw)


def ohio(**kw):
    """Ohio job sold at the customer's home Thu 11 Feb 2027 15:00; work Tue 23 Feb 08:00-12:00.
    16 CFR 429: Fri 12 (1), Sat 13 (2), Sun 14 skipped, Mon 15 Washington's Birthday skipped,
    Tue 16 (3): the right ends at midnight, Wed 17 Feb 00:00. F = Thu 25 Feb 12:00."""
    r = {
        "booking_id": "bk_ohio",
        "concluded_at": "2027-02-11T15:00:00-05:00",
        "price": {"amount": 160000, "currency": "USD"},
        "timing": {
            "starts_at": "2027-02-23T08:00:00-05:00",
            "arrival_window": {"opens_before": "PT0M", "closes_after": "PT4H"},
            "contest_window": "P2D",
        },
        "withdrawal": {
            "rule": "us-16cfr429",
            "jurisdiction": "US-OH",
            "tz": "America/New_York",
            "deadline": "2027-02-17T00:00:00-05:00",
        },
        "payment": {
            "schedules": [
                {"kind": "deposit", "amount": 20000, "due_at": "2027-02-11T15:00:00-05:00"},
                {"kind": "balance", "amount": 140000, "due_at": "2027-02-23T12:00:00-05:00"},
            ],
            "instrument": {
                "type": "mastercard_extended_authorization",
                "amount": 15000,
                "authorized_at": "2027-02-11T15:00:00-05:00",
                "expires_at": "2027-03-13T15:00:00-05:00",
            },
            "on_instrument_lapse": {"renew": "new authorization before the old one lapses"},
        },
        "no_show": {
            "fee": {"amount": 15000, "currency": "USD"},
            "grace_period": "PT1H",
            "attendance_recorded_by": ATTEST,
        },
        "final_not_before": "2027-02-25T12:00:00-05:00",
    }
    return _set(r, kw)


def _set(r, kw):
    r = copy.deepcopy(r)
    for path, v in kw.items():
        *head, last = path.split("__")
        d = r
        for k in head:
            d = d[k]
        d[last] = v
    return r


def ohio_slipped(**kw):
    """The closing slips: work moves three weeks to Tue 16 Mar (after the US switch to
    daylight time on Sun 14 Mar, so -04:00). F = Thu 18 Mar 12:00 -04:00. The 30-day
    authorization from 11 Feb 15:00 lapses Sat 13 Mar 15:00 -05:00, before F."""
    r = ohio(timing__starts_at="2027-03-16T08:00:00-04:00", final_not_before="2027-03-18T12:00:00-04:00")
    r["payment"]["schedules"][1]["due_at"] = "2027-03-16T12:00:00-04:00"
    return _set(r, kw)


def venue(booking_id, starts_at, tz, jurisdiction, currency, deposit, price, event_tz=True, **kw):
    """Event venue hired for one evening: 18:00 (18:30 in Melbourne) for 5 h, 2-day contest
    window, no withdrawal right, nothing held to back the payment. `tz` is the venue's zone;
    event_tz=False leaves timing.tz out."""
    timing = {
        "starts_at": starts_at,
        "arrival_window": {"opens_before": "PT0M", "closes_after": "PT5H"},
        "contest_window": "P2D",
    }
    if event_tz:
        timing["tz"] = tz
    r = {
        "booking_id": booking_id,
        "concluded_at": kw.pop("concluded_at"),
        "price": {"amount": price, "currency": currency},
        "timing": timing,
        "withdrawal": {"rule": "none", "jurisdiction": jurisdiction, "tz": tz, "deadline": None},
        "payment": {
            "schedules": [
                {"kind": "deposit", "amount": deposit, "due_at": kw.pop("booked_at")},
                {"kind": "balance", "amount": price - deposit, "due_at": kw.pop("balance_due")},
            ],
            "instrument": None,
            "on_instrument_lapse": None,
        },
        "no_show": {
            "fee": {"amount": deposit, "currency": currency},
            "grace_period": "PT1H",
            "attendance_recorded_by": ATTEST,
        },
    }
    return _set(r, kw)


ok = {"ok": True}
bad = {"ok": False}

withdrawal = {
    "kind": "withdrawal",
    "cases": [
        {
            "name": "eu_14_days_land_on_new_year",
            "note": "18 Dec + 14 = Fri 1 Jan (holiday), Sat, Sun: Reg. 1182/71 Art. 3(4) gives end of Mon 4 Jan",
            "rule": "eu-2011-83-art9",
            "concluded_at": "2026-12-18T10:00:00+01:00",
            "jurisdiction": "AT",
            "tz": "Europe/Vienna",
            "expect": {"ends": "2027-01-05T00:00:00+01:00"},
        },
        {
            "name": "eu_plain_weekday",
            "note": "Wed 10 Mar + 14 = Wed 24 Mar, a working day",
            "rule": "eu-2011-83-art9",
            "concluded_at": "2027-03-10T09:00:00+01:00",
            "jurisdiction": "AT",
            "tz": "Europe/Vienna",
            "expect": {"ends": "2027-03-25T00:00:00+01:00"},
        },
        {
            "name": "eu_ticino_epiphany",
            "note": "23 Dec + 14 = Wed 6 Jan, Epiphany (a holiday in Ticino, not Geneva): ends with Thu 7 Jan",
            "rule": "eu-2011-83-art9",
            "concluded_at": "2026-12-23T12:00:00+01:00",
            "jurisdiction": "CH-TI",
            "tz": "Europe/Zurich",
            "expect": {"ends": "2027-01-08T00:00:00+01:00"},
        },
        {
            "name": "eu_same_contract_in_geneva",
            "note": "the same dates in Geneva: 6 Jan is a working day there",
            "rule": "eu-2011-83-art9",
            "concluded_at": "2026-12-23T12:00:00+01:00",
            "jurisdiction": "CH-GE",
            "tz": "Europe/Zurich",
            "expect": {"ends": "2027-01-07T00:00:00+01:00"},
        },
        {
            "name": "us_presidents_day",
            "note": "Thu 11 Feb: Fri 12, Sat 13, (Sun 14, Mon 15 skipped), Tue 16",
            "rule": "us-16cfr429",
            "concluded_at": "2027-02-11T15:00:00-05:00",
            "jurisdiction": "US-OH",
            "tz": "America/New_York",
            "expect": {"ends": "2027-02-17T00:00:00-05:00"},
        },
        {
            "name": "us_saturday_counts",
            "note": "Thu 4 Mar: Fri 5, Sat 6, (Sun 7 skipped), Mon 8",
            "rule": "us-16cfr429",
            "concluded_at": "2027-03-04T11:00:00-05:00",
            "jurisdiction": "US-OH",
            "tz": "America/New_York",
            "expect": {"ends": "2027-03-09T00:00:00-05:00"},
        },
        {
            "name": "us_day_is_the_buyers_local_day",
            "note": "03:30 UTC on 19 Dec is still Fri 18 Dec in Ohio; counting from the UTC date gives Thu 24 Dec",
            "rule": "us-16cfr429",
            "concluded_at": "2026-12-19T03:30:00+00:00",
            "jurisdiction": "US-OH",
            "tz": "America/New_York",
            "expect": {"ends": "2026-12-23T00:00:00-05:00"},
        },
        {
            "name": "no_statutory_right",
            "note": "leisure service booked for a specific date, Directive 2011/83/EU Art. 16(l)",
            "rule": "none",
            "concluded_at": "2026-12-18T10:00:00+00:00",
            "jurisdiction": "PT",
            "tz": "Europe/Lisbon",
            "expect": {"ends": None},
        },
    ],
}

booking = {
    "kind": "booking",
    "cases": [
        {
            "name": "kitchen_at_conversion",
            "record": kitchen(),
            "expect": {
                "F": "2027-01-13T12:00:00+01:00",
                "rules": {
                    "D1 deposit+balance": ok,
                    "W1 withdrawal": ok,
                    "F1 final_not_before": ok,
                    "R3 instrument": {"ok": True, "outcome": "covered"},
                    "N1 no-show": ok,
                },
            },
        },
        {
            "name": "kitchen_withdrawal_counted_as_14_calendar_days",
            "record": kitchen(withdrawal__deadline="2027-01-02T00:00:00+01:00"),
            "expect": {"rules": {"W1 withdrawal": bad}},
        },
        {
            "name": "kitchen_withdrawal_as_a_duration",
            "record": kitchen(withdrawal__deadline="P14D"),
            "expect": {"rules": {"W1 withdrawal": bad}},
        },
        {
            "name": "stated_f_leaves_out_contest_window",
            "record": kitchen(final_not_before="2027-01-11T12:00:00+01:00"),
            "expect": {"F": "2027-01-13T12:00:00+01:00", "rules": {"F1 final_not_before": bad}},
        },
        {
            "name": "stated_f_later_is_a_valid_floor",
            "record": kitchen(final_not_before="2027-01-14T12:00:00+01:00"),
            "expect": {"effective_F": "2027-01-14T12:00:00+01:00", "rules": {"F1 final_not_before": ok}},
        },
        {
            "name": "balance_due_before_the_job",
            "record": _set(kitchen(), {})
            | {
                "payment": kitchen()["payment"]
                | {
                    "schedules": [
                        {"kind": "deposit", "amount": 24000, "due_at": "2026-12-18T10:00:00+01:00"},
                        {"kind": "balance", "amount": 96000, "due_at": "2026-12-18T10:00:00+01:00"},
                    ]
                }
            },
            "expect": {"rules": {"D1 deposit+balance": bad}},
        },
        {
            "name": "schedules_do_not_cover_the_price",
            "record": _set(kitchen(), {})
            | {
                "payment": kitchen()["payment"]
                | {"schedules": [{"kind": "deposit", "amount": 24000, "due_at": "2026-12-18T10:00:00+01:00"}]}
            },
            "expect": {"rules": {"D1 deposit+balance": bad}},
        },
        {
            "name": "instrument_expiry_stated_past_the_documented_window",
            "record": kitchen(payment__instrument__expires_at="2027-02-16T10:00:00+01:00"),
            "expect": {"rules": {"R3 instrument": bad}},
        },
        {
            "name": "expiry_exactly_at_f",
            "record": kitchen(payment__instrument__expires_at="2027-01-13T12:00:00+01:00"),
            "expect": {"rules": {"R3 instrument": {"ok": True, "outcome": "covered"}}},
        },
        {
            "name": "no_show_without_attendance_source",
            "record": _set(kitchen(), {})
            | {"no_show": {"fee": {"amount": 15000, "currency": "EUR"}, "grace_period": "PT30M"}},
            "expect": {"rules": {"N1 no-show": bad}},
        },
        {
            "name": "ohio_at_conversion",
            "record": ohio(),
            "expect": {
                "F": "2027-02-25T12:00:00-05:00",
                "rules": {
                    "W1 withdrawal": ok,
                    "F1 final_not_before": ok,
                    "R3 instrument": {"ok": True, "outcome": "covered"},
                },
            },
        },
        {
            "name": "compare_instants_not_wall_clock",
            "note": "expiry 15:00 -05:00 and F 20:00 UTC are the same instant; as text the hold looks 5 hours short",
            "record": _set(ohio(), {})
            | {
                "timing": {
                    "starts_at": "2027-03-11T11:00:00-05:00",
                    "arrival_window": {"opens_before": "PT0M", "closes_after": "PT4H"},
                    "contest_window": "P2D",
                },
                "final_not_before": "2027-03-13T20:00:00+00:00",
            },
            "expect": {
                "F": "2027-03-13T20:00:00+00:00",
                "rules": {"R3 instrument": {"ok": True, "outcome": "covered"}},
            },
        },
        {
            "name": "austin_spring_forward_contest_window_is_47_hours",
            "note": "Austin venue, evening of Fri 12 Mar 2027, closes 23:00 -06:00. Clocks go forward Sun 14 Mar "
            "02:00, so two calendar days are 47 hours: F Sun 14 Mar 23:00 -05:00. Counting 48 hours gives Mon 15 "
            "Mar 00:00 -05:00.",
            "record": venue(
                "bk_austin",
                "2027-03-12T18:00:00-06:00",
                "America/Chicago",
                "US-TX",
                "USD",
                80000,
                320000,
                concluded_at="2027-02-01T10:00:00-06:00",
                booked_at="2027-02-01T10:00:00-06:00",
                balance_due="2027-03-12T23:00:00-06:00",
                final_not_before="2027-03-14T23:00:00-05:00",
            ),
            "expect": {"F": "2027-03-14T23:00:00-05:00", "rules": {"F1 final_not_before": ok}},
        },
        {
            "name": "melbourne_fall_back_contest_window_is_49_hours",
            "note": "Melbourne venue, evening of Fri 2 Apr 2027, closes 23:30 +11:00. Clocks go back Sun 4 Apr 03:00, "
            "so two "
            "calendar days are 49 hours: F Sun 4 Apr 23:30 +10:00. Counting 48 hours gives 22:30 +10:00.",
            "record": venue(
                "bk_melbourne",
                "2027-04-02T18:30:00+11:00",
                "Australia/Melbourne",
                "AU-VIC",
                "AUD",
                76000,
                380000,
                concluded_at="2027-02-01T10:00:00+11:00",
                booked_at="2027-02-01T10:00:00+11:00",
                balance_due="2027-04-02T23:30:00+11:00",
                final_not_before="2027-04-04T23:30:00+10:00",
            ),
            "expect": {"F": "2027-04-04T23:30:00+10:00", "rules": {"F1 final_not_before": ok}},
        },
        {
            "name": "austin_without_event_zone_days_are_24_hours",
            "note": "Same Austin evening, but the record has no timing.tz. Without a zone the contest window's days "
            "are 24 "
            "hours each, so F is Mon 15 Mar 00:00 -05:00, one hour later than with the zone.",
            "record": venue(
                "bk_austin_no_tz",
                "2027-03-12T18:00:00-06:00",
                "America/Chicago",
                "US-TX",
                "USD",
                80000,
                320000,
                event_tz=False,
                concluded_at="2027-02-01T10:00:00-06:00",
                booked_at="2027-02-01T10:00:00-06:00",
                balance_due="2027-03-12T23:00:00-06:00",
                final_not_before="2027-03-15T00:00:00-05:00",
            ),
            "expect": {"F": "2027-03-15T00:00:00-05:00", "rules": {"F1 final_not_before": ok}},
        },
    ],
}

kitchen_first_move = kitchen(
    timing__starts_at="2027-01-25T08:00:00+01:00", final_not_before="2027-01-27T12:00:00+01:00"
)


def kitchen_second_move(day, final_not_before):
    moved = _set(
        kitchen_first_move, {"timing__starts_at": day + "T08:00:00+01:00", "final_not_before": final_not_before}
    )
    moved["payment"]["schedules"][1]["due_at"] = day + "T12:00:00+01:00"
    return moved


restatement = {
    "kind": "restatement",
    "cases": [
        {
            "name": "ohio_slipped_closing_renewed_in_time",
            "before": ohio(),
            "after": ohio_slipped(),
            "made_at": "2027-03-01T09:00:00-05:00",
            "expect": {
                "F": "2027-03-18T12:00:00-04:00",
                "rules": {
                    "S1 reschedule": ok,
                    "F1 final_not_before": ok,
                    "R3 instrument (after reschedule)": {"ok": True, "outcome": "renew"},
                },
            },
        },
        {
            "name": "ohio_slip_announced_after_the_hold_lapsed",
            "before": ohio(),
            "after": ohio_slipped(),
            "made_at": "2027-03-14T09:00:00-04:00",
            "expect": {"rules": {"R3 instrument (after reschedule)": {"ok": False, "outcome": "reject"}}},
        },
        {
            "name": "ohio_slip_late_but_agreed_fee_fallback",
            "before": ohio(),
            "after": ohio_slipped(payment__on_instrument_lapse={"fallback": "agreed_fee"}),
            "made_at": "2027-03-14T09:00:00-04:00",
            "expect": {"rules": {"R3 instrument (after reschedule)": {"ok": True, "outcome": "fallback"}}},
        },
        {
            "name": "ohio_slip_no_clause",
            "before": ohio(),
            "after": ohio_slipped(payment__on_instrument_lapse=None),
            "made_at": "2027-03-01T09:00:00-05:00",
            "expect": {"rules": {"R3 instrument (after reschedule)": {"ok": False, "outcome": "reject"}}},
        },
        {
            "name": "ohio_slip_final_not_before_not_restated",
            "before": ohio(),
            "after": ohio_slipped(final_not_before="2027-02-25T12:00:00-05:00"),
            "made_at": "2027-03-01T09:00:00-05:00",
            "expect": {"rules": {"S1 reschedule": bad, "F1 final_not_before": bad}},
        },
        {
            "name": "kitchen_moved_two_weeks",
            "before": kitchen(),
            "after": kitchen_first_move,
            "made_at": "2026-12-28T09:00:00+01:00",
            "expect": {
                "F": "2027-01-27T12:00:00+01:00",
                "rules": {"S1 reschedule": ok, "R3 instrument (after reschedule)": {"ok": True, "outcome": "fallback"}},
            },
        },
        {
            "name": "kitchen_second_move_restated",
            "before": kitchen_first_move,
            "after": kitchen_second_move("2027-02-08", "2027-02-10T12:00:00+01:00"),
            "made_at": "2027-01-05T09:00:00+01:00",
            "expect": {
                "F": "2027-02-10T12:00:00+01:00",
                "rules": {"S1 reschedule": ok, "F1 final_not_before": ok},
            },
        },
        {
            "name": "kitchen_second_move_keeps_first_move_f",
            "before": kitchen_first_move,
            "after": kitchen_second_move("2027-02-08", kitchen_first_move["final_not_before"]),
            "made_at": "2027-01-05T09:00:00+01:00",
            "expect": {"rules": {"S1 reschedule": bad, "F1 final_not_before": bad}},
        },
        {
            # The same fitting comes forward a week. Keeping 27 Jan would pass
            # the F1 floor of 20 Jan but fail S1 because F was not restated.
            "name": "kitchen_second_move_one_week_earlier",
            "before": kitchen_first_move,
            "after": kitchen_second_move("2027-01-18", "2027-01-20T12:00:00+01:00"),
            "made_at": "2027-01-08T09:00:00+01:00",
            "expect": {
                "F": "2027-01-20T12:00:00+01:00",
                "effective_F": "2027-01-20T12:00:00+01:00",
                "rules": {
                    "S1 reschedule": ok,
                    "F1 final_not_before": ok,
                    "R3 instrument (after reschedule)": {"ok": True, "outcome": "fallback"},
                },
            },
        },
    ],
}

for name, doc in [("withdrawal", withdrawal), ("booking", booking), ("restatement", restatement)]:
    (OUT / f"{name}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(f"vectors/{name}.json: {len(doc['cases'])} cases")
