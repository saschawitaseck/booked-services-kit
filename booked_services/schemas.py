"""Express one booked service in published protocol schemas, offline, and
report which lifecycle rows each schema can carry.

Pinned, vendored copies (see vendor/NOTICE.md):
  ACP spec/2026-04-17  openapi.delegate_payment.yaml, the delegated payment `Allowance`  (commit 7fdd78d)
  UCP                  common/types/payment_term.json and what it references        (commit 72d6977)

The example is the kitchen job in Austria from vectors/: booked Fri 18 Dec 2026,
fitted Mon 11 Jan 2027 08:00-12:00, 20% deposit at booking, balance after the
job, 48 h to contest. F = Wed 13 Jan 2027 12:00 +01:00.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import yaml
from referencing import Registry, Resource

from .rules import Result

VENDOR = Path(__file__).resolve().parent.parent / "vendor"
F = "2027-01-13T12:00:00+01:00"
WITHDRAWAL_END = "2027-01-05T00:00:00+01:00"


def _validate(schema: dict, inst: dict, registry: Registry | None = None) -> str | None:
    cls = jsonschema.validators.validator_for(schema)
    v = cls(schema, registry=registry) if registry is not None else cls(schema)
    errs = sorted(v.iter_errors(inst), key=lambda e: list(e.path))
    return "; ".join(e.message for e in errs) or None


def acp() -> list[Result]:
    api = yaml.safe_load((VENDOR / "acp-2026-04-17/openapi.delegate_payment.yaml").read_text())
    allowance = api["components"]["schemas"]["Allowance"]
    base = {
        "reason": "one_time",
        "max_amount": 120000,
        "currency": "eur",
        "checkout_session_id": "csn_1",
        "merchant_id": "kitchen_fitter_1",
        "expires_at": F,
    }
    out = []
    err = _validate(allowance, base)
    out.append(Result("ACP S1/R3 one allowance for the full price, expiring at F", err is None, err or "valid"))
    err = _validate(allowance, {**base, "reason": "deposit_and_balance"})
    out.append(Result("ACP S2 deposit now, balance later (two charges)", err is None, err or "valid"))
    err = _validate(allowance, {**base, "final_not_before": F})
    out.append(Result("ACP S6 carry final_not_before", err is None, err or "valid"))
    return out


def ucp() -> list[Result]:
    reg = Registry()
    schemas = {}
    for f in (VENDOR / "ucp-72d6977").glob("*.json"):
        d = json.loads(f.read_text())
        schemas[f.stem] = d
        reg = reg.with_resource(d["$id"], Resource.from_contents(d))
    term = {
        "id": "t1",
        "title": "Deposit + balance after the job",
        "schedules": [
            {"id": "dep", "type": "immediate", "description": {"plain": "20% deposit at booking"}, "amount": 24000},
            {
                "id": "bal",
                "type": "deferred",
                "description": {"plain": "Balance after the job"},
                "due_at": "2027-01-11T12:00:00+01:00",
                "amount": 96000,
            },
        ],
    }
    out = []
    err = _validate(schemas["payment_term"], term, reg)
    out.append(Result("UCP S2 deposit now, balance later (payment_term.schedules)", err is None, err or "valid"))
    named = set()

    def walk(o):
        if isinstance(o, dict):
            named.update((o.get("properties") or {}).keys())
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(schemas["payment_term"])
    walk(schemas["payment_schedule"])
    extra = {**term, "withdrawal_deadline": WITHDRAWAL_END, "final_not_before": F}
    err = _validate(schemas["payment_term"], extra, reg)
    has = {"final_not_before", "withdrawal_deadline"} & named
    out.append(
        Result(
            "UCP S6 carry final_not_before",
            bool(has),
            f"validates ({'no error' if err is None else err}) only because additionalProperties is "
            f"{schemas['payment_term'].get('additionalProperties')}; named fields: {sorted(has) or 'none'}",
        )
    )
    return out
