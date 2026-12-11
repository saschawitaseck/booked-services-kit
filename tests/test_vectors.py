from datetime import date

import pytest

import booked_services.rules as rules
from booked_services.vectors import run_dir


@pytest.mark.parametrize("row", run_dir(), ids=lambda r: f"{r[0]}::{r[1]}")
def test_vector(row):
    assert row[2] == []


def test_vectors_fail_when_eu_periods_are_not_rolled(monkeypatch):
    """The vectors are not vacuous: drop the Art. 3(4) roll and the holiday vectors fail."""
    monkeypatch.setattr(rules, "_public_holidays", lambda *a: set())
    real = rules.withdrawal_end

    def no_roll(rule, concluded_at, jurisdiction, tz):
        if rule == "eu-2011-83-art9":
            d = concluded_at.astimezone(rules.ZoneInfo(tz)).date() + rules.timedelta(days=15)
            return rules.datetime.combine(d, rules.time(0), rules.ZoneInfo(tz))
        return real(rule, concluded_at, jurisdiction, tz)

    monkeypatch.setattr(rules, "withdrawal_end", no_roll)
    import booked_services.vectors as v

    monkeypatch.setattr(v, "withdrawal_end", no_roll)
    failed = {name for _, name, errs in run_dir() if errs}
    assert {"eu_14_days_land_on_new_year", "eu_bavaria_epiphany"} <= failed
    assert "eu_plain_weekday" not in failed


class _Text(str):
    """A timestamp kept as text, so >= compares the strings."""

    def isoformat(self):
        return str(self)


def test_vectors_fail_when_instants_are_compared_as_strings(monkeypatch):
    monkeypatch.setattr(rules, "instrument_expiry", lambda i: _Text(i["expires_at"]))
    monkeypatch.setattr(rules, "effective_f", lambda r: _Text(r["final_not_before"]))
    failed = {name for _, name, errs in run_dir() if errs}
    assert "compare_instants_not_wall_clock" in failed


def test_holiday_tables_used():
    hol = rules._public_holidays("DE-BY", [2027])
    assert date(2027, 1, 1) in hol and date(2027, 1, 6) in hol
    assert date(2027, 1, 6) not in rules._public_holidays("DE-SN", [2027])
    assert date(2027, 1, 1) in rules._public_holidays("AT", [2027])
    assert date(2027, 2, 15) in rules._public_holidays("US-OH", [2027])


def test_country_level_holidays_miss_the_bavarian_holiday(monkeypatch):
    real = rules._public_holidays
    monkeypatch.setattr(rules, "_public_holidays", lambda j, years: real(j.split("-")[0], years))
    failed = {name for _, name, errs in run_dir() if errs}
    assert "eu_bavaria_epiphany" in failed and "eu_same_contract_in_saxony" not in failed


def test_counting_from_the_utc_date_is_one_day_late(monkeypatch):
    real = rules.withdrawal_end

    def utc_day(rule, concluded_at, jurisdiction, tz):
        utc = concluded_at.astimezone(rules.ZoneInfo("UTC"))
        naive_local = utc.replace(tzinfo=rules.ZoneInfo(tz))  # the UTC calendar date, read as local
        return real(rule, naive_local, jurisdiction, tz)

    import booked_services.vectors as v

    monkeypatch.setattr(v, "withdrawal_end", utc_day)
    rows = {name: errs for _, name, errs in run_dir() if errs}
    assert rows["us_day_is_the_buyers_local_day"] == [
        "ends: expected 2026-12-23T00:00:00-05:00, got 2026-12-24T00:00:00-05:00"
    ]


def test_vectors_fail_when_contest_days_are_24_hours(monkeypatch):
    """Count the contest window in exact 24-hour days and the daylight-saving vectors fail."""
    monkeypatch.setattr(rules, "add_calendar", lambda dt, iso, tz: dt + rules.duration(iso))
    failed = {name for _, name, errs in run_dir() if errs}
    assert failed == {
        "austin_spring_forward_contest_window_is_47_hours",
        "melbourne_fall_back_contest_window_is_49_hours",
    }


def test_wall_times_resolve_like_temporal_compatible():
    """Gap: skipped 02:30 on 14 Mar 2027 in Chicago moves forward to 03:30 -05:00.
    Overlap: repeated 02:30 on 4 Apr 2027 in Melbourne takes the earlier instant, +11:00.
    Midnight gap: Santiago skips 00:00-01:00 on 5 Sep 2027, so 00:30 moves to 01:30 -03:00."""
    z = rules.ZoneInfo

    def got(s, tz):
        return rules.resolve_wall(rules.datetime.fromisoformat(s), z(tz)).astimezone(z(tz)).isoformat()

    assert got("2027-03-14T02:30", "America/Chicago") == "2027-03-14T03:30:00-05:00"
    assert got("2027-04-04T02:30", "Australia/Melbourne") == "2027-04-04T02:30:00+11:00"
    assert got("2027-09-05T00:30", "America/Santiago") == "2027-09-05T01:30:00-03:00"


def test_hours_in_the_contest_window_stay_exact():
    """PT48H is 48 hours even across a clock change; only the D part is calendar days."""
    close = rules.instant("2027-03-12T23:00:00-06:00")
    assert rules.add_calendar(close, "PT48H", "America/Chicago") == rules.instant("2027-03-14T23:00:00-06:00")
    assert rules.add_calendar(close, "P2D", "America/Chicago") == rules.instant("2027-03-14T23:00:00-05:00")
