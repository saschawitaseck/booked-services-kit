"""Drive one server through the lifecycle of each offer it lists and check
every rule on what it returns."""

from __future__ import annotations

from datetime import datetime

from .adapters import READ_OPS, CallError
from .rules import Result, check_booking, check_hold, check_restatement


def check_tools(tools: list[dict], names: dict[str, str]) -> list[Result]:
    """T0: read and write are separate tools, each with a title and the applicable safety hint
    (readOnlyHint: true on reads, destructiveHint: true on tools that modify data), as Anthropic's
    connector checklist asks."""
    by_name = {t["name"]: t for t in tools}
    out = []
    for op in ("get_availability", "get_terms", "place_hold", "convert_hold", "reschedule"):
        t = by_name.get(names.get(op, op))
        if t is None:
            out.append(Result(f"T0 tool {op}", False, "not listed"))
            continue
        ann = t.get("annotations") or {}
        title = t.get("title") or ann.get("title")
        problems = [] if title else ["no title"]
        if op in READ_OPS and ann.get("readOnlyHint") is not True:
            problems.append("read tool without readOnlyHint: true")
        if op not in READ_OPS:
            if ann.get("readOnlyHint") is True:
                problems.append("write tool marked readOnlyHint: true")
            if ann.get("destructiveHint") is not True:
                problems.append("write tool without destructiveHint: true")
        out.append(
            Result(
                f"T0 tool {op}",
                not problems,
                "; ".join(problems)
                or f"title {title!r}, readOnlyHint={ann.get('readOnlyHint')}, "
                f"destructiveHint={ann.get('destructiveHint')}",
            )
        )
    return out


async def run_offer(target, offer: dict) -> list[Result]:
    slots = offer["slots"]
    if len(slots) < 2:
        return [Result("setup", False, f"{offer['offer_id']}: needs two open slots to test a reschedule")]
    oid = offer["offer_id"]
    hold = await target.call("place_hold", {"offer_id": oid, "slot_id": slots[0]["slot_id"]})
    try:
        second = await target.call("place_hold", {"offer_id": oid, "slot_id": slots[0]["slot_id"]})
    except CallError:
        second = None
    out = [check_hold(hold, second)]
    booking = await target.call("convert_hold", {"hold_id": hold["hold_id"]})
    out += check_booking(booking)
    after = await target.call("reschedule", {"booking_id": booking["booking_id"], "slot_id": slots[1]["slot_id"]})
    made = datetime.fromisoformat(after["restated_at"]) if after.get("restated_at") else None
    out += check_restatement(booking, after, made)
    return out


async def run(target, names: dict[str, str] | None = None) -> dict[str, list[Result]]:
    names = names or {}
    report: dict[str, list[Result]] = {}
    async with target as t:
        tools = await t.tools()
        if tools is not None:
            report["tools"] = check_tools(tools, names)
        avail = await t.call("get_availability", {})
        for offer in avail["offers"]:
            try:
                report[offer["offer_id"]] = await run_offer(t, offer)
            except (CallError, KeyError, ValueError) as e:
                report[offer["offer_id"]] = [Result("run", False, f"{type(e).__name__}: {e}")]
    return report
