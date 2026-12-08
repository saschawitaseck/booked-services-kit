"""Reference server for booked services: the same five operations over MCP
(stdio or Streamable HTTP) or plain JSON over HTTP.

Read tools and write tools are separate, and every tool carries a title and
safety hints (readOnlyHint / destructiveHint), as Anthropic's connector
directory asks for.

    python -m reference_server.server                       # MCP over stdio
    python -m reference_server.server --mcp-http 8765       # MCP, Streamable HTTP
    python -m reference_server.server --http 8766           # plain JSON over HTTP
    ... --now 2026-12-18T10:00:00+01:00 --fault stale_f     # pin the clock, add a fault
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .store import FAULTS, Error, Store

READ = {"read_only_hint": True, "destructive_hint": False, "idempotent_hint": True, "open_world_hint": False}


def build_mcp(store: Store) -> MCPServer:
    mcp = MCPServer(
        "booked-services-reference",
        version="0.1.0",
        log_level="ERROR",
        instructions="Sample businesses only. Holds, bookings and payments here are not real.",
    )

    def tool(title: str, **hints):
        if "no_annotations" in store.faults:
            return mcp.tool()
        return mcp.tool(title=title, annotations=ToolAnnotations(title=title, **hints))

    def call(fn, *args):
        try:
            return fn(*args)
        except Error as e:  # an expected refusal: report it as a tool error, with the reason
            raise ToolError(str(e)) from None

    @tool("Get availability", **READ)
    def get_availability() -> dict:
        """List the sample businesses, what each sells, and the open slots. Reads only."""
        return store.availability()

    @tool("Get terms", **READ)
    def get_terms(offer_id: str) -> dict:
        """Return an offer's terms: price, deposit, arrival and contest windows, withdrawal rule,
        instrument and no-show terms. Reads only."""
        return call(store.terms, offer_id)

    @tool(
        "Place hold",
        read_only_hint=False,
        destructive_hint="write_not_destructive" not in store.faults,
        idempotent_hint=False,
        open_world_hint=False,
    )
    def place_hold(offer_id: str, slot_id: str) -> dict:
        """Reserve one slot for 15 minutes without payment. Creates a hold; changes nothing else."""
        return call(store.hold, offer_id, slot_id)

    @tool(
        "Convert hold to booking",
        read_only_hint=False,
        destructive_hint=True,
        idempotent_hint=False,
        open_world_hint=False,
    )
    def convert_hold(hold_id: str) -> dict:
        """Turn a hold into a booking: consumes the hold and places the (sample) payment instrument."""
        return call(store.convert, hold_id)

    @tool(
        "Reschedule booking", read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False
    )
    def reschedule(booking_id: str, slot_id: str) -> dict:
        """Move a booking to another slot. Same booking, new version, restated final_not_before."""
        return call(store.reschedule, booking_id, slot_id)

    return mcp


def serve_http(store: Store, port: int) -> None:
    ops = {
        "get_availability": lambda a: store.availability(),
        "get_terms": lambda a: store.terms(a["offer_id"]),
        "place_hold": lambda a: store.hold(a["offer_id"], a["slot_id"]),
        "convert_hold": lambda a: store.convert(a["hold_id"]),
        "reschedule": lambda a: store.reschedule(a["booking_id"], a["slot_id"]),
    }

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            name = self.path.strip("/")
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}"
            if name not in ops:
                code, out = 404, {"error": f"unknown operation {name!r}"}
            else:
                try:
                    code, out = 200, ops[name](json.loads(body))
                except Error as e:
                    code, out = 409, {"error": str(e)}
                except (KeyError, ValueError) as e:
                    code, out = 400, {"error": f"bad request: {e}"}
            data = json.dumps(out).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--now", help="pin the clock (RFC 3339 with offset)")
    p.add_argument("--fault", action="append", default=[], choices=sorted(FAULTS))
    g = p.add_mutually_exclusive_group()
    g.add_argument("--http", type=int, metavar="PORT", help="plain JSON over HTTP on 127.0.0.1")
    g.add_argument("--mcp-http", type=int, metavar="PORT", help="MCP Streamable HTTP on 127.0.0.1")
    a = p.parse_args()
    store = Store(a.now, set(a.fault))
    if a.http:
        serve_http(store, a.http)
    elif a.mcp_http:
        build_mcp(store).run("streamable-http", host="127.0.0.1", port=a.mcp_http)
    else:
        build_mcp(store).run("stdio")


if __name__ == "__main__":
    main()
