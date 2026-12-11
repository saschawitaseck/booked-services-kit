# booked-services-kit

A booked service (a kitchen fitter, a moving crew, a venue) has one date that decides everything after checkout: the earliest moment the sale can be final. Call it **F**. The deposit, the legal withdrawal period, a rescheduled visit and a no-show all move it. No protocol we checked carries F: not UCP, ACP or AP2, and not Wix's USP, which does model holds, deposits, reschedules and no-shows (pinned commits, read 8 Dec 2026; [table below](#what-each-protocol-covers-today)).

This kit is a runnable check for that lifecycle. Point it at any MCP server or HTTP booking API and it reports pass or fail for each rule below. It ships with a reference MCP server (three sample businesses in Austria, Ohio and Lisbon), language-neutral JSON test vectors, and an offline check against the published ACP and UCP schemas.

![Quick start, then one caught failure](docs/demo.gif)

## The one rule

> **F = max(arrival window close + contest window, withdrawal period end)**

Days in the contest window are calendar days in the event's time zone (`timing.tz`): the same clock time N days later. Across a daylight-saving change that is not N × 24 hours. A two-day contest window after an Austin evening on Fri 12 Mar 2027 ends 47 hours later, on Sun 14 Mar 23:00 -05:00, because clocks go forward that weekend; in Melbourne, across Sun 4 Apr 2027, it is 49 hours. Without `timing.tz`, each day counts as 24 hours.

F (`final_not_before`) is the earliest moment a booked sale can be final, so money can settle for good. Each of those terms moves F, and only F:

- **F is a floor.** A business may state a later F, never an earlier one.
- **F is restated whenever the arrival window moves.** A reschedule that leaves the old F in place is wrong.
- **Whatever backs the payment must still be usable at F** (a card authorization, a delegated allowance, a mandate). If it lapses first, the terms must say how it is renewed (only possible before it lapses) or fall back to an agreed fee. Otherwise the booking or the reschedule is rejected. This check runs again at every restatement, because a reschedule can push F past an authorization that was fine at booking.

## Run it in 60 seconds

```
git clone https://github.com/saschawitaseck/booked-services-kit && cd booked-services-kit
python -m venv .venv && . .venv/bin/activate && pip install -e .     # Python 3.11+, mcp 2.x
bsk vectors                                                       # 29 offline vectors
bsk mcp --stdio "python -m reference_server.server --now 2026-12-18T10:00:00+01:00"
bsk schemas                                                       # ACP and UCP, offline
```

Requirements: Python 3.11 or newer and the official MCP Python SDK, **`mcp` 2.x** (`mcp>=2.3.0,<3`; tested with 2.3.0, the latest release on PyPI on 8 Dec 2026). It does not work with `mcp` 1.x, where the server class was `FastMCP`; 2.x renamed it `MCPServer`. The checker only needs `mcp` as a client, so the server you test can be built with any SDK or version.

Against your own server:

```
bsk mcp --stdio "node your-server.js"          # MCP over stdio
bsk mcp --url https://example.com/mcp          # MCP over Streamable HTTP
bsk http https://example.com/booking-api       # plain JSON: POST <base>/<operation>
bsk mcp --url ... --map names.json             # if your tools have other names
```

The runner calls five operations: `get_availability`, `get_terms` (read), and `place_hold`, `convert_hold`, `reschedule` (write). It holds a slot, tries to hold it twice, converts, and reschedules once per offer, then checks what comes back. It expects the booking record described in [docs/booking-record.md](docs/booking-record.md); a server with another shape needs a thin adapter. Run it only against a test or sandbox system: it places holds and creates bookings.

## The rules it checks

