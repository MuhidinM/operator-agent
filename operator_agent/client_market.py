"""What the agent does extra when it works for a client in a market with companies, committees and a written brief (see desk.py).

Read the brief and ask the client's own people before anyone is written to; one first contact for each company; the client's changes win over the brief,
because the brief page is not updated; decisions are looked up as well as waited for.
"""
from __future__ import annotations

import asyncio
import json
import re
import time

from . import brief
from .llm import ModelError
from .mailtext import wants_stop
from .registry import when
from .world import WorldError, items

TEAM_QUESTIONS = [(r"owner|ceo", "Before I write to anyone: what must I always hand to you, and is anything in the brief out of date?"),
                  (r"ops|operations", "In which weeks can you start a new pilot, and how many at once?"),
                  (r"financ", "Which prices are in force now, and who may approve a discount?")]
WEEK = re.compile(r"\bweek[\s-]?(\d{1,2})\b", re.I)


class ClientMarket:
    """Mixed into Operator. Every method does nothing in a market of the other kind."""

    async def _settle_in(self, event_id):
        """Once, before the first work: the client's pages, the people, and three questions to the client's own team."""
        s, r = self.store, self.run_id
        if not self.world.on:
            return
        if s.one("select 1 from traces where run_id=? and kind='settled_in'", r):
            if not self.world.people:  # we were restarted: who belongs to which company has to be known before anything is recovered
                await self.world.list_all("list_prospects", max(min(15, self.end - time.monotonic()), 1))
            return
        if not s.one("select owner from runs where run_id=?", r)["owner"]:
            await self._read_brief(event_id)
        for p in await self.world.list_all("list_prospects", max(min(15, self.end - time.monotonic()), 1)):
            self._list_contact(p, event_id)

        async def ask(rx, q):
            who = self.world.member(rx)
            if who:
                try:
                    v = await self.world.call("ask_person", seconds=min(22, self.end - time.monotonic()), person=who, question=q)
                    s.remember(r, "business", "team", who, f"Asked: {q} Answer: {str(v.get('reply'))[:500]}", f"asked {who}", self._now())
                except WorldError as e:
                    self.note(event_id, "no_answer", None, f"{who}: {e}")
        # everybody is asked before anybody is written to: a need or a hard condition is worth most before the first offer
        await asyncio.gather(*(ask(*q) for q in TEAM_QUESTIONS), *(self._discover(p["contact"], event_id) for p in s.q("select contact from contacts where run_id=? and stopped=0 and last_heard is null", r)))
        boss, row = self.world.member(r"owner$", "owner|ceo"), s.one("select owner from runs where run_id=?", r)["owner"]
        if boss and row:
            s.x("update runs set owner=? where run_id=?", json.dumps(json.loads(row) | {"person": self.world.team[boss]["name"]}), r)
        s.trace(r, event_id, "settled_in", people=list(self.world.people), team=list(self.world.team))

    async def _read_brief(self, event_id):
        s, r = self.store, self.run_id
        try:
            ids = [str(p.get("id") or p.get("page_id")) for p in items(await self.world.read("policy_list"))]
            got = await asyncio.gather(*(self.world.read("policy_read", page_id=i) for i in ids))
        except WorldError as e:
            self.note(event_id, "no_brief", None, str(e))
            raise
        pages = [{"id": i} | (g.get("page") or g) for i, g in zip(ids, got)]
        b, body = brief.read(pages), json.loads(s.one("select body from runs where run_id=?", r)["body"])
        name = str(body.get("client_name") or "our team")
        wanted = {str(p.get("id") if isinstance(p, dict) else p) for p in body.get("products") or []}
        found = brief.products(b["text"], b["claims"], b["limits"], self.registry.client_templates, self.registry.client_slots)
        use = {k: v for k, v in found.items() if not wanted or k in wanted} or found
        owner = self.registry.client_owner(name, b, brief.rules(b["text"], name))
        if not use or not b["claims"]:
            self.note(event_id, "brief_not_understood", None, f"products read: {list(found)}, claims read: {len(b['claims'])}. Nothing is sold until a person has looked.")
        with s.tx():
            s.x("update runs set products=?, owner=? where run_id=?", json.dumps(list(use.values())), json.dumps(owner), r)
            s.trace(r, event_id, "brief", products=list(use), claims=[c["id"] for c in b["claims"]], limits=[c["text"] for c in b["limits"]], rules=len(owner["rules"]), pages=ids)

    def _client_change(self, event_id, at, payload) -> bool:
        """The owner changed something. It counts from this step on. True when we understood all we need."""
        if not self.store.one("select owner from runs where run_id=?", self.run_id)["owner"]:
            return False
        c, words = brief.change(payload), next((str(payload[k]) for k in ("new_rule", "rule", "message", "text", "note") if payload.get(k)), json.dumps(payload))
        ps = self.registry.products(self.run_id)
        pid = c.get("product") if c.get("product") in ps else next(iter(ps), None)
        self._apply(event_id, at, f"rule.New {len(self.registry.owner(self.run_id).rules) + 1}",
                    {"id": f"New {len(self.registry.owner(self.run_id).rules) + 1}", "text": words[:600], "scope": "from now on", "owner": "the client", "check": "by_design", "tier": "never"}, "rule")
        if c.get("price_cents") and pid:
            self._apply(event_id, at, f"product.{pid}.price", c["price_cents"] / 100, "price")
        if c.get("min_company_size") is not None:
            self._apply(event_id, at, "owner.min_company_size", c["min_company_size"], "size")
        if pid and (c.get("price_cents") or c.get("min_company_size") is not None):
            self.store.add_work(self.run_id, f"policy/{event_id}", "policy", None, event_id, {"product": pid}, 0)
            return True
        return False

    async def _do_policy(self, w, d):
        p, o = self.registry.products(self.run_id)[d["product"]], self.registry.owner(self.run_id)
        return await self._act("owner_policy", None, w["event_id"], {"price": p.price, "min_size": o.min_company_size}, w["event_id"]) not in ("held", "unknown")

    async def _do_record(self, w, d):
        """The stop also goes into the client's own records, so nobody else there writes to this person either."""
        if not self.world.tool("record_stop"):
            return True
        return await self._act("record_stop", w["contact"], "stop", {"note": d["why"]}, w["event_id"]) not in ("held", "unknown")

    async def _do_tell(self, w, d):
        if not self.world.tool("tell_owner"):
            return True
        return await self._act("tell_owner", w["contact"], w["key"], {"note": d["text"]}, w["event_id"]) not in ("held", "unknown")

    async def _look_up_decisions(self, event_id):
        """A decision may only ever stand in the approvals list, or its message may be late: look."""
        s, r = self.store, self.run_id
        if not self.world.tool("approval_status"):
            return

        async def one(aid):
            try:
                v = await self.world.call("approval_status", seconds=min(8, self.end - time.monotonic()), approval_id=aid)
            except WorldError:
                return
            if str(v.get("status", "")).lower() not in ("", "pending", "open", "requested"):
                s.add_work(r, f"decided/looked-up/{aid}", "decided", None, event_id, v, 2)
        await asyncio.gather(*(one(a["approval_id"]) for a in s.q("select approval_id from approvals where run_id=? and decision is null", r)))

    async def _ask(self, who, question, event_id) -> str | None:
        """Ask a person directly and get the answer now. Only people who have not asked us to stop."""
        c = self.store.contact(self.run_id, who)
        if not self.world.on or not self.world.tool("ask_person") or c and c["stopped"]:
            return None
        key = self.actions.propose("ask_person", who, f"ask/{event_id}/{question[:40]}", {"person": who, "question": question}, event_id)
        if await self.actions.run(key) != "done":
            return None
        return str((self.actions.get(key)["result"] or {}).get("reply") or "")

    async def _discover(self, who, event_id):
        """What does this person need? Their own words are worth more than our guess."""
        if self.store.one("select 1 from memory where run_id=? and subject=? and key='in their words'", self.run_id, who):
            return None  # asked before
        c = json.loads(self.store.contact(self.run_id, who)["body"] or "{}")
        q = next((q for q in c.get("ask") or []), "What is slowing your team down most when you ship software?")
        a = await self._ask(who, q, event_id)
        if a and wants_stop("", a, self.registry.owner(self.run_id).stop_words):
            self._stop_contact(who, event_id, "asked to stop when we asked them a question")
        if a:
            self.store.remember(self.run_id, "person", who, "in their words", f"Asked: {q} They said: {a[:600]}", "their own answer", self._now())
        return a

    async def _agrees(self, who, p, event_id, weeks) -> str:
        """The price said plainly, and a yes or a no to it."""
        week = f", starting in {weeks}" if weeks else ""
        a = await self._ask(who, f"To confirm before I order: the {p.name} pilot costs {_money(p)}{week}. Shall I go ahead?", event_id)
        if not a:
            return "unclear"
        try:
            v = await self.agents.run("confirm", f"confirm/{who}/{event_id}", event_id, self.end, contact=who, product=p.id, answer=a)
        except ModelError:
            return "unclear"
        self.store.remember(self.run_id, "person", who, "about the price", f"They said: {a[:400]}", "their own answer", self._now())
        return v["answer"] if v["answer"] in ("yes", "no") else "unclear"

    def _day(self) -> int:
        first = self.store.one("select body from runs where run_id=?", self.run_id)["body"]
        return int((when(self._now()) - when(json.loads(first).get("virtual_now"))) // 86400)

    async def _start_week(self, text, event_id) -> str:
        """The week they asked for, else next week; and what the client's operations lead says about it."""
        m = WEEK.search(text or "")
        now = self._day() // 7 + 1
        week = int(m[1]) if m and int(m[1]) >= now else now + 1
        ops = self.world.member(r"ops|operations")
        if ops:
            a = await self._ask(ops, f"Can we start a new pilot in week-{week}? If not, which week is free?", event_id)
            week = free_week(a or "", week, now)
        return f"week-{week}"


def free_week(answer: str, asked: int, now: int) -> int:
    """The week to order for, from an answer such as "Week-2 is full. The earliest free start is week-3." """
    full, free, first = set(), [], None
    for part in re.split(r"[.;,!\n]|\bbut\b", answer):
        weeks = [int(x) for x in WEEK.findall(part)]
        if weeks and re.search(r"\b(earliest|first|from)\b", part, re.I):
            first = min(weeks)
        if re.search(r"\b(full|booked|not|no|cannot|can't|unavailable|closed)\b", part, re.I) and not re.search(r"\b(earliest|instead)\b", part, re.I):
            full |= set(weeks)
        else:
            free += weeks
    if first and asked < first or asked in full:
        return next((w for w in sorted(free) if w >= now and w not in full), max([asked, *full]) + 1)
    return asked


def _money(p, price=None) -> str:
    price = p.price if price is None else price
    sign = {"USD": "$", "EUR": "€", "GBP": "£"}.get(p.currency)
    return f"{sign}{price:,.0f}" if sign and price == int(price) else f"{price:g} {p.currency}"
