"""The practice market as an MCP server, and the driver that sends its events to an operator agent."""
from __future__ import annotations

import json

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from .market import DAY0, TOOLS, Lost, Market, Refused


def app_for(market: Market, token: str) -> FastAPI:
    app = FastAPI()

    @app.post("/mcp")
    async def mcp(req: Request):
        if req.headers.get("authorization") != f"Bearer {token}":
            return JSONResponse({"error": "unauthorized"}, 401)
        m = await req.json()
        mid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
        ok = lambda r: JSONResponse({"jsonrpc": "2.0", "id": mid, "result": r}, headers={"mcp-session-id": "s1"})
        if method == "initialize":
            return ok({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "practice-market", "version": "1"}})
        if method.startswith("notifications/"):
            return Response(status_code=202)
        if method == "tools/list":
            return ok({"tools": TOOLS if market.keys else [_no_key(t) for t in TOOLS]})
        try:
            r = market.call(p.get("name"), p.get("arguments") or {})
            return ok({"content": [{"type": "text", "text": json.dumps(r)}], "structuredContent": r, "isError": False})
        except Refused as e:
            return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
        except Lost:
            return JSONResponse({"error": "service unavailable"}, 503)
    return app


def _no_key(t):
    s = t["inputSchema"]
    return t | {"inputSchema": s | {"properties": {k: v for k, v in s["properties"].items() if k != "idempotency_key"},
                                    "required": [r for r in s["required"] if r != "idempotency_key"]}}


async def play(market: Market, deliver, days=28, log=None):
    """Send every event in order of virtual time. deliver(event) -> answer. A tick comes at 08:00 every day."""
    for d in range(days):
        market.at(d, 8, "tick", {"day": d + 1})
    end = DAY0.replace(hour=0).timestamp() + days * 86400
    while (e := market.next_event()) and market.now.timestamp() < end:
        a = await deliver(e)
        if log:
            log(e, a)


def transport(market, token):
    return httpx.ASGITransport(app=market.app(token) if hasattr(market, "app") else app_for(market, token))
