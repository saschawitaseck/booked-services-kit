# The booking record

`convert_hold` and `reschedule` return one JSON object per booking version. It is the smallest view the rules need, not a protocol: a server built on UCP, ACP, AP2 or USP maps its own fields into it (or the runner gets a thin adapter). Every time is an RFC 3339 instant with a UTC offset; every duration is ISO 8601.

```json
{
  "booking_id": "bk_1",
  "version": 1,
  "concluded_at": "2026-12-18T10:00:00+01:00",
  "restated_at": null,
  "price": {"amount": 120000, "currency": "EUR"},
  "timing": {
    "starts_at": "2027-01-11T08:00:00+01:00",
    "arrival_window": {"opens_before": "PT0M", "closes_after": "PT4H"},
    "contest_window": "P2D",
    "tz": "Europe/Berlin"
  },
  "withdrawal": {"rule": "eu-2011-83-art9", "jurisdiction": "DE-BE", "tz": "Europe/Berlin",
                 "deadline": "2027-01-05T00:00:00+01:00"},
  "payment": {
    "schedules": [
      {"kind": "deposit", "amount": 24000, "due_at": "2026-12-18T10:00:00+01:00"},
      {"kind": "balance", "amount": 96000, "due_at": "2027-01-11T12:00:00+01:00"}
    ],
    "instrument": {"type": "mastercard_extended_authorization", "amount": 96000,
                   "authorized_at": "2026-12-18T10:00:00+01:00", "expires_at": "2027-01-17T10:00:00+01:00"},
    "on_instrument_lapse": {"fallback": "agreed_fee"}
  },
  "no_show": {"fee": {"amount": 15000, "currency": "EUR"}, "grace_period": "PT30M",
              "attendance_recorded_by": "https://attest.example/.well-known/attendance"},
  "final_not_before": "2027-01-13T12:00:00+01:00"
}
```

| Field | Meaning |
| --- | --- |
| `concluded_at` | When the contract was concluded. Withdrawal clocks start here. |
| `restated_at` | When this version was made (set by `reschedule`). R3 uses it: renewal is only possible before the old instrument lapses. |
| `timing` | The arrival window is `starts_at - opens_before` to `starts_at + closes_after`. `contest_window` runs from the window close. |
| `timing.tz` | Optional, added after v0.1. The IANA time zone of the event, such as `America/Chicago`. Days in `contest_window` are calendar days in this zone: the same clock time N days later, which is 47 or 49 hours across a daylight-saving change. Without it, each day is 24 hours. `withdrawal.tz` is not used for this; it is the zone of the buyer or the law that sets the withdrawal deadline, which can differ from where the event happens. |
| `withdrawal.rule` | `eu-2011-83-art9`, `us-16cfr429` or `none`. `jurisdiction` is ISO 3166 with an optional subdivision (`DE-BE`), because public holidays differ by region. `deadline` is exclusive: the first instant the right is gone. |
| `payment.instrument` | What backs the commitment, or `null`. `type` is one of the authorization windows in `booked_services/rules.py` (see the README, Limits). A stated `expires_at` past the documented window for that type fails R3. |
| `payment.on_instrument_lapse` | `{"renew": "<how>"}`, `{"fallback": "agreed_fee"}`, or `null`. |
| `final_not_before` | F, stated by the business. The runner derives its own F and uses the later of the two. |

The names come from public UCP Local Services threads (#1198, #1165). They are placeholders for this kit. Where such fields should live in each protocol is for its maintainers to decide.
