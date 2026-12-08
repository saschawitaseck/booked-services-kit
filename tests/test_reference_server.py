import asyncio

import pytest

from booked_services.adapters import HttpTarget, McpTarget
from booked_services.live import run
from reference_server.server import build_mcp
from reference_server.store import FAULTS, Store

from .conftest import NOW, ROOT


def failing(report) -> set[tuple[str, str]]:
    return {(group, r.rule) for group, rs in report.items() for r in rs if not r.ok}


def run_in_process(*faults):
    return asyncio.run(run(McpTarget(server=build_mcp(Store(NOW, set(faults))))))


def test_reference_passes_every_rule_in_process():
    report = run_in_process()
    assert failing(report) == set()
    assert set(report) == {"tools", "kitchen-fitting", "local-move", "event-hire"}
    assert sum(len(rs) for rs in report.values()) == 32


def test_reference_passes_over_mcp_stdio():
    cmd = f"python -m reference_server.server --now {NOW}"
    import sys

    cmd = cmd.replace("python", sys.executable, 1)
    report = asyncio.run(run(McpTarget(stdio=cmd)))
    assert failing(report) == set()


def test_reference_passes_over_mcp_streamable_http(server_process):
    port = server_process("--mcp-http")
    report = asyncio.run(run(McpTarget(url=f"http://127.0.0.1:{port}/mcp")))
    assert failing(report) == set() and "tools" in report


def test_reference_passes_over_plain_http(server_process):
    port = server_process("--http")
    report = asyncio.run(run(HttpTarget(f"http://127.0.0.1:{port}")))
    assert failing(report) == set() and "tools" not in report


ALL = ("kitchen-fitting", "local-move", "event-hire")
HELD = ("kitchen-fitting", "local-move")
EXPECTED = {
    "naive_withdrawal": {("kitchen-fitting", "W1 withdrawal")},
    "f_too_early": {(o, "F1 final_not_before") for o in ALL},
    "stale_f": {(o, r) for o in ALL for r in ("S1 reschedule", "F1 final_not_before")},
    "no_lapse_clause": {(o, "R3 instrument (after reschedule)") for o in HELD},
    "overstated_expiry": {(o, r) for o in HELD for r in ("R3 instrument", "R3 instrument (after reschedule)")},
    "double_hold": {(o, "H1 hold") for o in ALL},
    "balance_early": {(o, "D1 deposit+balance") for o in ALL},
    "no_attendance_source": {(o, "N1 no-show") for o in ALL},
    "write_not_destructive": {("tools", "T0 tool place_hold")},
    "no_annotations": {
        ("tools", f"T0 tool {op}")
        for op in ("get_availability", "get_terms", "place_hold", "convert_hold", "reschedule")
    },
}


def test_every_fault_has_an_expectation():
    assert set(EXPECTED) == set(FAULTS)


@pytest.mark.parametrize("fault", sorted(EXPECTED))
def test_each_fault_fails_exactly_its_rule(fault):
    assert failing(run_in_process(fault)) == EXPECTED[fault]


def test_cli_exit_codes():
    import subprocess
    import sys

    ok = subprocess.run([sys.executable, "-m", "booked_services", "vectors"], cwd=ROOT, capture_output=True)
    assert ok.returncode == 0
    bad = subprocess.run([sys.executable, "-m", "booked_services", "schemas"], cwd=ROOT, capture_output=True, text=True)
    assert bad.returncode == 1 and "2 passed, 3 failed" in bad.stdout