| ID | Rule | Fails when |
| --- | --- | --- |
| T0 | Read and write are separate tools, each with a `title`, `readOnlyHint: true` on reads and `destructiveHint: true` on tools that modify data, as [Anthropic's connector checklist](https://claude.com/docs/connectors/building/review-criteria) asks (MCP only) | a tool has no title, a read tool isn't `readOnlyHint: true`, or a write tool isn't `destructiveHint: true` |
| H1 | A hold reserves the slot until a stated instant | the expiry has no UTC offset, or the same slot can be held twice |
| D1 | Deposit now, balance later, as one sale | the schedules don't add up to the price, or the balance falls due before the job is done |
| W1 | The withdrawal deadline is an instant, computed under the named rule for that place | it is a duration, or it is the wrong day (see below) |
| F1 | The record states F, and it is not earlier than the derived F | F is missing or too early |
| R3 | The payment instrument is still usable at F, or the terms say renew or fall back | it lapses before F with neither, or its stated expiry is past the documented window for that authorization type |
| S1 | A reschedule is the same booking with F restated, and R3 runs again | the window moved and F didn't |
| N1 | No-show terms name the fee, the grace period and who records attendance, and the fee is backed | any of those is missing |

H1 counts any refused second hold as a pass. It can't tell a stranger's second hold from the same caller retrying after a lost reply, which a server should answer with the first hold rather than a refusal; [venue-booking-mcp](https://github.com/saschawitaseck/venue-booking-mcp#tools) does that with an `idempotency_key`. The runner sends no key, so its second hold is a new request, and H1 checks only that a new request is refused.

## What the vectors catch

Each of these is a vector in `vectors/` and fails if the rule is implemented the obvious way:

- **New Year.** A job in Austria booked Fri 18 Dec 2026. 14 days lands on Fri 1 Jan, a public holiday, then a weekend. Under Reg. 1182/71 Art. 3(4) the period runs to the end of Mon 4 Jan. "14 days" as a number gives the wrong day.
- **Bavaria vs Saxony.** Booked Wed 23 Dec 2026: day 14 is Wed 6 Jan 2027, Epiphany, a public holiday in Bavaria (and Baden-Württemberg and Saxony-Anhalt) but not in Saxony. The same contract ends a day later in Bavaria than in Saxony. A country code is not enough.
- **Ohio.** A job sold at the customer's home on Thu 11 Feb 2027. The US cooling-off rule (16 CFR 429: three business days for door-to-door sales of $25 or more at the buyer's residence) counts Saturdays but skips Sundays and federal holidays, here Mon 15 Feb (Presidents' Day, Washington's Birthday), so the right ends at midnight on Tue 16 Feb. Counted from the UTC date instead of the buyer's local date, a late-evening sale gets a deadline one day too late.
- **The slipped closing.** Same Ohio job, paid by card online with a 30-day extended authorization from 11 Feb 15:00, which lasts until Sat 13 Mar. Install Tue 23 Feb gives F = Thu 25 Feb 12:00. Then the customer's home closing slips and the install moves to Tue 16 Mar, so F becomes Thu 18 Mar 12:00, after the authorization lapses. The same booking passes at conversion and, with no renewal or fallback in its terms, is rejected after the reschedule. With a renewal clause it passes only if the move is announced before 13 Mar; after that renewal is no longer possible and only an agreed-fee fallback saves it.
- **Instants, not clock times.** An expiry stated as 15:00 -05:00 and an F stated as 20:00 UTC are the same moment. Compared as text, the expiry looks five hours short of F and a valid hold is rejected.
- **Daylight saving.** An Austin venue evening on Fri 12 Mar 2027 closes at 23:00 -06:00; clocks go forward on Sun 14 Mar, so the two-day contest window is 47 hours and F is Sun 14 Mar 23:00 -05:00. A Melbourne evening on Fri 2 Apr 2027, across clocks going back on Sun 4 Apr, gives 49 hours. Counting 48 hours is an hour off in both, in opposite directions. A third vector has the Austin record without `timing.tz`, where each day is 24 hours.

## Results

Last run, 8 Dec 2026, from a clean clone (Python 3.13 and 3.11, mcp 2.3.0; `pytest -q`: 55 passed):

- `bsk vectors`: **29 of 29 pass.**
- Reference server, for the kitchen fitter, the movers and the venue: **32 of 32 checks pass** over MCP stdio and over MCP Streamable HTTP, and **27 of 27** over plain HTTP (no tool list there, so no T0 checks).
- **Ten deliberately broken copies of the reference server** (`--fault`), one mistake each: every one fails exactly the rule it breaks and nothing else (`tests/test_reference_server.py`).
- `bsk schemas`, against the published schemas:

```
ACP 2026-04-17 (7fdd78d)
  PASS  ACP S1/R3 one allowance for the full price, expiring at F: valid
  FAIL  ACP S2 deposit now, balance later (two charges): 'deposit_and_balance' is not one of ['one_time']
  FAIL  ACP S6 carry final_not_before: Additional properties are not allowed ('final_not_before' was unexpected)
UCP (72d6977)
  PASS  UCP S2 deposit now, balance later (payment_term.schedules): valid
  FAIL  UCP S6 carry final_not_before: validates (no error) only because additionalProperties is True; named fields: none
```

## What each protocol covers today

● a named field or section, ◐ partly, ○ not found. From pinned commits, offline: the ACP and UCP schema rows are re-run by `bsk schemas`; the rest come from `evidence/protocol-scan/scan.py` (output in `output.txt`) and a read of the pinned files it names.

| | UCP | ACP | AP2 | USP (Wix) |
| --- | --- | --- | --- | --- |
| Hold before payment | ◐ lodging only, a soft hold up to the session's `expires_at` | ○ | ○ `cart_expiry` bounds the signed cart, not a slot | ● §4.2 Hold |
| Deposit now, balance later | ● `payment_term.schedules` with `due_at` | ○ the delegated allowance is `one_time` only | ○ | ● §8.5.7 |
| Withdrawal deadline as an instant | ○ no withdrawal field (its open `policy` type can carry free-text return terms) | ○ | ◐ `refund_period` is a number of days | ◐ a booking question where the buyer waives the withdrawal right, no deadline field |
| Reschedule | ○ | ○ | ○ | ● §5.3.6 |
| No-show terms | ◐ lodging cancellation policy, no fee or no-show state | ○ | ○ | ● `no_show` policy and state |
| F, the earliest finality | ○ | ○ | ○ | ○ |

USP, Wix's scheduling protocol, already carries holds, deposits, reschedules and no-show terms, the things that move F. What none of the four carries is F itself. The smallest fix would be one optional field and one comparison against every other expiry in the flow.

## The reference server

`reference_server/` uses the official MCP Python SDK. Read tools (`get_availability`, `get_terms`) are `readOnlyHint: true`; write tools (`place_hold`, `convert_hold`, `reschedule`) are separate tools with `destructiveHint: true`, and every tool has a `title`, as [Anthropic's connector checklist](https://claude.com/docs/connectors/building/review-criteria) asks. The sample data is fictional (`.example` domains):

| Business | Withdrawal rule | Payment |
| --- | --- | --- |
| Kitchen fitter, Austria | EU 14 days (Directive 2011/83/EU Art. 9) | 20% deposit, balance after the job, 30-day extended card authorization for the balance; falls back to the agreed fee if it lapses |
| Movers, Columbus, Ohio (contract signed at the customer's home) | US 3 business days (16 CFR 429) | deposit, balance on the day, 30-day extended card authorization for the no-show fee; renewed before it lapses |
| Event venue, Lisbon | none, on the sample's assumption that Art. 16(l) applies (leisure services booked for a specific date) | deposit, balance on the night; nothing held |

## Where this sits

This kit is the cross-protocol layer. The detailed UCP fixtures and checks it builds on, from UCP's Local Services discussions ([#1198](https://github.com/Universal-Commerce-Protocol/ucp/discussions/1198) provisional holds and quote-to-job, [#1199](https://github.com/Universal-Commerce-Protocol/ucp/discussions/1199) arrival evidence and no-show, [#1165](https://github.com/Universal-Commerce-Protocol/ucp/discussions/1165) quote-first enquiries), live in [saschawitaseck/ucp-commitment-terms](https://github.com/saschawitaseck/ucp-commitment-terms). The field name `final_not_before` comes from #1198 and `withdrawal_deadline` from #1165; here they are placeholders, not proposals for any one protocol.

## Limits

- Not legal advice. The deadline functions cover the EU directive (Art. 9, for distance and off-premises contracts) and the US federal rule only; national and state law add more. They assume the trader gave the required notice of the right (otherwise the EU period is extended by up to 12 months, Art. 10), and that a US sale is in scope of 16 CFR 429 (exclusions in 429.0(a)). Public holidays come from the [`holidays`](https://pypi.org/project/holidays/) package.
- Card authorization windows are those Stripe documents for online payments, read 8 Dec 2026: [standard](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method) 7 days; [extended](https://docs.stripe.com/payments/extended-authorization) 30 days (Mastercard, all merchant categories, not Maestro or Cirrus; Visa for lodging, vehicle rental and cruise lines, and for an extra fee other categories). Stripe itself says to read `capture_before` on the charge for the real window, because the rules change. Card-present payments and other processors differ.
- v0.1 tests one reschedule per offer and does not time-travel a live server; holds expiring and late restatements are covered by the vectors.

## Contributing

`pip install -e ".[dev]" && pre-commit run --all-files && pytest -q`. New vectors are the most useful contribution: a case from your trade or your country that the rules get wrong.

Made by Sascha Witaseck, who is building [Carver](https://meetcarver.com). Licensed under Apache-2.0 (see `LICENSE` and `NOTICE`); the vendored schemas keep their own Apache-2.0 licenses, see `vendor/NOTICE.md`.
