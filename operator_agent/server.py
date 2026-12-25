"""The five tools Sim Hours calls (operator contract v1). Used by the HTTPS way in, the relay and our own market alike."""
from __future__ import annotations

import json
import time

from .executor import Operator
from .desk import Desk

VERSION = "0.1.0"


class Front:
    def __init__(self, store, registry, llm, world_transport=None, hook=None, seconds=45.0):
        self.store, self.registry, self.llm = store, registry, llm
        self.transport, self.hook, self.seconds = world_transport, hook, seconds
        self.operators: dict[str, Operator] = {}

    async def call(self, tool, args, seconds=None) -> dict:
        """seconds: how long an event may take when less than usual is left of its time."""
        h = {"describe": self.describe, "start_session": self.start_session, "deliver": self.deliver, "status": self.status, "stop": self.stop}.get(tool)
        if not h:
            raise ValueError(f"unknown tool {tool}")
        return await (h(args or {}, seconds) if tool == "deliver" else h(args or {}))

    def current(self) -> str | None:
        r = self.store.one("select run_id from runs order by created desc limit 1")
        return r["run_id"] if r else None

    def operator(self, run_id) -> Operator:
        """Built from the database, so it is the same after a restart."""
        if run_id not in self.operators:
            w = json.loads(self.store.one("select world from secrets where run_id=?", run_id)["world"])

            def log(**k):
                self.store.trace(run_id, None, "market_call", **self.store.without_forgotten(run_id, k))
            self.operators[run_id] = Operator(self.store, self.registry, self.llm, run_id, Desk(w.get("mcp_url") or "", w.get("operator_token") or "", self.transport, on_call=log),
                                              self.hook, self.seconds)
        return self.operators[run_id]

    async def describe(self, _):
        return {"contract": "operator", "contract_version": "1", "name": "operator-agent", "version": VERSION, "models": self.llm.models,
                "products": list(self.registry._products), "capabilities": list(self.registry.agents)}

    async def start_session(self, a):
        rid = str(a["run_id"])
        old = self.store.one("select answer from runs where run_id=?", rid)
        if old:
            return json.loads(old["answer"])
        w = a.get("world") or {}
        lacks = [n for n, k in (("address", "mcp_url"), ("key", "operator_token")) if not w.get(k)]
        answer = {"accepted": not lacks, "message": f"no market {' or '.join(lacks)} given" if lacks else "ready"}
        body = {k: v for k, v in a.items() if k != "world"} | {"expires_at": w.get("expires_at")}  # the token stays out of everything that is exported
        with self.store.tx():
            self.store.x("insert into runs(run_id,body,answer,virtual_now,created) values(?,?,?,?,?)", rid, json.dumps(body, ensure_ascii=False), json.dumps(answer),
                         str(a.get("virtual_now")), time.time())
            given, notes = self.registry.from_session(a.get("products"))
            if given:
                self.store.x("update runs set products=? where run_id=?", json.dumps([p.model_dump() for p in given]), rid)
            for n in notes:
                self.store.trace(rid, None, "for_owner", about="products", contact=None, text=n)
            self.store.x("insert or replace into secrets(run_id,world) values(?,?)", rid, json.dumps(w))
            self.store.trace(rid, None, "session", **body)
        return answer

    async def deliver(self, a, seconds=None):
        rid = self.current()
        if not rid:
            return {"event_id": a.get("event_id"), "status": "ignored", "summary": "no open session"}
        return await self.operator(rid).deliver(str(a["event_id"]), str(a["kind"]), a.get("virtual_now") or self.store.one("select virtual_now from runs where run_id=?", rid)["virtual_now"], a.get("payload") or {}, seconds)

    async def status(self, _):
        rid = self.current()
        if not rid:
            return {"state": "idle", "in_flight": []}
        if self.store.one("select stopped from runs where run_id=?", rid)["stopped"]:
            return {"state": "stopped", "in_flight": []}
        busy = [r["event_id"] for r in self.store.q("select event_id from events where run_id=? and answer is null", rid)]
        n = self.store.one("select coalesce(max(id),0) n from memory where run_id=?", rid)["n"]
        return {"state": "working" if busy else "idle", "in_flight": busy, "memory_version": str(n)}

    async def stop(self, a):
        rid, sid = self.current(), str(a["stop_id"])
        if not rid:
            return {"stopped": True, "open_actions": 0}
        old = json.loads(self.store.one("select stop_answers s from runs where run_id=?", rid)["s"])
        if sid in old:
            return old[sid]
        self.store.x("update runs set stopped=1 where run_id=?", rid)  # from this line on nothing new is sent
        for t in self.operator(rid).team_asks.values():
            t.cancel()
        left = await self.operator(rid).actions.wait_for_sending(10)
        old[sid] = {"stopped": True, "open_actions": left}
        with self.store.tx():
            self.store.x("update runs set stop_answers=? where run_id=?", json.dumps(old), rid)
            self.store.trace(rid, None, "stop", stop_id=sid, reason=a.get("reason"), open_actions=left)
        return old[sid]
