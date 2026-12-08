"""Run the JSON test vectors in vectors/ against the rules in rules.py.

The vectors are language-neutral: another implementation can load the same
files and must reach the same results."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .rules import Result, check_booking, check_restatement, effective_f, instant, withdrawal_end

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "vectors"


def _compare(results: list[Result], expect: dict) -> list[str]:
    by_rule = {r.rule: r for r in results}
    errs = []
    for rule, want in expect.get("rules", {}).items():
        r = by_rule.get(rule)
        if r is None:
            errs.append(f"{rule}: not evaluated")
        elif r.ok is not want["ok"]:
            errs.append(f"{rule}: expected ok={want['ok']}, got ok={r.ok} ({r.detail})")
        elif "outcome" in want and r.data.get("outcome") != want["outcome"]:
            errs.append(f"{rule}: expected outcome {want['outcome']}, got {r.data.get('outcome')}")
    return errs


def run_case(kind: str, case: dict) -> list[str]:
    exp = case["expect"]
    if kind == "withdrawal":
        got = withdrawal_end(case["rule"], instant(case["concluded_at"]), case["jurisdiction"], case["tz"])
        want = instant(exp["ends"]) if exp["ends"] else None
        return [] if got == want else [f"ends: expected {exp['ends']}, got {got.isoformat() if got else None}"]
    if kind == "booking":
        errs = _compare(check_booking(case["record"]), exp)
        if "F" in exp and effective_f(case["record"]) != instant(exp["F"]):
            errs.append(f"F: expected {exp['F']}, got {effective_f(case['record']).isoformat()}")
        return errs
    if kind == "restatement":
        made = datetime.fromisoformat(case["made_at"]) if case.get("made_at") else None
        errs = _compare(check_restatement(case["before"], case["after"], made), exp)
        if "F" in exp and effective_f(case["after"]) != instant(exp["F"]):
            errs.append(f"F: expected {exp['F']}, got {effective_f(case['after']).isoformat()}")
        return errs
    raise ValueError(f"unknown vector kind {kind!r}")


def run_dir(path: Path = DEFAULT_DIR) -> list[tuple[str, str, list[str]]]:
    out = []
    for f in sorted(Path(path).glob("*.json")):
        doc = json.loads(f.read_text())
        for case in doc["cases"]:
            out.append((f.name, case["name"], run_case(doc["kind"], case)))
    return out
