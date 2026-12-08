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
    assert {"eu_14_days_land_on_new_year", "eu_berlin_womens_day"} <= failed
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
    hol = rules._public_holidays("DE-BE", [2027])
    assert date(2027, 1, 1) in hol and date(2027, 3, 8) in hol
    assert date(2027, 3, 8) not in rules._public_holidays("DE-BY", [2027])
    assert date(2027, 2, 15) in rules._public_holidays("US-OH", [2027])


def test_country_level_holidays_miss_the_berlin_holiday(monkeypatch):
    real = rules._public_holidays
    monkeypatch.setattr(rules, "_public_holidays", lambda j, years: real(j.split("-")[0], years))
    failed = {name for _, name, errs in run_dir() if errs}
    assert "eu_berlin_womens_day" in failed and "eu_same_contract_in_munich" not in failed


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
