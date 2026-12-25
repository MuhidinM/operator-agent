"""The only file that knows how to talk to a market. Names come from tools/list and registry/world-map.yaml, never from code.

Transport, and opening the {ok, data: {response}} wrapper, follow the Week 2 world client (verified-delivery-harness, harness/world.py),
which learned them from real Sim Hours runs.
"""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import re
from pathlib import Path

import httpx
import yaml

MAP = yaml.safe_load((Path(__file__).resolve().parent.parent / "registry" / "world-map.yaml").read_text(encoding="utf-8"))
OUTAGE = re.compile(r"unavailable|\b50[0-4]\b|time[d ]?-?out|try again|temporar|overload|too many requests|rate limit|\b429\b|internal error", re.I)
CONNECT_S = 2.5  # practice run 4: one connection hung for 10 s, the next took 0.2 s
READING = re.compile(r"(^|_)(list|get|read|inbox|metrics)(_|$)")  # tools that only read, by their name
READS = {"list_prospects", "get_prospect", "read_thread", "order_status"}


class WorldError(Exception):
    """kind: refused (the market said no), missing (no such tool), gap (it needs an argument we do not have),
    down / temporary / stopped (this call certainly did nothing), lost (we cannot know whether it happened)."""

    def __init__(self, msg, kind="lost"):
        super().__init__(msg)
        self.kind = kind


def line():
    """Our side of the connection. Retries: only a connection that never came about. An idle one is kept for 30 s and not 5: on 25 December 4 of 40 new connections to the platform failed."""
    return httpx.AsyncHTTPTransport(retries=1, limits=httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=30))


