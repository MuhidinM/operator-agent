"""The only file that knows a market's tool names. It reads them from tools/list and maps our roles onto them.

Transport follows the Week 2 world client (verified-delivery-harness, harness/world.py): streamable HTTP, session header, SSE or JSON.
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import httpx
import yaml

MAP = yaml.safe_load((Path(__file__).resolve().parent.parent / "registry" / "world-map.yaml").read_text(encoding="utf-8"))


class WorldError(Exception):
    """refused: the market answered no. lost: we cannot know whether it happened. missing: the market has no such tool."""

    def __init__(self, msg, kind="lost"):
        super().__init__(msg)
        self.kind = kind


class World:
    def __init__(self, url, token, transport=None, timeout=10.0, on_call=None):
        self.url, self.token = url, token
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=5.0), transport=transport)
        self.session, self.tools, self._ids = None, {}, itertools.count(1)
        self.on_call = on_call or (lambda **k: None)

    async def _rpc(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            msg["id"] = next(self._ids)
        h = {"Authorization": f"Bearer {self.token}", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        try:
            r = await self.http.post(self.url, json=msg, headers=h)
        except httpx.ConnectError as e:
            raise WorldError(f"no connection: {e!r}", "down") from e
        except httpx.HTTPError as e:
            raise WorldError(f"no answer: {type(e).__name__}", "lost") from e
        if r.status_code in (401, 403):
            raise WorldError(f"HTTP {r.status_code}: not allowed", "refused")
        if r.status_code == 404 and self.session and method == "tools/call":
            self.session = None
            await self._hello()
            return await self._rpc(method, params, notify)
        if r.status_code == 429:
            raise WorldError("HTTP 429: too many requests", "down")
        if r.status_code >= 500:
            raise WorldError(f"HTTP {r.status_code}", "lost")  # some faults commit the action and then answer 503
        if r.status_code >= 400:
            raise WorldError(f"HTTP {r.status_code}: {r.text[:200]}", "refused")
        if method == "initialize":
            self.session = r.headers.get("mcp-session-id")
        if notify:
            return None
        try:
            if "text/event-stream" in r.headers.get("content-type", ""):
                data = [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]
                out = next(d for d in data if d.get("id") == msg["id"])
            else:
                out = r.json()
        except (ValueError, StopIteration) as e:
            raise WorldError("unreadable answer", "lost") from e
        if "error" in out:
            raise WorldError(str(out["error"])[:300], "refused")
        return out["result"]

    async def _hello(self):
        await self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "operator-agent", "version": "0.1"}})
        await self._rpc("notifications/initialized", notify=True)

    async def open(self):
        await self._hello()
        tools, cursor = {}, None
        while True:
            r = await self._rpc("tools/list", {"cursor": cursor} if cursor else {})
            tools |= {t["name"]: t for t in r.get("tools", [])}
            cursor = r.get("nextCursor")
            if not cursor:
                break
        self.tools = tools
        return tools

    def tool(self, role) -> str | None:
        return next((n for n in MAP["roles"].get(role, []) if n in self.tools), None)

    def missing(self) -> list[str]:
        return [r for r in MAP["roles"] if not self.tool(r)]

    def _props(self, role) -> dict:
        return (self.tools.get(self.tool(role) or "", {}).get("inputSchema") or {}).get("properties") or {}

    def takes_key(self, role) -> bool:
        return any(k in self._props(role) for k in MAP["args"]["idempotency_key"])

    def fit(self, role, args: dict) -> dict:
        """Our argument names -> the names this tool's schema uses. What the tool does not know is left out."""
        props, out = self._props(role), {}
        for k, v in args.items():
            if v is None:
                continue
            name = next((n for n in MAP["args"].get(k, [k]) if n in props and n not in out), None)
            if name:
                out[name] = v
        need = (self.tools.get(self.tool(role) or "", {}).get("inputSchema") or {}).get("required") or []
        gaps = [n for n in need if n not in out]
        if gaps:
            raise WorldError(f"{self.tool(role)} also needs {gaps}", "refused")
        return out

    async def call(self, role, **args) -> dict:
        name = self.tool(role)
        if not name:
            raise WorldError(f"this market has no tool for {role}", "missing")
        fitted = self.fit(role, args)
        try:
            r = await self._rpc("tools/call", {"name": name, "arguments": fitted})
            v = r.get("structuredContent")
            if v is None:
                text = "".join(c.get("text", "") for c in r.get("content") or [])
                try:
                    v = json.loads(text)
                except ValueError:
                    v = {"text": text}
            if r.get("isError"):
                raise WorldError(str(v)[:300], "refused")
            v = v if isinstance(v, dict) else {"items": v}
            self.on_call(role=role, tool=name, args=fitted, result=v)
            return v
        except WorldError as e:
            self.on_call(role=role, tool=name, args=fitted, error=str(e), error_kind=e.kind)
            raise


def pick(d: dict, name: str, default=None):
    """One field of a market record, whatever that market calls it."""
    for k in MAP["fields"].get(name, [name]):
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


def items(v) -> list:
    """The list inside an answer."""
    if isinstance(v, list):
        return v
    for x in v.values() if isinstance(v, dict) else []:
        if isinstance(x, list):
            return x
        if isinstance(x, dict) and items(x):
            return items(x)
    return []
