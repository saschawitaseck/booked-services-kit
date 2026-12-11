"""One booked service, expressed in each protocol's published schema or model.

Worked example (Austria, EU law): a kitchen fitter's job booked online on
Fri 18 Dec 2026; the fitter arrives Mon 11 Jan 2027 between 08:00 and 12:00;
20% deposit at booking, balance after the job; the buyer can contest a
no-show or a bad job for 48 h after the window closes.
Pinned sources: UCP 72d6977, ACP 7fdd78d (spec/2026-04-17), AP2 e1ea56d,
USP c941ac7. Run offline.
"""
import json, os, sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import jsonschema, yaml
from referencing import Registry, Resource
from deadline import eu_14_day_deadline

B = ZoneInfo("Europe/Vienna")
UCP = os.environ["UCP_DIR"] + "/source/schemas"  # checkout of Universal-Commerce-Protocol/ucp at 72d6977
ACP = os.environ["ACP_DIR"] + "/spec/2026-04-17"  # agentic-commerce-protocol at 7fdd78d
AP2 = os.environ["AP2_DIR"] + "/code/sdk/python"  # google-agentic-commerce/AP2 at e1ea56d

print("== 1. The instants the job implies")
booked = date(2026, 12, 18)
at_holidays = {date(2026, 12, 25), date(2026, 12, 26), date(2027, 1, 1), date(2027, 1, 6)}
wd_end = eu_14_day_deadline(booked, at_holidays, "Europe/Vienna")
naive = datetime.combine(booked + timedelta(days=14), datetime.min.time(), B)
print(f"withdrawal period ends (exclusive): {wd_end:%a %d %b %Y %H:%M} CET "
      f"(14 calendar days alone would say {naive:%a %d %b}, a public holiday; Reg. 1182/71 Art. 3(4) moves it to the next working day)")
window_close = datetime(2027, 1, 11, 12, 0, tzinfo=B)
F = max(window_close + timedelta(hours=48), wd_end)
print(f"F = max(window close + 48 h contest, withdrawal end) = {F:%a %d %b %Y %H:%M} CET")
slip_close = datetime(2027, 1, 25, 12, 0, tzinfo=B)
F2 = max(slip_close + timedelta(hours=48), wd_end)
print(f"if the job is moved two weeks to Mon 25 Jan: F = {F2:%a %d %b %Y %H:%M} CET")

print("\n== 2. UCP: deposit + balance as a payment term")
reg = Registry()
for dp, _, fs in os.walk(UCP):
    for f in fs:
        if f.endswith(".json"):
            d = json.load(open(os.path.join(dp, f)))
            if "$id" in d:
                reg = reg.with_resource(d["$id"], Resource.from_contents(d))
term_schema = json.load(open(f"{UCP}/common/types/payment_term.json"))
amount = lambda v: {"amount": v, "currency": "EUR"}
amt_schema = json.load(open(f"{UCP}/common/types/amount.json"))
print("amount.json shape:", json.dumps(amt_schema.get("properties", amt_schema.get("type")))[:160])
def validate(schema, inst, registry=None):
    cls = jsonschema.validators.validator_for(schema)
    v = cls(schema, registry=registry) if registry is not None else cls(schema)
    errs = sorted(v.iter_errors(inst), key=lambda e: list(e.path))
    return "valid" if not errs else "INVALID: " + "; ".join(e.message[:110] for e in errs[:2])

term = {"id": "t1", "title": "Deposit + balance after the job", "schedules": [
    {"id": "dep", "type": "immediate", "description": {"plain": "20% deposit, charged at booking"}, "amount": 24000},
    {"id": "bal", "type": "deferred", "description": {"plain": "Balance, charged after the job is done"},
     "due_at": "2027-01-11T12:00:00+01:00", "amount": 96000}]}
print("deposit now + balance after the job:", validate(term_schema, term, reg))
term_wd = json.loads(json.dumps(term)); term_wd["withdrawal_deadline"] = wd_end.isoformat()
term_wd["final_not_before"] = F.isoformat()
print("same term + withdrawal_deadline + final_not_before:", validate(term_schema, term_wd, reg),
      "(open schema: accepted as unknown keys; no UCP field has these meanings)")
