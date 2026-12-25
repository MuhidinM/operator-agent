"""The record of every action. An action is written down before it is done, with the exact content to send, under a key that never changes.

States: new, waiting (for the owner), sending, unknown (it may have happened), and the final ones: done, refused, cancelled,
unsettled (it may have happened, the market cannot tell us, and we will not try again).
`run` also answers "held": nothing was done, try again at a later event.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import time

from .policy import Facts, amounts, decide, fingerprint
from .registry import when
from .world import WorldError, items, pick

ROLE = {"first_mail": "send_mail", "followup": "send_mail", "reply": "send_mail", "offer": "send_mail", "progress_mail": "send_mail",
        "request_approval": "request_approval", "submit_order": "submit_order", "book_meeting": "book_meeting", "update_deal": "update_deal",
        "ask_person": "ask_person", "record_stop": "record_stop", "record_inbound": "record_inbound", "tell_owner": "tell_owner",
        "owner_policy": "owner_policy", "post": "post"}
OUT = {"first_mail", "followup", "reply", "offer", "progress_mail"}
FINAL = {"done", "refused", "cancelled", "unsettled"}
OPEN = {"held", "unknown"}  # answers of run() after which the work stays open
OURS = {"booked", "start_says", "claims", "unproven", "for", "fingerprint", "basis", "client_mail", "asked_at"}  # kept in the record, not sent to the market
RETRIES = (0.2, 1.0, 2.5)
CALL_S = 8.0  # the longest one market call may take
SLOW = {"ask_person": 55.0}  # people take longer than programs: about 20 s in practice run 2
GIVE_UP = 6  # events after which an action the market keeps refusing to settle goes to the owner


class Actions:
    def __init__(self, store, registry, world, run_id, hook=None, after=None, note=None):
        self.store, self.registry, self.world, self.run_id = store, registry, world, run_id
        self.hook = hook or (lambda point, key: None)  # tests stop the program here
        self.after = after or (lambda action, result: None)  # runs in the same database step as "done"
        self.note = note or (lambda event_id, about, contact, text: None)
        self.sending: dict[str, asyncio.Task] = {}
        self.end = float("inf")  # no market call may run past this moment
        world.may_write = lambda: not self.stopped()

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

    def role(self, a) -> str:
        """Which tool does this. A pilot goes where its product entry says; a market without that tool gets it through its delivery desk."""
        if a["kind"] == "submit_order":
            p = self.registry.products(self.run_id).get(a["payload"].get("product"))
            wanted = p.delivery.get("role") if p else None
            return wanted if wanted and self.world.tool(wanted) else "submit_order"
        if a["kind"] == "offer" and self.world.tool("send_offer"):
            return "send_offer"
        return ROLE.get(a["kind"], "")

    def facts(self, a) -> Facts:
        s, r = self.store, self.run_id
        c = s.contact(r, a["contact"]) if a["contact"] else None
        product = self.registry.product_for(r, c, a["payload"].get("product"))
        n = s.one("select count(*) n from mails where run_id=? and contact=? and direction='in' and unread=1", r, a["contact"])["n"]
        o = s.one("select 1 from actions a join contacts c on c.run_id=a.run_id and c.contact=a.contact where a.run_id=? and (a.contact=? or c.lead=?)"
                  " and a.kind='submit_order' and a.state in ('sending','done','unknown','unsettled') and a.key<>?", r, a["contact"], c and c["lead"], a["key"])
        mate = c and c["company"] and s.one("select 1 from contacts where run_id=? and company=? and contact<>? and stopped=1", r, c["company"], a["contact"])
        return Facts(self.registry.owner(r), product, c, n, bool(o), product.price if product else None, bool(mate))

    def _set(self, key, state, **more):
        cols = "".join(f",{c}=?" for c in more)
        self.store.x(f"update actions set state=?{cols} where run_id=? and key=?", state, *more.values(), self.run_id, key)

    def _close(self, a, state, why, tell=True) -> str:
        with self.store.tx():
            self._set(a["key"], state, why=why[:300], finished=time.time())
            self.store.trace(self.run_id, a["event_id"], "closed", action=a["key"], state=state, why=why[:300])
            if tell:
                self.note(a["event_id"], state, a["contact"], f"{a['kind']}: {why}"[:400])
        return state

    async def run(self, key, end=None) -> str:
        """Check the action against the rules as they are now, then do it at most once."""
        a = self.get(key)
        if key in self.sending:
            return await self._wait(a, self.sending[key], end)
        if a["state"] in FINAL:
            return a["state"]
        if self.stopped():
            return "held"
        maybe = a["state"] in ("sending", "unknown")  # an earlier try may have reached the market
        d = decide(a, self.facts(a))
        self.store.trace(self.run_id, a["event_id"], "policy", action=key, action_kind=a["kind"], tier=d.tier, rule=d.rule, why=d.why, recovering=maybe)
        if d.hold:
            return "held"
        if d.tier in ("never", "wait") and maybe:  # it must not be sent now; all we may do is find out whether it was
            return await self._settle(a, f"not sent again: {d.why}")
        if d.tier == "never":
            self._set(key, "refused", tier=d.tier, rule=d.rule, why=d.why)
            return self._close(a, "refused", f"{d.rule}: {d.why}", tell=d.rule not in ("R1", "R2", "S1", "S2"))
        if d.tier == "wait":
            self._set(key, "waiting", tier=d.tier, rule=d.rule, why=d.why)
            return await self._ask_owner(self.get(key), d, end)
        self._set(key, a["state"], tier=d.tier, rule=d.rule, why=d.why)
        if a["kind"] not in ROLE:  # nothing to send: a note on the owner's list
            return self._done(a, {})
        # No await since the checks above, so neither a stop nor a new mail can have come in between.
        t = asyncio.create_task(self._ask_in_line(key, maybe) if self._slow(a) else self._send(key, maybe, min(end or self.end, self.end)))
        self.sending[key] = t
        t.add_done_callback(lambda _t: (self.sending.pop(key, None), _t.cancelled() or _t.exception()))
        return await self._wait(a, t, end)

    def _slow(self, a) -> bool:
        return a["kind"] == "ask_person" and getattr(self.world, "on", False)

    async def _wait(self, a, task, end) -> str:
        """A person may answer after this event is over. The question goes on without us, and the answer is kept: "held" for now."""
        if self._slow(a):
            done, _ = await asyncio.wait({task}, timeout=max(min(end or self.end, self.end) - time.monotonic(), 0.05))
            return task.result() if done and not task.cancelled() else "held"
        return await asyncio.shield(task)

    async def _ask_in_line(self, key, maybe) -> str:
        try:
            async with self.world.turn(3 if "/need/more-" in key else 2 if "/ask_person/need/" in key else 0):
                return await self._send(key, maybe, time.monotonic() + SLOW["ask_person"] + 1)
        except asyncio.CancelledError:
            pass
        finally:
            if self.stopped() and self.get(key)["state"] not in FINAL:  # a question changes nothing in the market, so a stop leaves nothing open
                self._set(key, "cancelled", why="stopped by the owner", finished=time.time())
        return self.get(key)["state"]

    async def _ask_owner(self, a, d, end) -> str:
        """One question for each exact content and price. "held" as long as the question has not reached the owner."""
        p, mark = a["payload"], fingerprint(a["payload"])
        basis = self.facts(a).current_price
        details = {"why": d.why, "rule": d.rule} | {k: v for k, v in p.items() if k not in ("claims", "unproven")}
        ask = self.propose("request_approval", a["contact"], f"for:{a['kind']}:{mark}:{basis}:{a['key'].rsplit('/', 1)[1]}",
                           {"for": a["key"], "action": f"{a['kind']} for {a['contact']}", "fingerprint": mark, "basis": basis, "details": details}, a["event_id"])
        state = await self.run(ask, end)
        q = self.get(ask)
        if state == "refused" and q["tries"] < GIVE_UP:
            self._set(ask, "new", tries=q["tries"] + 1)
            return "held"
        return "waiting" if state in ("done", "refused") else "held"

    async def _send(self, key, maybe, end) -> str:
        a = self.get(key)
        role = self.role(a)
        keyed = self.world.takes_key(role)
        if maybe and a["tries"] >= GIVE_UP:
            return await self._settle(a, "tried at several events, no clear answer")
        if maybe and not keyed:
            if a["kind"] == "update_deal":  # setting the same stage twice does no harm, setting an old one does
                c = self.store.contact(self.run_id, a["contact"])
                if c["stage"] != a["payload"]["stage"]:
                    return self._close(a, "cancelled", "a newer stage replaced it", tell=False)
            elif a["kind"] not in ("request_approval", "ask_person"):  # a second question does no harm either; a second mail or order does
                seen = await self._look(a, end)
                if seen:
                    return self._done(a, {"found": True})
                if seen is None:
                    return self._close(a, "unsettled", "the answer was lost and this market can neither show it nor take our key; not tried again")
        c = self.store.contact(self.run_id, a["contact"]) if a["contact"] else None
        ok = self.store.one("select approval_id from approvals where run_id=? and action_key=? and decision='yes' order by rowid desc", self.run_id, key)
        args = {k: v for k, v in a["payload"].items() if k not in OURS} | {"refs": a["payload"].get("claims"), "approval_id": ok and ok["approval_id"]} | {"contact": a["contact"], "email": c["email"] if c else None}
        try:
            for wait in (0, *RETRIES):
                await asyncio.sleep(wait)
                if end - time.monotonic() < 1.0:  # no time left to wait for the line
                    break
                try:
                    async with contextlib.nullcontext() if a["kind"] == "ask_person" else self.world._quiet():
                        left = end - time.monotonic()
                        if left < 1.0 or self.stopped() or not self._still_ok(key, maybe):
                            break
                        self.hook("before_sending", key)
                        self._set(key, "sending")
                        self.hook("sending", key)
                        res = await self.world.call(role, seconds=min(SLOW.get(a["kind"], CALL_S), left), idempotency_key=key, **args)
                    self.hook("sent", key)
                    return self._done(a, res)
                except WorldError as e:
                    if e.kind == "lost" and a["kind"] == "ask_person":  # a person is not asked the same thing again and again
                        return self._close(a, "unsettled", "no answer in time", tell=False)
                    if e.kind == "lost":
                        maybe = True
                        self._set(key, "unknown", why=str(e)[:300])
                        if not keyed:
                            break
                    elif e.kind in ("refused", "missing"):
                        if maybe:  # an earlier try may have worked and this may be "already done"
                            return await self._settle(self.get(key), f"market said after a lost answer: {e}")
                        return self._close(a, "refused", f"market: {e}")
                    else:  # down, temporary, gap, stopped: this try did not reach the tool
                        self._set(key, "unknown" if maybe else a["state"] if a["state"] == "waiting" else "new", why=str(e)[:300])
                        if e.kind == "gap":
                            self.note(a["event_id"], "gap:" + role, a["contact"], str(e))
                        if e.kind in ("gap", "stopped"):
                            break
        except asyncio.CancelledError:
            if self.get(key)["state"] == "sending":
                self._set(key, "unknown")
            if self.stopped():  # the owner's stop ended a call that hung; the event must still get its answer
                return "unknown"
            raise
        if (state := self.get(key)["state"]) in FINAL:
            return state
        self._set(key, "unknown" if maybe else "waiting" if a["approved"] else "new", tries=a["tries"] + 1)
        if a["tries"] + 1 == GIVE_UP and not maybe:
            self.note(a["event_id"], "market_down", a["contact"], f"{a['kind']} could not be sent for {GIVE_UP} events; still trying")
        return "unknown" if maybe else "held"

    def give_up(self, key, why):
        self._close(self.get(key), "unsettled", why)

    def _still_ok(self, key, maybe) -> bool:
        """The rules once more before each try: a stop or a new price may have come in during the wait."""
        a = self.get(key)
        if a["state"] in FINAL:  # cancelled while it waited in line
            return False
        d = decide(a, self.facts(a))
        return d.tier in ("act", "tell") and not d.hold

    async def _look(self, a, end) -> bool | None:
        """Did it happen? True, False, or None when the market cannot tell us."""
        try:
            left = min(CALL_S, end - time.monotonic())
            if a["kind"] == "submit_order":
                r = await self.world.call("order_status", seconds=left, order_id=a["key"], contact=a["contact"])
                return True if pick(r, "ref") else None  # "not found" proves nothing: the market may hold it under a name we never learned
            if ROLE[a["kind"]] == "send_mail" and not self.world.takes_key(self.role(a)):
                r = await self.world.call("read_thread", seconds=left, contact=a["contact"])
                return any(str(pick(m, "body", "")).strip() == a["payload"]["body"].strip() for m in items(r))
        except WorldError:
            pass
        return None

    async def _settle(self, a, why) -> str:
        """Find out, never send."""
        if await self._look(a, min(self.end, time.monotonic() + CALL_S)):
            return self._done(a, {"found": True})
        return self._close(a, "unsettled", why)

    def _done(self, a, res) -> str:
        with self.store.tx():
            self._set(a["key"], "done", result=json.dumps(res, default=str), finished=time.time())
            if a["kind"] == "request_approval":
                p, aid = a["payload"], pick(res, "approval_id")
                if aid is None:
                    self.note(a["event_id"], "no_approval_id", a["contact"], f"the market gave no id for the question about {p['for']}")
                self.store.x("insert or ignore into approvals(run_id,approval_id,action_key,fingerprint,basis) values(?,?,?,?,?)", self.run_id,
                             str(aid if aid is not None else a["key"]), p["for"], p["fingerprint"], p["basis"])
            self.after(a, res)
            self.store.trace(self.run_id, a["event_id"], "action", action=a["key"], action_kind=a["kind"], contact=a["contact"], payload=a["payload"], result=res)
        return "done"

    def approve(self, approval, body=None):
        """The owner said yes to exactly what this question showed, or to their own edit of the text."""
        a = self.get(approval["action_key"])
        p, mark, basis = a["payload"], approval["fingerprint"], approval["basis"]
        if body:
            p = p | {"body": body}
            new = amounts(body) - {float(basis or 0)}
            if a["kind"] == "offer" and len(new) == 1:
                p["price"] = new.pop()  # the owner wrote another price: that is the offer now
            mark = fingerprint(p)
        self.store.x("update actions set payload=?, approved=?, basis=? where run_id=? and key=? and state='waiting'",
                     json.dumps(p, ensure_ascii=False), mark, basis, self.run_id, a["key"])

    def cancel(self, contact, why, kinds=None, but=None):
        """Only what has certainly not been sent. What may have been sent is settled by run()."""
        for a in self.store.q("select key,kind from actions where run_id=? and contact=? and state in ('new','waiting')", self.run_id, contact):
            if a["kind"] in ("update_deal", "hand_over", "record_stop") or kinds and a["kind"] not in kinds or a["key"] in self.sending and a["kind"] != "ask_person" or a["key"] == but:
                continue
            self._set(a["key"], "cancelled", why=why, finished=time.time())

    async def wait_for_sending(self, limit) -> int:
        """After a stop: let calls already on their way finish. Returns how many may or may not have happened."""
        for k, t in self.sending.items():
            if "/ask_person/" in k:
                t.cancel()
        left = [t for t in self.sending.values() if not t.done()]
        if left:
            _, pending = await asyncio.wait(left, timeout=limit)
            for t in pending:
                t.cancel()
            if pending:
                await asyncio.wait(pending, timeout=1)
        return self.store.one("select count(*) n from actions where run_id=? and state in ('sending','unknown')", self.run_id)["n"]
