"""Two ways to reach a server: MCP (stdio command or Streamable HTTP URL) and
plain JSON over HTTP (POST <base>/<operation>). Both expose the same five
operations; `--map` renames them for a server that uses other tool names."""

from __future__ import annotations

import json
import shlex
import urllib.error
import urllib.request

OPERATIONS = ("get_availability", "get_terms", "place_hold", "convert_hold", "reschedule")
READ_OPS = {"get_availability", "get_terms"}


class CallError(Exception):
    pass


class HttpTarget:
    kind = "http"

    def __init__(self, base: str, names: dict[str, str] | None = None):
        self.base, self.names = base.rstrip("/"), names or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def tools(self):
        return None

    async def call(self, op: str, args: dict) -> dict:
        req = urllib.request.Request(
            f"{self.base}/{self.names.get(op, op)}",
            data=json.dumps(args).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 (user-supplied target)
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise CallError(e.read().decode(errors="replace")) from None


class McpTarget:
    kind = "mcp"

    def __init__(
        self, stdio: str | None = None, url: str | None = None, names: dict[str, str] | None = None, server=None
    ):
        from mcp import Client, StdioServerParameters

        if server is not None:  # an in-process MCPServer, used by the test suite
            self._client = Client(server)
        elif stdio:
            cmd = shlex.split(stdio)
            self._client = Client(StdioServerParameters(command=cmd[0], args=cmd[1:]))
        else:
            self._client = Client(url)
        self.names = names or {}

    async def __aenter__(self):
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc):
        return await self._client.__aexit__(*exc)

    async def tools(self) -> list[dict]:
        res = await self._client.list_tools()
        return [t.model_dump(by_alias=True, exclude_none=True) for t in res.tools]

    async def call(self, op: str, args: dict) -> dict:
        r = await self._client.call_tool(self.names.get(op, op), args)
        text = " ".join(getattr(c, "text", "") for c in r.content)
        if r.is_error:
            raise CallError(text)
        if r.structured_content is not None:
            return r.structured_content
        return json.loads(text)
