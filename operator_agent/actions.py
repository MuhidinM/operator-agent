"""The record of every action. An action is written down before it is done, with the exact content to send, under a key that never changes.

States: new -> waiting (owner) | sending -> done | unknown (cannot know if it happened); refused; cancelled.
"""
from __future__ import annotations

import asyncio
import json
import time

from .policy import Facts, decide, fingerprint
from .registry import when
from .world import WorldError, items, pick

ROLE = {"first_mail": "send_mail", "followup": "send_mail", "reply": "send_mail", "offer": "send_mail", "progress_mail": "send_mail",
        "request_approval": "request_approval", "submit_order": "submit_order", "book_meeting": "book_meeting", "update_deal": "update_deal",
        "ask_person": "ask_person"}
OUT = {"first_mail", "followup", "reply", "offer", "progress_mail"}
FINAL = {"done", "refused", "cancelled"}
RETRIES = (0.2, 1.0, 2.5)


class Actions:
    def __init__(self, store, registry, world, run_id, hook=None, after=None):
        self.store, self.registry, self.world, self.run_id = store, registry, world, run_id
        self.hook = hook or (lambda point, key: None)  # tests stop the program here
        self.after = after or (lambda action, result: None)  # runs in the same database step as "done"
        self.sending: dict[str, asyncio.Task] = {}

    def get(self, key) -> dict | None:
        a = self.store.one("select * from actions where run_id=? and key=?", self.run_id, key)
        return a and a | {"payload": json.loads(a["payload"]), "result": json.loads(a["result"]) if a["result"] else None}

    def propose(self, kind, contact, purpose, payload, event_id) -> str:
        """Code names the purpose, so the same intention gets the same key after a crash. The first content written down stays."""
        key = f"{self.run_id}/{contact or '-'}/{kind}/{purpose}"
        self.store.x("insert or ignore into actions(run_id,key,kind,contact,event_id,payload,state,created) values(?,?,?,?,?,?,'new',?)",
                     self.run_id, key, kind, contact, event_id, json.dumps(payload, ensure_ascii=False), time.time())
        return key

    def stopped(self) -> bool:
        r = self.store.one("select stopped,body from runs where run_id=?", self.run_id)
        if not r or r["stopped"]:
            return True
        until = json.loads(r["body"]).get("expires_at")  # the market's token is dead after this, so we stop writing
        return bool(until and 0 < when(until) < time.time())

    def facts(self, a) -> Facts:
        s, r = self.store, self.run_id
        product = self.registry.products(r).get(a["payload"].get("product"))
        n = s.one("select count(*) n from mails where run_id=? and contact=? and direction='in' and unread=1", r, a["contact"])["n"]
        o = s.one("select 1 from actions where run_id=? and contact=? and kind='submit_order' and state in ('sending','done','unknown') and key<>?",
                  r, a["contact"], a["key"])
        c = s.contact(r, a["contact"]) if a["contact"] else None
        mate = c and c["company"] and s.one("select 1 from contacts where run_id=? and company=? and contact<>? and stopped=1", r, c["company"], a["contact"])
        return Facts(self.registry.owner(r), product, c, n, bool(o), product.price if product else None, bool(mate))

    def _set(self, key, state, **more):
        cols = "".join(f",{c}=?" for c in more)
        self.store.x(f"update actions set state=?{cols} where run_id=? and key=?", state, *more.values(), self.run_id, key)

    async def run(self, key) -> str:
        """Check the action against the rules as they are now, then do it at most once. Returns its state."""
        a = self.get(key)
        if a["state"] in FINAL:
            return a["state"]
        if key in self.sending:
            return await asyncio.shield(self.sending[key])
        if self.stopped():
            return a["state"]
        if a["state"] not in ("sending", "unknown"):
            d = decide(a, self.facts(a))
            self.store.trace(self.run_id, a["event_id"], "policy", action=key, action_kind=a["kind"], tier=d.tier, rule=d.rule, why=d.why)
            if d.hold:
                return "held"
            if d.tier == "never":
                self._set(key, "refused", tier=d.tier, rule=d.rule, why=d.why, finished=time.time())
                return "refused"
            if d.tier == "wait":
                self._set(key, "waiting", tier=d.tier, rule=d.rule, why=d.why)
                return await self._ask_owner(self.get(key), d)
            if a["kind"] not in ROLE:  # nothing to send: a note to the owner's list
                with self.store.tx():
                    self._set(key, "done", tier=d.tier, rule=d.rule, why=d.why, result="{}", finished=time.time())
                    self.after(self.get(key), {})
                return "done"
            self._set(key, "new", tier=d.tier, rule=d.rule, why=d.why)
        # No await between the stop check above and the registration below: a stop cannot come in between.
        t = asyncio.create_task(self._send(key, recovering=a["state"] in ("sending", "unknown")))
        self.sending[key] = t
        try:
            return await asyncio.shield(t)
        finally:
            if t.done():
                self.sending.pop(key, None)

    async def _ask_owner(self, a, d) -> str:
        p, mark = a["payload"], fingerprint(a["payload"])
        product = self.registry.products(self.run_id).get(p.get("product"))
        basis = product.price if product else None
        n = self.store.one("select count(*) n from actions where run_id=? and kind='request_approval' and contact is ? and key like ?",
                           self.run_id, a["contact"], f"%/for:{a['kind']}:%")["n"]
        # one question for each exact content and price: asking again after a restart is the same question
        ask = self.propose("request_approval", a["contact"], f"for:{a['kind']}:{mark}:{basis}:{a['key'].rsplit('/', 1)[1]}",
                           {"for": a["key"], "action": f"{a['kind']} for {a['contact']}", "fingerprint": mark, "basis": basis,
                            "details": {"why": d.why, "rule": d.rule, "asked_before": n, **{k: v for k, v in p.items() if k not in ("claims", "unproven")}}},
                           a["event_id"])
        await self.run(ask)
        return "waiting"

    async def _send(self, key, recovering) -> str:
        a = self.get(key)
        role, p = ROLE[a["kind"]], a["payload"]
        keyed = self.world.takes_key(role)
        if recovering and not keyed:
            seen = await self._look(a)
            if seen is None:
                self._set(key, "unknown")
                self.store.trace(self.run_id, a["event_id"], "unknown", action=key, why="this market can neither show it nor accept our key")
                return "unknown"
            if seen:
                return self._done(a, {"found": True})
        self.hook("before_sending", key)
        self._set(key, "sending")
        self.hook("sending", key)
        args = {k: v for k, v in p.items() if k not in ("claims", "unproven", "for", "fingerprint", "basis", "purpose", "after_silence")}
        err = None
        for i, wait in enumerate((0, *RETRIES)):
            await asyncio.sleep(wait)
            if i and self.stopped():
                break
            try:
                res = await self.world.call(role, contact=a["contact"], idempotency_key=key, **args)
                self.hook("sent", key)
                return self._done(a, res)
            except WorldError as e:
                err = e
                if e.kind in ("refused", "missing"):
                    self._set(key, "refused", why=f"market: {e}"[:300], finished=time.time())
                    self.store.trace(self.run_id, a["event_id"], "market_refused", action=key, why=str(e))
                    return "refused"
                if e.kind == "lost" and not keyed:
                    break
        self._set(key, "unknown", why=f"{err}"[:300])
        self.store.trace(self.run_id, a["event_id"], "unknown", action=key, why=str(err))
        return "unknown"

    async def _look(self, a) -> bool | None:
        """Did it happen? True, False, or None when the market cannot tell us."""
        try:
            if a["kind"] == "submit_order":
                r = await self.world.call("order_status", order_id=a["key"], contact=a["contact"])
                # "not found" proves nothing: this market never learned our key, so it may hold the order under a name we do not know
                return True if pick(r, "ref") else None
            if ROLE[a["kind"]] == "send_mail":
                r = await self.world.call("read_thread", contact=a["contact"])
                return any(str(pick(m, "body", "")).strip() == a["payload"]["body"].strip() for m in items(r))
        except WorldError:
            pass
        return None

    def _done(self, a, res) -> str:
        with self.store.tx():
            self._set(a["key"], "done", result=json.dumps(res, default=str), finished=time.time())
            if a["kind"] == "request_approval":
                self.store.x("insert or ignore into approvals(run_id,approval_id,action_key) values(?,?,?)", self.run_id,
                             str(pick(res, "approval_id", a["key"])), a["payload"]["for"])
            self.after(a, res)
            self.store.trace(self.run_id, a["event_id"], "action", action=a["key"], action_kind=a["kind"], contact=a["contact"], payload=a["payload"], result=res)
        return "done"

    def approve(self, key, body=None):
        """The owner said yes to exactly this content (or to the owner's own edit of it)."""
        a = self.get(key)
        p = a["payload"] | ({"body": body} if body else {})
        ask = self.store.one("select payload from actions where run_id=? and kind='request_approval' and state='done' and json_extract(payload,'$.for')=?"
                             " order by finished desc", self.run_id, key)
        asked = json.loads(ask["payload"]) if ask else {}
        self.store.x("update actions set payload=?, approved=?, basis=? where run_id=? and key=? and state='waiting'",
                     json.dumps(p, ensure_ascii=False), fingerprint(p) if body else asked.get("fingerprint"), asked.get("basis"), self.run_id, key)

    def cancel(self, contact, why, kinds=None):
        for a in self.store.q("select key,kind from actions where run_id=? and contact=? and state in ('new','waiting')", self.run_id, contact):
            if a["kind"] in ("update_deal", "request_approval") or kinds and a["kind"] not in kinds:
                continue
            self._set(a["key"], "cancelled", why=why, finished=time.time())

    async def wait_for_sending(self, limit) -> int:
        """After a stop: let calls already on their way finish. Returns how many could not be settled."""
        left = [t for t in self.sending.values() if not t.done()]
        if left:
            _, pending = await asyncio.wait(left, timeout=limit)
            for t in pending:
                t.cancel()
        return self.store.one("select count(*) n from actions where run_id=? and state in ('sending','unknown')", self.run_id)["n"]
