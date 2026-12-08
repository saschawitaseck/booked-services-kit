"""bsk: check a booking API or MCP server against the lifecycle of a booked service.

bsk vectors                         offline JSON vectors against the rules
bsk schemas                         one booked service in ACP and UCP's published schemas
bsk mcp --stdio "python -m reference_server.server"
bsk mcp --url http://127.0.0.1:8765/mcp
bsk http http://127.0.0.1:8766
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict

from . import live, schemas, vectors
from .adapters import HttpTarget, McpTarget


def _print(report: dict, as_json: bool) -> int:
    failed = sum(not r.ok for rs in report.values() for r in rs)
    total = sum(len(rs) for rs in report.values())
    if as_json:
        print(json.dumps({k: [asdict(r) for r in v] for k, v in report.items()}, indent=1))
    else:
        for group, rs in report.items():
            print(f"\n{group}")
            for r in rs:
                print(f"  {'PASS' if r.ok else 'FAIL'}  {r.rule}: {r.detail}")
        print(f"\n{total - failed} passed, {failed} failed")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bsk", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("vectors")
    v.add_argument("dir", nargs="?", default=str(vectors.DEFAULT_DIR))
    sub.add_parser("schemas")
    m = sub.add_parser("mcp")
    g = m.add_mutually_exclusive_group(required=True)
    g.add_argument("--stdio", metavar="COMMAND")
    g.add_argument("--url")
    m.add_argument("--map", help="JSON file renaming operations to the server's tool names")
    h = sub.add_parser("http")
    h.add_argument("base")
    h.add_argument("--map")
    a = p.parse_args(argv)

    if a.cmd == "vectors":
        rows = vectors.run_dir(a.dir)
        bad = [r for r in rows if r[2]]
        for f, name, errs in rows:
            print(f"{'PASS' if not errs else 'FAIL'}  {f}::{name}" + "".join(f"\n      {e}" for e in errs))
        print(f"\n{len(rows) - len(bad)} passed, {len(bad)} failed")
        return 1 if bad else 0
    if a.cmd == "schemas":
        return _print({"ACP 2026-04-17 (7fdd78d)": schemas.acp(), "UCP (72d6977)": schemas.ucp()}, a.json)
    names = json.load(open(a.map)) if a.map else {}
    target = McpTarget(a.stdio, a.url, names) if a.cmd == "mcp" else HttpTarget(a.base, names)
    return _print(asyncio.run(live.run(target, names)), a.json)


if __name__ == "__main__":
    sys.exit(main())
