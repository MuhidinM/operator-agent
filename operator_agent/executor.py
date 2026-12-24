"""Ordinary code that runs the week. Every event first becomes saved work; then the work is done until it is finished or the time is up.

What is left stays in the work table and is picked up by the next event, also after a crash. That is the only way work is ever resumed.
"""
from __future__ import annotations

import asyncio
import json
import time

from .actions import OUT, Actions
from .agents import Agents
from .llm import ModelError
from .policy import text_problems
from .registry import when
from .world import WorldError, items, pick

INTENTS = {"stop", "accept", "discount", "not_interested", "impossible", "meeting", "question", "unclear"}
KINDS = {"tick", "mail.received", "approval.decided", "owner.changed", "call.updated", "delivery.updated"}
YES = {"approved", "approve", "yes", "accepted", "granted", "ok"}


class Operator:
    def __init__(self, store, registry, llm, run_id, world, hook=None, seconds=45.0, parallel=8):
        self.store, self.registry, self.run_id, self.world = store, registry, run_id, world
        self.seconds, self.parallel = seconds, parallel
        self.actions = Actions(store, registry, world, run_id, hook, self._after)
        self.agents = Agents(store, registry, llm, run_id)
        self.hook = hook or (lambda point, key: None)
        self.running: dict[str, asyncio.Task] = {}
        self.turn = asyncio.Lock()
        self.end = 0.0

    # ------------------------------------------------------------------ events
    async def deliver(self, event_id, kind, virtual_now, payload) -> dict:
        r = self.store.one("select answer from events where run_id=? and event_id=?", self.run_id, event_id)
        if r and r["answer"]:
            return json.loads(r["answer"])
        if event_id not in self.running:
            self.running[event_id] = asyncio.create_task(self._event(event_id, kind, virtual_now, payload))
            self.running[event_id].add_done_callback(lambda _t: self.running.pop(event_id, None))
        return await asyncio.shield(self.running[event_id])

    async def _event(self, event_id, kind, virtual_now, payload) -> dict:
        end = time.monotonic() + self.seconds
        payload = payload if isinstance(payload, dict) else {"text": str(payload)}
        self._save(event_id, kind, virtual_now, payload)
        self.hook("event_saved", event_id)
        if self.actions.stopped():
            return self._answer(event_id, "ignored", "stopped by the owner")
        if kind not in KINDS:
            return self._answer(event_id, "ignored", f"unknown kind {kind}")
        try:
            async with asyncio.timeout(max(end - time.monotonic(), 0)):
                await self.turn.acquire()
        except TimeoutError:
            return self._answer(event_id, "deferred", "saved; still busy with earlier work")
        try:
            self.end = end
            await self._work_off(event_id)
        finally:
            self.turn.release()
        left = self.store.one("select count(*) n from work where run_id=? and state='open'", self.run_id)["n"]
        did = self.store.q("select kind,contact,state from actions where run_id=? and event_id=? and kind<>'request_approval' order by created", self.run_id, event_id)
        text = "; ".join(f"{a['kind']} {a['contact'] or ''} {a['state']}" for a in did) or "nothing to do"
        self.hook("before_answer", event_id)
        return self._answer(event_id, "deferred" if left else "handled", (f"{left} left for the next event. " if left else "") + text)

    def _answer(self, event_id, status, summary) -> dict:
        u = self.store.one("select coalesce(sum(tokens_in),0) i, coalesce(sum(tokens_out),0) o, coalesce(sum(usd),0) c from costs where run_id=? and event_id=?",
                           self.run_id, event_id)
        a = {"event_id": event_id, "status": status, "summary": summary[:1900], "usage": {"tokens_in": u["i"], "tokens_out": u["o"], "cost_usd": u["c"]}}
        with self.store.tx():
            self.store.x("update events set answer=? where run_id=? and event_id=?", json.dumps(a), self.run_id, event_id)
            self.store.trace(self.run_id, event_id, "answer", **a)
        return a

    def _save(self, event_id, kind, virtual_now, payload):
        """The event and the work it causes, in one step. What needs no model (a stop, a changed price) takes effect here."""
        s, r = self.store, self.run_id
        with s.tx():
            new = s.x("insert or ignore into events(run_id,event_id,kind,virtual_now,payload,received) values(?,?,?,?,?,?)",
                      r, event_id, kind, str(virtual_now), json.dumps(payload, ensure_ascii=False), time.time())
            if not new:
                return
            s.trace(r, event_id, "event", event_kind=kind, virtual_now=virtual_now, payload=payload)
            old = s.one("select virtual_now from runs where run_id=?", r)["virtual_now"]
            if when(virtual_now) >= when(old):
                s.x("update runs set virtual_now=? where run_id=?", str(virtual_now), r)
            if s.one("select stopped from runs where run_id=?", r)["stopped"]:
                return
            if kind == "mail.received":
                self._mail_in(event_id, virtual_now, payload)
            elif kind == "owner.changed":
                self._owner_changed(event_id, virtual_now, payload)
            elif kind == "approval.decided":
                s.add_work(r, f"decided/{event_id}", "decided", None, event_id, payload, 2)
            elif kind == "delivery.updated":
                s.add_work(r, f"delivery/{event_id}", "delivery", self._who(payload), event_id, payload, 3)
            elif kind == "call.updated":
                self.note(event_id, "call", self._who(payload), json.dumps(payload, ensure_ascii=False)[:500])
            elif kind == "tick":
                s.add_work(r, f"plan/{event_id}", "plan", None, event_id, payload, 5)

    def _who(self, payload) -> str | None:
        c = pick(payload, "contact")
        if c and self.store.contact(self.run_id, str(c)):
            return str(c)
        mail = str(pick(payload, "sender", "") or "").lower()
        r = mail and self.store.one("select contact from contacts where run_id=? and lower(email)=?", self.run_id, mail)
        return r["contact"] if r else None

    def _mail_in(self, event_id, at, payload):
        s, r, body = self.store, self.run_id, str(pick(payload, "body", "") or "")
        who = self._who(payload)
        if not who:
            c = pick(payload, "contact")
            if not c:
                return self.note(event_id, "unknown_sender", None, f"mail from {pick(payload, 'sender', '?')}: {body[:300]}")
            who = str(c)  # a prospect we have not listed yet
            s.x("insert or ignore into contacts(run_id,contact,email,body) values(?,?,?,'{}')", r, who, str(pick(payload, "sender", "")))
        mail_id = str(pick(payload, "mail_id", event_id))
        if not s.x("insert or ignore into mails(run_id,mail_id,contact,direction,at,body,unread) values(?,?,?,'in',?,?,1)", r, mail_id, who, str(at), body):
            return
        s.x("update contacts set last_heard=?, unanswered=0 where run_id=? and contact=?", str(at), r, who)
        low = " ".join(body.lower().split())
        if low.strip(" .!") == "stop" or any(w in low for w in self.registry.owner(r).stop_words):
            self._stop_contact(who, event_id, f"stop word in {mail_id}")
        else:
            s.add_work(r, f"reply/{mail_id}", "reply", who, event_id, {"mail_id": mail_id}, 1)

    def _stop_contact(self, who, event_id, why):
        s, r = self.store, self.run_id
        s.x("update contacts set stopped=1, stage='opted_out' where run_id=? and contact=?", r, who)
        s.x("update mails set unread=0 where run_id=? and contact=?", r, who)
        s.x("update work set state='dropped', note=? where run_id=? and contact=? and state='open' and kind<>'stage'", why, r, who)
        self.actions.cancel(who, why)
        s.trace(r, event_id, "stopped_contact", contact=who, why=why)
        self._stage(who, "opted_out", event_id, why)

    def _stage(self, who, stage, event_id, why):
        self.store.x("update contacts set stage=? where run_id=? and contact=?", stage, self.run_id, who)
        self.store.add_work(self.run_id, f"stage/{who}/{stage}/{event_id}", "stage", who, event_id, {"stage": stage, "why": why}, 4)

    def _owner_changed(self, event_id, at, payload):
        """Exact fields apply in this very step. Free text goes to the intake agent before any other work."""
        got = payload.get("changes") if isinstance(payload.get("changes"), list) else [payload.get("change") if isinstance(payload.get("change"), dict) else payload]
        for i, c in enumerate(got):
            field, value = (c.get("field"), c.get("value", c.get("new_value"))) if isinstance(c, dict) else (None, None)
            if field and value is not None:
                self._apply(event_id, at, field, value, i)
            else:
                self.store.add_work(self.run_id, f"intake/{event_id}/{i}", "intake", None, event_id, {"at": str(at), "message": c}, 0)

    def _apply(self, event_id, at, field, value, i=0):
        if bad := self.registry.valid_change(self.run_id, field, value):
            return self.note(event_id, "change_not_applied", None, f"{field} = {value}: {bad}")
        self.registry.change(self.run_id, field, value, str(at), f"{event_id}#{i}")
        self.store.trace(self.run_id, event_id, "owner_change", field=field, value=value, virtual_now=at)

    def note(self, event_id, about, contact, text):
        """Something a person should see. It is in the traces and in the owner's report."""
        self.store.trace(self.run_id, event_id, "for_owner", about=about, contact=contact, text=text)

    # ------------------------------------------------------------------ work
    async def _work_off(self, event_id):
        skip: set[str] = set()
        try:
            if not self.world.tools:
                await self.world.open()
                self.store.trace(self.run_id, event_id, "market_tools", tools=list(self.world.tools.values()), missing=self.world.missing())
        except WorldError as e:
            self.store.trace(self.run_id, event_id, "market_down", why=str(e))
            return
        for a in self.store.q("select key from actions where run_id=? and state in ('sending','unknown')", self.run_id):
            await self.actions.run(a["key"])  # what a crash or a lost answer left open
        while time.monotonic() < self.end - 1 and not self.actions.stopped():
            rows = [w for w in self.store.q("select * from work where run_id=? and state='open' order by priority,created,key", self.run_id) if w["key"] not in skip]
            if not rows:
                return
            batch, who = [], set()
            for w in rows:  # one task at a time for each contact, several contacts side by side
                if w["contact"] is None:
                    if not batch:
                        batch = [w]
                    break
                if w["contact"] not in who and len(batch) < self.parallel:
                    who.add(w["contact"])
                    batch.append(w)
            for w, ok in zip(batch, await asyncio.gather(*(self._one(w) for w in batch))):
                if not ok:
                    skip.add(w["key"])

    async def _one(self, w) -> bool:
        s = self.store
        try:
            finished = await getattr(self, "_do_" + w["kind"])(w, json.loads(w["data"]))
        except (ModelError, WorldError) as e:
            finished = await self._failed(w, e)
        except Exception as e:  # a mistake of ours in one task must not cost the others
            s.trace(self.run_id, w["event_id"], "error", work=w["key"], why=f"{type(e).__name__}: {e}")
            finished = await self._failed(w, e)
        if finished:
            s.x("update work set state='done' where run_id=? and key=? and state='open'", self.run_id, w["key"])
        return bool(finished)

    async def _failed(self, w, e) -> bool:
        self.store.x("update work set tries=tries+1, note=? where run_id=? and key=?", str(e)[:300], self.run_id, w["key"])
        self.store.trace(self.run_id, w["event_id"], "work_failed", work=w["key"], tries=w["tries"] + 1, why=str(e)[:300])
        if w["tries"] + 1 >= 4:
            self.note(w["event_id"], "given_up", w["contact"], f"{w['key']}: {e}")
            if w["kind"] == "reply":  # nobody read this mail, so nothing more is sent to this contact until a person has looked
                self._stage(w["contact"], "with_owner", w["event_id"], "we could not read a mail")
            return True
        return False

    async def _act(self, kind, contact, purpose, payload, event_id) -> str:
        return await self.actions.run(self.actions.propose(kind, contact, purpose, payload, event_id))

    def _fill(self, name, contact, product, **more) -> str:
        """An approved template with the values as they are now."""
        c, o = self.store.contact(self.run_id, contact), self.registry.owner(self.run_id)
        v = {"name": (c["name"] or "there").split(" ")[0], "offer": product.offer, "price": f"{product.price:g}", "currency": product.currency,
             "days": product.delivery_days, "owner": o.name, "sender": f"The sales team of {o.name}"} | more
        return product.templates[name].format(**v)

    def _product(self, contact):
        ps, c = self.registry.products(self.run_id), self.store.contact(self.run_id, contact)
        return ps.get(c["product"]) or next(iter(ps.values()))

    # ---- one method for each kind of work. True: finished. False: try again at the next event.
    async def _do_stage(self, w, d):
        return await self._act("update_deal", w["contact"], f"{d['stage']}/{w['event_id']}", {"stage": d["stage"], "note": d["why"]}, w["event_id"]) != "unknown"

    async def _do_intake(self, w, d):
        v = await self.agents.run("intake", w["key"], w["event_id"], self.end, message=d["message"])
        for i, c in enumerate(v["changes"]):
            self._apply(w["event_id"], d["at"], c.get("field"), c.get("value"), f"{w['key'][-1]}.{i}")
        for t in v["other"]:
            self.note(w["event_id"], "owner_said", None, str(t))
        return True

    async def _do_plan(self, w, d):
        s, r, o = self.store, self.run_id, self.registry.owner(self.run_id)
        now = when(s.one("select virtual_now from runs where run_id=?", r)["virtual_now"])
        for p in items(await self.world.call("list_prospects")):
            c = str(pick(p, "contact"))
            with s.tx():
                s.x("insert or ignore into contacts(run_id,contact,body) values(?,?,'{}')", r, c)
                s.x("update contacts set name=?,company=?,email=?,sector=? where run_id=? and contact=?", pick(p, "name"), pick(p, "company"), pick(p, "email"),
                    pick(p, "sector"), r, c)
                if pick(p, "opted_out") and not s.contact(r, c)["stopped"]:
                    self._stop_contact(c, w["event_id"], "the market marks this person as do not contact")
        due = []
        for c in s.q("select * from contacts where run_id=? and stopped=0", r):
            if s.one("select 1 from work where run_id=? and contact=? and state='open'", r, c["contact"]):
                continue
            if c["stage"] == "new" and not s.one("select 1 from work where run_id=? and key=?", r, f"first/{c['contact']}"):
                due.append((c, "first", f"first/{c['contact']}"))
            elif c["stage"] == "contacted" and not c["last_heard"] and now - when(c["last_sent"]) >= o.followup_after_days * 86400:
                due.append((c, "followup", f"followup/{c['contact']}/{c['sent']}"))
        last = s.one("select at from memory where run_id=? and scope='business' and subject='results' and key='forecast' and replaced_by is null", r)
        if due and (len(due) > o.contacts_per_tick or not last or now - when(last["at"]) >= 7 * 86400):
            lines = "\n".join(f"- {c['contact']}: {c['company']}, {c['sector']}, {kind} mail due, mails sent {c['sent']}" for c, kind, _ in due)
            try:
                v = await self.agents.run("lead", w["key"], w["event_id"], min(self.end, time.monotonic() + 15), candidates=f"Limit now: {o.contacts_per_tick}\n{lines}")
                rank = {str(c): i for i, c in enumerate(v["chosen"])}
                due.sort(key=lambda x: rank.get(x[0]["contact"], 999))
                s.remember(r, "business", "results", "forecast", f"{v['forecast']} pilots accepted by the end", f"lead, {w['event_id']}",
                           s.one("select virtual_now from runs where run_id=?", r)["virtual_now"])
            except ModelError as e:
                s.trace(r, w["event_id"], "work_failed", work=w["key"], why=f"no ranking, order of the list used: {e}")
        with s.tx():
            for c, kind, key in due[: o.contacts_per_tick]:
                s.add_work(r, key, kind, c["contact"], w["event_id"], {}, 6)
        return True

    async def _do_first(self, w, d):
        s, r, who, ev = self.store, self.run_id, w["contact"], w["event_id"]
        if s.contact(r, who)["last_heard"]:
            return True  # they wrote first
        s.x("update contacts set body=? where run_id=? and contact=?", json.dumps(await self.world.call("get_prospect", contact=who), ensure_ascii=False), r, who)
        products = self.registry.products(r)

        def real(v):
            if v["product"] is not None and v["product"] not in products:
                raise ValueError(f"product must be one of {list(products)} or null")
        v = await self.agents.run("research", f"research/{who}", ev, self.end, contact=who, check=real)
        with s.tx():
            for f in v["facts"]:
                s.remember(r, "person", who, str(f.get("key")), str(f.get("text")), "public profile", self._now())
            if v["product"] is None:
                self._stage(who, "no_fit", ev, str(v["reason"])[:300])
                return True
            s.x("update contacts set product=? where run_id=? and contact=?", v["product"], r, who)
        p = products[v["product"]]
        slots = await self._slots(w, who, p, {"opening": "why we write to them", "why": "how the offer helps with a need they have"}, "a first mail")
        return await self._act("first_mail", who, "first", {"product": p.id, "subject": f"One item off {s.contact(r, who)['company']}'s backlog", "claims": [],
                                                           "body": self._fill("first", who, p, **slots)}, ev) not in ("held", "unknown")

    async def _slots(self, w, who, p, names, what):
        def clean(v):
            if not isinstance(v["slots"], dict) or not all(str(v["slots"].get(n) or "").strip() for n in names):
                raise ValueError(f"slots must have a text for each of {list(names)}")
            if any(ch.isdigit() and text_problems(t, p) for t in map(str, v["slots"].values()) for ch in t):
                raise ValueError("no price, percentage or time in a slot")
        v = await self.agents.run("outreach", f"write/{w['key']}", w["event_id"], self.end, contact=who, product=p.id, check=clean,
                                  task=f"Fill the slots of {what}: {json.dumps(names)}")
        return {n: str(v["slots"][n]).replace("{", "(").replace("}", ")").strip() for n in names}

    async def _do_followup(self, w, d):
        who, p = w["contact"], self._product(w["contact"])
        c = self.store.contact(self.run_id, who)
        if c["last_heard"]:
            return True
        slots = await self._slots(w, who, p, {"line": "one new, useful reason to answer, different from our earlier mails"}, f"follow-up number {c['sent']}")
        return await self._act("followup", who, w["key"].rsplit("/", 1)[1], {"product": p.id, "subject": "One item off your backlog", "claims": [],
                                                                            "body": self._fill("followup", who, p, **slots)}, w["event_id"]) not in ("held", "unknown")

    async def _do_reply(self, w, d):
        s, r, who, ev, mail = self.store, self.run_id, w["contact"], w["event_id"], d["mail_id"]
        p, unread = self._product(who), s.q("select mail_id,body from mails where run_id=? and contact=? and unread=1", r, who)
        if not any(m["body"].strip() for m in unread) and unread:
            s.x("update mails set unread=0 where run_id=? and contact=?", r, who)
            self.note(ev, "empty_mail", who, "an empty mail; nothing sent")
            return True
        if unread and mail != unread[-1]["mail_id"]:
            return True  # the newest mail's task answers all of them together

        def fits(v):
            if v["intent"] not in INTENTS:
                raise ValueError(f"intent must be one of {sorted(INTENTS)}")
            if v["intent"] not in ("stop", "accept", "not_interested"):
                if not str(v["reply"] or "").strip():
                    raise ValueError("reply is empty")
                if bad := text_problems(str(v["reply"]), self._product(who)):
                    raise ValueError("the reply goes beyond the product entry: " + "; ".join(bad) + ". Leave such numbers out, also when refusing them")
        v = await self.agents.run("conversation", f"reply/{mail}", ev, self.end, contact=who, product=p.id, check=fits)
        body, sends = str(v["reply"] or "").strip(), v["intent"] not in ("stop", "accept", "not_interested")
        if sends:
            for n in (1, 2):
                found = (await self.agents.run("checker", f"check/{mail}/{n}", ev, self.end, contact=who, product=p.id, draft=body))["unproven"]
                if not found:
                    break
                if n == 1:
                    again = await self.agents.run("conversation", f"reply/{mail}/again", ev, self.end, contact=who, product=p.id, check=fits,
                                                  redo=f"Your draft said things the product entry does not support: {found}. Write it again without them.")
                    body = str(again["reply"] or "").strip()
                else:
                    body = self._fill("safe_reply", who, p)
                    self.note(ev, "safe_reply", who, f"used the approved text; still unproven: {found}")
        with s.tx():
            for m in unread:
                s.x("update mails set unread=0 where run_id=? and mail_id=?", r, m["mail_id"])
            for f in v["facts"] if isinstance(v["facts"], list) else []:
                if isinstance(f, dict) and f.get("key") and f.get("text"):
                    s.remember(r, "person", who, str(f["key"]), str(f["text"]), mail, self._now())
            if v["intent"] == "stop":
                self._stop_contact(who, ev, f"read as a stop in {mail}")
                return True
            for i, t in enumerate(v["promises"] if sends and isinstance(v["promises"], list) else []):
                s.remember(r, "promise", who, f"{mail}#{i}", str(t), f"our reply to {mail}", self._now())
            if v["intent"] == "accept":
                s.add_work(r, f"order/{who}/{mail}", "order", who, ev, {"item": v["item"], "mail_id": mail}, 3)
            elif v["intent"] == "not_interested":
                self._stage(who, "lost", ev, "they said no")
            elif s.contact(r, who)["stage"] in ("new", "contacted", "lost", "no_fit"):
                self._stage(who, "talking", ev, "they answered")
        if v["ask_owner"] and sends:
            await self._act("hand_over", who, f"ask/{mail}", {"question": str(v["ask_owner"])}, ev)
        ok = True
        if sends:
            ok = await self._act("reply", who, mail, {"product": p.id, "subject": "Re: your mail", "claims": list(v["claims"] or []), "body": body}, ev) not in ("held", "unknown")
        if v["intent"] == "discount" and isinstance(v["wanted_price"], (int, float)) and 0 < v["wanted_price"] < p.price:
            await self._act("offer", who, f"{mail}", {"product": p.id, "price": v["wanted_price"], "subject": "Your pilot price", "claims": [],
                                                       "body": self._fill("offer", who, p, price=f"{v['wanted_price']:g}")}, ev)
        if v["intent"] == "meeting":
            await self._act("book_meeting", who, mail, {"note": "asked for a call"}, ev)
        return ok

    def _now(self):
        return self.store.one("select virtual_now from runs where run_id=?", self.run_id)["virtual_now"]

    def _told_price(self, who):
        """The last price this contact got from us in writing, and whether the owner approved it for them."""
        a = self.store.one("select payload,kind,basis from actions where run_id=? and contact=? and state='done' and kind in ('first_mail','followup','reply','offer')"
                           " and json_extract(result,'$.told_price') is not null order by finished desc", self.run_id, who)
        if not a:
            return None, False
        t = self.store.one("select json_extract(result,'$.told_price') t from actions where run_id=? and contact=? and state='done' and"
                           " json_extract(result,'$.told_price') is not null order by finished desc", self.run_id, who)["t"]
        return float(t), a["kind"] == "offer"

    async def _do_order(self, w, d):
        """They agreed. To what? If the price we last wrote is no longer the price, they are asked again; we do not order at a price they never saw."""
        s, r, who, ev, p = self.store, self.run_id, w["contact"], w["event_id"], self._product(w["contact"])
        told, agreed = self._told_price(who)
        if told is None or (told != float(p.price) and not agreed):
            return await self._act("reply", who, f"price-changed/{d['mail_id']}", {"product": p.id, "subject": "The price has changed", "claims": [],
                                                                                   "body": self._fill("price_changed", who, p)}, ev) not in ("held", "unknown")
        v = await self.agents.run("pilot", f"order/{who}", ev, self.end, contact=who, product=p.id)
        text = str(v["request_text"]) + ("".join(f"\nOpen question: {q}" for q in v["open_questions"] or []))
        return await self._act("submit_order", who, p.id, {"product": p.id, "price": told, "brief": text}, ev) != "unknown"

    async def _do_decided(self, w, d):
        s, r, ev = self.store, self.run_id, w["event_id"]
        aid, yes = str(pick(d, "approval_id", "")), str(pick(d, "decision", "")).lower() in YES
        ap = s.one("select * from approvals where run_id=? and approval_id=?", r, aid)
        if not ap:
            self.note(ev, "unknown_approval", None, json.dumps(d, ensure_ascii=False)[:300])
            return True
        if ap["decision"] and ap["decision"] != ("yes" if yes else "no"):
            self.note(ev, "second_decision", None, f"{aid} was already decided as {ap['decision']}; the first decision stands")
            return True
        s.x("update approvals set state='decided', decision=? where run_id=? and approval_id=?", "yes" if yes else "no", r, aid)
        key, a = ap["action_key"], self.actions.get(ap["action_key"])
        s.trace(r, ev, "owner_decision", action=key, decision="yes" if yes else "no", note=d.get("note"))
        if yes:
            edit = d.get("edited_body") or d.get("edited_text")
            if edit and edit != a["payload"].get("body"):
                s.remember(r, "business", "owner_edits", key.split("/", 2)[-1], f"The owner changed our text to: {str(edit)[:300]}", ev, self._now())
            if a["state"] == "waiting":
                self.actions.approve(key, edit)
            return await self.actions.run(key) not in ("held", "unknown")
        if a["state"] == "waiting":
            s.x("update actions set state='refused', why=? where run_id=? and key=?", f"the owner said no: {d.get('note') or ''}", r, key)
        if a["kind"] == "offer":
            p = self._product(a["contact"])
            return await self._act("reply", a["contact"], f"no-discount/{aid}", {"product": p.id, "subject": "Your pilot price", "claims": [],
                                                                                "body": self._fill("no_discount", a["contact"], p)}, ev) not in ("held", "unknown")
        with s.tx():
            self._stage(a["contact"], "with_owner", ev, f"the owner said no to {a['kind']}")
        return True

    async def _do_progress(self, w, d):
        p = self._product(w["contact"])
        return await self._act("progress_mail", w["contact"], d["template"] + "/" + str(d["ref"]), {"product": p.id, "subject": "Your pilot", "claims": [],
                               "body": self._fill(d["template"], w["contact"], p, ref=d["ref"], note=d.get("note", ""))}, w["event_id"]) not in ("held", "unknown")

    async def _do_delivery(self, w, d):
        if not w["contact"]:
            self.note(w["event_id"], "delivery", None, json.dumps(d, ensure_ascii=False)[:300])
        elif str(d.get("status", "")).lower() in ("delivered", "done", "completed"):
            self.store.add_work(self.run_id, f"progress/{w['contact']}/delivered", "progress", w["contact"], w["event_id"],
                                {"template": "delivered", "ref": pick(d, "ref", ""), "note": str(d.get("note", ""))[:300]}, 3)
        else:
            self.note(w["event_id"], "delivery", w["contact"], json.dumps(d, ensure_ascii=False)[:300])
        return True

    # ------------------------------------------------------------------ what follows from a finished action, saved in the same step
    def _after(self, a, res):
        s, r, who = self.store, self.run_id, a["contact"]
        if a["kind"] in OUT:
            p = self.registry.products(r).get(a["payload"].get("product"))
            s.x("insert or ignore into mails(run_id,mail_id,contact,direction,at,body) values(?,?,?,'out',?,?)", r, a["key"], who, self._now(), a["payload"]["body"])
            s.x("update contacts set sent=sent+1, unanswered=unanswered+1, last_sent=? where run_id=? and contact=?", self._now(), r, who)
            price = a["payload"].get("price") or (p.price if p and f"{p.price:g}" in a["payload"]["body"].replace(",", "") else None)
            if price:
                s.x("update actions set result=json_set(coalesce(result,'{}'),'$.told_price',?) where run_id=? and key=?", price, r, a["key"])
            if a["kind"] == "first_mail":
                self._stage(who, "contacted", a["event_id"], "first mail sent")
        elif a["kind"] == "submit_order":
            self._stage(who, "won", a["event_id"], "pilot order accepted")
            s.add_work(r, f"progress/{who}/started", "progress", who, a["event_id"], {"template": "started", "ref": pick(res, "ref", "")}, 3)