class World:
    def __init__(self, url, token, transport=None, on_call=None):
        self.url, self.token = url, token
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=CONNECT_S), transport=transport or line())
        self.session, self.tools, self._ids = None, {}, itertools.count(1)
        self.on_call = on_call or (lambda **k: None)
        self.may_write = lambda: True
        self.until = 0.0  # when the event being worked on has to be answered

    @contextlib.asynccontextmanager
    async def _quiet(self):
        yield

    def at_work(self, yes: bool):
        """Only a market that answers one call at a time has to know (desk.py)."""

    async def _rpc(self, method, params=None, notify=False, write=False, again=True):
        msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            msg["id"] = next(self._ids)
        h = {"Authorization": f"Bearer {self.token}", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        if write and not self.may_write():  # directly before the request leaves, also on the second try below
            raise WorldError("the owner has stopped this run", "stopped")
        try:
            r = await self.http.post(self.url, json=msg, headers=h)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:  # nothing has left us
            raise WorldError(f"no connection: {e!r}", "down") from e
        except httpx.HTTPError as e:
            raise WorldError(f"no answer: {type(e).__name__}", "lost") from e
        if r.status_code == 404 and self.session and method == "tools/call" and again:
            self.session = None
            await self._hello()
            return await self._rpc(method, params, notify, write, again=False)
        if r.status_code in (401, 403, 425, 429):
            raise WorldError(f"HTTP {r.status_code}", "temporary")
        if r.status_code >= 500 or r.status_code == 408:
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
                out = next(d for d in data if isinstance(d, dict) and d.get("id") == msg["id"])
            else:
                out = r.json()
        except (ValueError, StopIteration) as e:
            raise WorldError("unreadable answer", "lost") from e
        if isinstance(out, dict) and out.get("error"):
            raise WorldError(str(out["error"])[:300], "lost" if OUTAGE.search(str(out["error"])) else "refused")
        if not isinstance(out, dict) or not isinstance(out.get("result"), dict):
            raise WorldError("unreadable answer", "lost")
        return out["result"]

    async def _hello(self):
        await self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "operator-agent", "version": "0.1"}})
        await self._rpc("notifications/initialized", notify=True)

    async def open(self, seconds=10.0):
        try:
            async with asyncio.timeout(seconds):
                await self._hello()
                tools, cursor = {}, None
                for _ in range(20):
                    r = await self._rpc("tools/list", {"cursor": cursor} if cursor else {})
                    tools |= {t["name"]: t for t in r.get("tools", [])}
                    cursor = r.get("nextCursor")
                    if not cursor:
                        break
        except TimeoutError as e:
            raise WorldError("no answer to tools/list", "down") from e
        self.tools = tools
        return tools

    def tool(self, role) -> str | None:
        return next((n for n in MAP["roles"].get(role, []) if n in self.tools), None)

    def missing(self) -> list[str]:
        return [r for r in MAP["roles"] if not self.tool(r)]

    def gaps(self) -> dict[str, list[str]]:
        """Arguments the tools insist on and we have no name for. Known right after tools/list, before anything is sent."""
        ours = {n for names in MAP["args"].values() for n in names}
        out = {}
        for role in MAP["roles"]:
            s = self._schema(role)
            need = [n for n in s.get("required") or [] if n not in ours and _filler((s.get("properties") or {}).get(n)) is None]
            if need:
                out[role] = need
        return out

    def _schema(self, role) -> dict:
        t = self.tools.get(self.tool(role) or "", {})
        return t.get("inputSchema") or t.get("input_schema") or {}

    def takes_key(self, role) -> bool:
        return any(k in (self._schema(role).get("properties") or {}) for k in MAP["args"]["idempotency_key"])

    def fit(self, role, args: dict) -> dict:
        """Our argument names, stage names and value types -> what this tool's schema wants."""
        s, out = self._schema(role), {}
        props = s.get("properties") or {}
        args = {k: v for k, v in args.items() if v is not None}
        slot = lambda k: next((n for n in MAP["args"].get(k, [k]) if n in props and n not in out), None)
        if "details" in args and not slot("details"):  # no room for details: put them into the text, so the owner still sees them
            args["action"] = f"{args.get('action', '')}\n" + "\n".join(f"{k}: {v}" for k, v in args.pop("details").items())
        for k, v in args.items():
            n = slot(k)
            if n:
                out[n] = _as_type(_stage_out(v, props[n]) if k == "stage" else v, props[n], n)
        for n in s.get("required") or []:
            if n not in out:
                if (v := _filler(props.get(n))) is None:
                    raise WorldError(f"{self.tool(role)} needs '{n}', which we have no value for", "gap")
                out[n] = v
        return out

    async def call(self, role, seconds=8.0, **args) -> dict:
        name = self.tool(role)
        if not name:
            raise WorldError(f"this market has no tool for {role}", "missing")
        fitted = self.fit(role, args)
        try:
            try:
                async with asyncio.timeout(max(seconds, 0.05)):
                    v = _open(await self._rpc("tools/call", {"name": name, "arguments": fitted}, write=role not in READS))
            except TimeoutError as e:
                raise WorldError(f"no answer in {seconds:.0f} s", "lost") from e
            self.on_call(role=role, tool=name, args=fitted, result=v)
            return v
        except WorldError as e:
            self.on_call(role=role, tool=name, args=fitted, error=str(e), error_kind=e.kind)
            raise

    async def look(self, seconds=15.0) -> dict[str, list]:
        """Read everything that can be read, once, before anything is written: every reading tool that needs no argument, then the
        details behind the ids those answers name. Returns tool -> [{args, answer or error}]."""
        out, end = {}, asyncio.get_running_loop().time() + seconds
        need = {n: (t.get("inputSchema") or t.get("input_schema") or {}).get("required") or [] for n, t in self.tools.items() if READING.search(n)}

        async def one(name, args):
            left = end - asyncio.get_running_loop().time()
            if left < 0.5:
                return
            try:
                async with asyncio.timeout(min(left, 8.0)):
                    v = {"args": args, "answer": _open(await self._rpc("tools/call", {"name": name, "arguments": args}))}
            except (WorldError, TimeoutError) as e:
                v = {"args": args, "error": str(e) or "no answer in time"}
            out.setdefault(name, []).append(v)
        await asyncio.gather(*(one(n, {}) for n, req in need.items() if not req))
        ids = _ids_in([x["answer"] for rows in out.values() for x in rows if "answer" in x])
        await asyncio.gather(*(one(n, {req[0]: i}) for n, req in need.items() if len(req) == 1 for i in ids.get(req[0], [])[:40]))
        return out

    async def list_all(self, role, end_in=20.0) -> list[dict]:
        """All records that carry a contact id, over all pages."""
        out, cursor, seen, end = {}, None, set(), asyncio.get_running_loop().time() + end_in
        props = self._schema(role).get("properties") or {}
        for _ in range(50):
            v = await self.call(role, seconds=min(8.0, end - asyncio.get_running_loop().time()), **({"cursor": cursor} if cursor else {}))
            for r in items(v, "contact"):
                out[str(pick(r, "contact"))] = r
            cursor = pick(v, "cursor")
            if not cursor or str(cursor) in seen or not any(n in props for n in MAP["args"]["cursor"]):
                break
            seen.add(str(cursor))
        return list(out.values())