props = set()
for dp, _, fs in os.walk(UCP):
    for f in fs:
        if f.endswith(".json"):
            def walk(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k == "properties" and isinstance(v, dict): props.update(v.keys())
                        walk(v)
                elif isinstance(o, list):
                    for x in o: walk(x)
            walk(json.load(open(os.path.join(dp, f))))
look = ["withdrawal_deadline", "final_not_before", "reschedule", "no_show", "cancellation_fee", "expires_at", "due_at", "hold_id"]
print(f"UCP property names ({len(props)} distinct across all schemas) containing:",
      {k: sorted(p for p in props if k in p) for k in look})

print("\n== 3. ACP (2026-04-17): the delegated payment allowance")
dp_api = yaml.safe_load(open(f"{ACP}/openapi/openapi.delegate_payment.yaml"))
allow = dp_api["components"]["schemas"]["Allowance"]
base = {"reason": "one_time", "max_amount": 120000, "currency": "eur",
        "checkout_session_id": "csn_1", "merchant_id": "fitter_1", "expires_at": F.isoformat()}
print("reason enum:", allow["properties"]["reason"]["enum"], "| additionalProperties:", allow.get("additionalProperties"))
print("one_time allowance for the full price, expiring at F:", validate(allow, base))
print("an allowance for two charges (deposit, then balance):", validate(allow, {**base, "reason": "deposit_and_balance"}))
print("one_time + a second amount field:", validate(allow, {**base, "balance_amount": 96000}))
co = json.load(open(f"{ACP}/json-schema/schema.agentic_checkout.json"))
txt = json.dumps(co)
print("ACP checkout schema mentions:", {k: (k in txt) for k in ["withdraw", "reschedul", "no_show", "deposit", "appointment", "service_date", "cancellation_fee"]})

print("\n== 4. AP2 (e1ea56d): the payment request item")
sys.path.insert(0, AP2)
from ap2.models.payment_request import PaymentItem, PaymentCurrencyAmount
f = PaymentItem.model_fields["refund_period"]
print("PaymentItem.refund_period:", f.annotation.__name__, "default", f.default, "|", f.description)
item = PaymentItem(label="Kitchen fitting", amount=PaymentCurrencyAmount(currency="EUR", value=1200.0), refund_period=14)
print("refund_period=14 accepted:", item.refund_period, "-> booked + 14 days =", f"{booked + timedelta(days=14):%a %d %b}",
      "| the law's instant is", f"{wd_end - timedelta(days=1):%a %d %b} (end of day)")
from ap2.models import mandate
print("AP2 mandate expiry fields:", [n for c in (mandate.IntentMandate, mandate.CartContents) for n in c.model_fields if "expir" in n])
print("CartMandate docstring on expiry:", [l.strip() for l in (mandate.CartMandate.__doc__ or "").splitlines() if "expir" in l.lower()][:1])

print("\n== 5. USP (c941ac7): the scheduling protocol's own vectors")
import subprocess
USP = os.environ["USP_DIR"]  # wix/universal-scheduling-protocol at c941ac7
out = subprocess.run([sys.executable, "tools/usp_check.py", "vectors"], cwd=USP, capture_output=True, text=True).stdout
print("usp_check vectors:", [l for l in out.splitlines() if l.startswith("vectors:")])
spec = open(f"{USP}/specification.md").read()
for h in ["### 4.2 Hold", "#### 5.3.6 Reschedule Booking", "#### 8.5.7 Deposit and Refund Rules", "#### 11.1.4 Cancellation Fee Waiver"]:
    print(f"  {h!r}: line {spec[:spec.index(h)].count(chr(10)) + 1}")
import re as _re
print("  vectors on deposits:", sorted(f for f in os.listdir(f"{USP}/tests/vectors/flow") if "deposit" in f))
print("  vectors on withdrawal:", sorted(f for f in os.listdir(f"{USP}/tests/vectors/flow") if "withdrawal" in f))
print("  'no-show' / 'no_show' occurrences in specification.md:", len(_re.findall(r"no[-_ ]show", spec, _re.I)))
print("  'final_not_before' or 'finality' in USP:", bool(_re.search(r"final_not_before|finality", spec, _re.I)))