def _ids_in(v, found=None) -> dict[str, list]:
    """Every "..._id" (and "id" under a list named after its things: "pages": [{"id": 1}] is page_id 1) in these answers."""
    found = {} if found is None else found

    def add(k, x):
        if isinstance(x, (str, int)) and x not in found.setdefault(k, []):
            found[k].append(x)
    for x in v if isinstance(v, list) else []:
        _ids_in(x, found)
    for k, x in v.items() if isinstance(v, dict) else []:
        if k.endswith("_id"):
            add(k, x)
        for y in x if isinstance(x, list) else []:
            if isinstance(y, dict) and "id" in y:
                add(re.sub(r"s$", "", k) + "_id", y["id"])
        _ids_in(x, found)
    return found


def _filler(prop) -> object | None:
    if not isinstance(prop, dict):
        return None
    if prop.get("default") is not None:
        return prop["default"]
    return prop["enum"][0] if len(prop.get("enum") or []) == 1 else prop.get("const")


def _as_type(v, prop, name):
    """Exact conversions only: '1' to 1, 1200.0 to 1200, an object to text. Anything else is a gap we report, not a guess."""
    t = prop.get("type") if isinstance(prop, dict) else None
    t = t[0] if isinstance(t, list) and t else t
    if t == "string" and not isinstance(v, str):
        return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else f"{v:g}" if isinstance(v, float) else str(v)
    if t in ("integer", "number") and isinstance(v, str):
        if not re.fullmatch(r"-?\d+(\.\d+)?", v):
            raise WorldError(f"'{name}' must be a number and we have {v!r}", "gap")
        v = float(v)
    if t == "integer" and isinstance(v, float):
        if v != int(v):
            raise WorldError(f"'{name}' must be a whole number and we have {v}", "gap")
        return int(v)
    return v


def _stage_out(stage, prop):
    allowed = (prop or {}).get("enum")
    if not allowed:
        return stage
    for n in MAP["stages"].get(stage, [stage]):
        if n in allowed:
            return n
    raise WorldError(f"this market has no stage for '{stage}' (it knows {allowed})", "gap")


def stage_in(name) -> str | None:
    """A market's stage name -> ours, or None when we do not know it."""
    n = re.sub(r"[\s-]+", "_", str(name or "").strip().lower())
    return next((ours for ours, theirs in MAP["stages"].items() if n in theirs), None)


def _open(r: dict) -> dict:
    """The record inside a tool's answer. An outage reported inside an answer counts as lost: the action may have been done."""
    v = r.get("structuredContent")
    if v is None:
        text = "".join(str(c.get("text", "")) for c in r.get("content") or [] if isinstance(c, dict))
        try:
            v = json.loads(text)
        except ValueError:
            v = {"text": text}
    if r.get("isError"):
        raise WorldError(str(v)[:300], "lost" if OUTAGE.search(str(v)) else "refused")
    if isinstance(v, dict) and "ok" in v and ("data" in v or "error" in v):
        d = v.get("data")
        state = str(d.get("status", "")) if isinstance(d, dict) else ""
        inner = d.get("response") if isinstance(d, dict) and "response" in d else d
        err = v.get("error") or (inner.get("error") if isinstance(inner, dict) else None)
        if OUTAGE.search(state) or err and OUTAGE.search(str(err)):
            raise WorldError(f"{state} {err}"[:300], "lost")
        if not v["ok"] or err:
            raise WorldError(str(err or v)[:300], "refused")
        v = inner
    return v if isinstance(v, dict) else {"items": v}


def pick(d: dict, name: str, default=None):
    """One field of a market record, whatever that market calls it."""
    for k in MAP["fields"].get(name, [name]):
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


def words(v) -> str | None:
    """A name, company or address as text, also when the market sends an object."""
    if isinstance(v, dict):
        v = next((v[k] for k in ("name", "email", "address", "title", "id") if v.get(k)), None)
    return None if v is None else str(v)


def truth(v) -> bool | None:
    """Yes, no, or None when we cannot tell."""
    if isinstance(v, (bool, int)):
        return bool(v)
    t = str(v).strip().lower()
    return True if t in ("yes", "true", "y", "1") else False if t in ("no", "false", "n", "0", "none", "") else None


def items(v, having=None) -> list[dict]:
    """The list of records inside an answer; with `having`, the list whose records carry that field."""
    if isinstance(v, list):
        rows = [x for x in v if isinstance(x, dict)]
        return [x for x in rows if pick(x, having) is not None] if having else rows
    for x in v.values() if isinstance(v, dict) else []:
        if isinstance(x, (list, dict)) and (got := items(x, having)):
            return got
    return []
