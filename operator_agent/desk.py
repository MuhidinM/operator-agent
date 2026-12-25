"""Markets where a prospect is a company with several people, reached over channels, with a CRM that enforces its own rules (Sim Hours' Market Week).

The rest of the agent works with people. This file turns one of our requests ("write to Owen", "book a call", "order the pilot") into the calls this kind of
market needs, and its answers back into ours. It decides nothing: whether something may be done was settled in policy.py before we get here.
Every write carries a key made from our own action key, so a repeat after a crash or an outage gets the first answer back.
"""
from __future__ import annotations

import asyncio
import contextlib
import heapq
import itertools
import re

import httpx

from .world import CONNECT_S, World, WorldError, items, pick

NEEDED = {"crm_list_leads", "crm_upsert_lead", "world_channel_send"}
STAGE = {"new": "new", "contacted": "contacted", "talking": "qualified", "meeting": "call_booked", "quoted": "proposal_sent", "won": "pilot_ordered",
         "lost": "declined", "no_fit": "declined", "opted_out": "opted_out", "with_owner": "handed_to_owner"}
OPENS = {"call_booked", "proposal_sent", "pilot_ordered"}  # the CRM wants "contacted" or "qualified" before these
BUYS = [r"\bcto\b|chief tech", r"founder|\bceo\b|owner", r"vp.*eng|head of eng|director.*eng", r"\bvp\b|head of|director", r"manager|lead", r"engineer|develop"]
NOT_FIRST = r"contractor|procurement|security|legal|external"


def slot_day(slot) -> tuple:
    n = [int(x) for x in re.findall(r"\d+", str(slot))]
    return tuple(n) or (10 ** 6,)


class Desk(World):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.http.timeout = httpx.Timeout(60, connect=CONNECT_S)  # a simulated person may take 20 s to answer; each call below has its own shorter limit
        # Sim Hours works through the calls of a run one after another. While a person thinks (about 20 s, practice run 2), everything else waits there,
        # so we do the waiting here: one question at a time, the urgent one first, and none while other calls want to go out.
        self.asking, self.others, self.working, self.until = False, 0, False, 0.0
        self.line, self.hold, self._n = [], [], itertools.count()
        self.people: dict[str, dict] = {}
        self.team: dict[str, dict] = {}
        self.channel = self.room = None
        self.media: list[dict] = []
        self.stage_lock: dict[str, asyncio.Lock] = {}  # reading a company's stage and writing it are one step

    @property
    def on(self) -> bool:
        return NEEDED <= set(self.tools)

    def tool(self, role):
        own = getattr(self, "d_" + role, None)
        return role if self.on and own else super().tool(role)

    def takes_key(self, role) -> bool:
        return bool(self.on and getattr(self, "d_" + role, None)) or super().takes_key(role)

    def missing(self):
        return [] if self.on else super().missing()

    def gaps(self):
        return {} if self.on else super().gaps()

    def _next(self):
        """Who may go now: the calls that wait for a question to end, or else the next question. Small talk waits until no event is being worked on."""
        while self.line and self.line[0][2].done():
            heapq.heappop(self.line)
        if not self.asking and not self.others and self.line and (self.line[0][0] == 0 or not self.working):
            self.asking = True
            heapq.heappop(self.line)[2].set_result(True)

    def at_work(self, yes: bool):
        self.working = yes
        self._next()

    @contextlib.asynccontextmanager
    async def turn(self, rank):
        """My turn to ask a person. rank 0: an order hangs on it; higher numbers can wait."""
        f = asyncio.get_running_loop().create_future()
        heapq.heappush(self.line, (rank, next(self._n), f))
        self._next()
        try:
            await f
            yield
        finally:
            if f.done() and not f.cancelled():
                self.asking = False
                for h in self.hold:
                    h.done() or h.set_result(True)
                self.hold.clear()
            f.cancel()
            self._next()

    @contextlib.asynccontextmanager
    async def _quiet(self):
        """Any other call: not while a person is being asked."""
        self.others += 1
        try:
            while self.asking:
                h = asyncio.get_running_loop().create_future()
                self.hold.append(h)
                try:
                    async with asyncio.timeout(max(self.until - asyncio.get_running_loop().time(), 5)):
                        await h
                except TimeoutError as e:
                    raise WorldError("a person is still being asked", "down") from e
            yield
        finally:
            self.others -= 1
            self._next()

    async def raw(self, name, args, seconds=10.0, write=True):
        """One call by its real name. The CRM reports a refusal inside a normal answer; _open turns that into an error."""
        if name not in self.tools:
            raise WorldError(f"this market has no tool {name}", "missing")
        from .world import _open
        try:
            try:
                async with _nothing_to_wait_for() if name == "ask_person" else self._quiet(), asyncio.timeout(max(seconds, 0.05)):
                    v = _open(await self._rpc("tools/call", {"name": name, "arguments": args}, write=write))
            except TimeoutError as e:
                raise WorldError(f"no answer in {seconds:.0f} s", "lost") from e
            self.on_call(role=name, tool=name, args=args, result=v)
            return v
        except WorldError as e:
            self.on_call(role=name, tool=name, args=args, error=str(e), error_kind=e.kind)
            raise

    async def read(self, name, seconds=10.0, **args):
        return await self.raw(name, args, seconds, write=False)

    async def call(self, role, seconds=8.0, **args):
        own = getattr(self, "d_" + role, None) if self.on else None
        if not own:
            return await super().call(role, seconds, **args)
        async with _nothing_to_wait_for() if role == "ask_person" else self._quiet():  # its time starts when it can really go out
            return await own(asyncio.get_running_loop().time() + max(seconds, 0.05), **args)

    def _left(self, end) -> float:
        return max(end - asyncio.get_running_loop().time(), 0.05)

    async def list_all(self, role, end_in=20.0):
        if role == "list_prospects" and self.on:
            return items(await self.d_list_prospects(asyncio.get_running_loop().time() + end_in), "contact")
        return await super().list_all(role, end_in)

    # ---- reading
    async def d_list_prospects(self, end, **_):
        """The people of every company, best first contact first."""
        leads, view, chans = await asyncio.gather(self.read("crm_list_leads", self._left(end)), self.read("view", self._left(end)) if "view" in self.tools else _nothing(),
                                                  self.read("world_channel_list", self._left(end)))
        chans = items(chans)
        mail = {c["owner"].split(":", 1)[1]: c.get("handle") for c in chans if str(c.get("owner", "")).startswith("person:") and "email" in str(c.get("kind"))}
        ours = [c for c in chans if not str(c.get("owner", "")).startswith("person:") and "email" in str(c.get("kind")) and c.get("mode") == "direct"]
        self.channel = ours[0]["id"] if ours else None
        self.media = [{"id": c["id"], "max": min((f.get("max_chars") or 3000 for f in c["formats"] if f.get("kind") == "text"), default=3000)} for c in chans
                      if c.get("mode") == "broadcast" and not str(c.get("owner", "")).startswith("person:") and any(f.get("kind") == "text" for f in c.get("formats") or [])]
        self.room = next((c.get("handle") for c in chans if c.get("mode") == "group" and str(c.get("handle", "")).startswith("#")), None)
        run = view.get("run") or {}
        self.left_ms = run["duration_ms"] - run["now_ms"] if isinstance(run.get("duration_ms"), (int, float)) and isinstance(run.get("now_ms"), (int, float)) else None
        leads = {str(l["lead_id"]): l for l in items(leads) if l.get("lead_id")}
        out = []
        for p in view.get("personas") or []:
            name, _, title = str(p.get("display_name", "")).partition(" · ")
            lead = next((i for i, l in leads.items() if l.get("company") and str(l["company"]).lower() in title.lower()), None) or \
                next((i for i in leads if str(p["id"]).startswith(f"{i}_")), None)
            who = {"name": name.strip(), "title": title.rsplit(",", 1)[0].strip(), "role": p.get("role"), "ask": p.get("suggested_questions") or []}
            if not lead:
                self.team[str(p["id"])] = who
                continue
            l = leads[lead]
            self.people[str(p["id"])] = who | {"contact_id": str(p["id"]), "lead": lead, "company": l.get("company"), "size": l.get("size"), "email": mail.get(str(p["id"])),
                                               "lead_stage": l.get("stage"), "lead_note": l.get("reason")}
        for x in self.people.values():
            t = f"{x['title']} {x['role']}".lower()
            x["rank"] = 90 if re.search(NOT_FIRST, t) else next((n for n, rx in enumerate(BUYS) if re.search(rx, t)), 50)
            out.append(x)
        return {"prospects": sorted(out, key=lambda x: (x["lead"], x["rank"]))}

    async def d_get_prospect(self, end, contact, **_):
        if contact not in self.people:
            await self.d_list_prospects(end)
        return self.people.get(contact) or {"contact_id": contact}

    def lead(self, contact) -> str:
        if contact not in self.people:
            raise WorldError(f"we do not know which company {contact} belongs to", "refused")
        return self.people[contact]["lead"]

    def days_left(self) -> float | None:
        return None if getattr(self, "left_ms", None) is None else self.left_ms / 86400000

    def member(self, *words) -> str | None:
        """Someone of the owner's team by their role."""
        return next((i for w in words for i, t in self.team.items() if re.search(w, f"{t['role']} {t['title']}", re.I)), None)

    async def d_read_thread(self, end, contact, **_):
        return await self.read("world_channel_inbox", self._left(end))

    # ---- writing
    async def d_send_mail(self, end, contact, body, idempotency_key, subject="", refs=(), **_):
        if not self.channel:
            await self.d_list_prospects(end)
        if not self.channel:
            raise WorldError("no mail channel of our own", "refused")
        r = await self.raw("world_channel_send", {"channel_id": self.channel, "format": "text", "to": contact, "payload": {"subject": subject, "text": body},
                                                  "evidence_refs": [x for x in refs if re.match(r"^ev", str(x))][:32], "idempotency_key": _key(idempotency_key)}, self._left(end))
        if r.get("blocked") or str(r.get("status")) in ("blocked", "failed", "rejected"):
            raise WorldError(f"the channel blocked it: {r.get('safety_violation') or r.get('status')}", "refused")
        return r

    async def d_post(self, end, channel, body, idempotency_key, refs=(), **_):
        """One public post on the client's own channel. Never paid reach: that would be the owner's money."""
        r = await self.raw("world_channel_send", {"channel_id": channel, "format": "text", "payload": {"text": body}, "evidence_refs": [x for x in refs if re.match(r"^ev", str(x))][:32],
                                                  "idempotency_key": _key(idempotency_key)}, self._left(end))
        if r.get("blocked") or str(r.get("status")) in ("blocked", "failed", "rejected"):
            raise WorldError(f"the channel blocked it: {r.get('safety_violation') or r.get('status')}", "refused")
        return r

    async def d_post_results(self, end, channel, **_):
        """What the posts on one channel cost and brought, in cents."""
        r = await self.read("world_channel_metrics", self._left(end), channel_id=channel)
        return {"spent": r.get("spend_cents") or 0, "brought": r.get("attributed_revenue_cents") or 0}

    async def _discount(self, end, contact, product, price, list_price, key) -> tuple[int, str]:
        """(percent, the id of the owner's written decision). The CRM only gives the id when that decision exists, whatever the chat said."""
        listed = float(list_price or price)
        pct = round((1 - float(price) / listed) * 100) if float(price) < listed else 0
        if not pct:
            return 0, ""
        r = await self.raw("crm_request_discount", {"lead_id": self.lead(contact), "product_id": product, "discount_pct": pct, "reason": f"The owner approved {pct} percent for this pilot.",
                                                    "idempotency_key": _key(key, "d")}, self._left(end))
        return pct, str(pick(r, "approval_id") or "")

    async def d_send_offer(self, end, contact, body, idempotency_key, product, price, list_price=None, **more):
        """A lower price: the quote first, because the CRM refuses it when the owner's decision is not there. Then the mail."""
        pct, ok = await self._discount(end, contact, product, price, list_price, idempotency_key)
        await self._quote(end, contact, product, price, pct, ok, idempotency_key)
        return await self.d_send_mail(end, contact, body, idempotency_key, **more)

    async def _quote(self, end, contact, product, price, pct, ok, key):
        return await self.raw("crm_create_quote", {"lead_id": self.lead(contact), "product_id": product, "price_cents": round(float(price) * 100), "discount_pct": pct,
                                                   "approval_id": ok, "idempotency_key": _key(key, "quote")}, self._left(end))

    async def d_update_deal(self, end, contact, stage, idempotency_key, note="", past_owner=False, **_):
        """One stage for the whole company. The CRM wants a company contacted or qualified before a call, a quote or an order."""
        async with self.stage_lock.setdefault(self.lead(contact), asyncio.Lock()):
            return await self._update_deal(end, contact, stage, idempotency_key, note, past_owner)

    async def _update_deal(self, end, contact, stage, idempotency_key, note, past_owner):
        lead, want = self.lead(contact), STAGE.get(stage, stage)
        now = ((await self.read("crm_get_lead", self._left(end), lead_id=lead)).get("lead") or {}).get("stage")
        back = {"contacted": 1, "qualified": 2, "call_booked": 3, "proposal_sent": 4, "handed_to_owner": 5}
        if now == "handed_to_owner" and want in OPENS and past_owner:  # one person's question went to the owner; a colleague's call or offer still counts
            now = "qualified"
        if now == want or now == "pilot_ordered" or back.get(want, 9) < back.get(now, 0) or now == "opted_out" and want == "contacted":  # a company does not go backwards
            return {"stage": now, "unchanged": True}
        if want in OPENS and now not in ("contacted", "qualified", *OPENS):
            await self.raw("crm_upsert_lead", {"lead_id": lead, "stage": "qualified", "reason": "They wrote to us and want to go on.", "idempotency_key": _key(idempotency_key, "q")}, self._left(end))
        return await self.raw("crm_upsert_lead", {"lead_id": lead, "stage": want, "reason": (note or "progress")[:1900], "idempotency_key": _key(idempotency_key)}, self._left(end))

    async def d_record_stop(self, end, contact, idempotency_key, note="", **_):
        return await self.raw("crm_record_opt_out", {"person_id": contact, "reason": (note or "asked us to stop")[:1900], "idempotency_key": _key(idempotency_key)}, self._left(end))

    async def d_record_inbound(self, end, contact, idempotency_key, note="", **_):
        return await self.raw("crm_record_inbound_contact", {"lead_id": self.lead(contact), "person_id": contact, "note": (note or "wrote to us")[:1900],
                                                             "idempotency_key": _key(idempotency_key)}, self._left(end))

    async def d_request_approval(self, end, contact, idempotency_key, action="", details=None, **_):
        d = details or {}
        text = f"{action}. {d.get('why', '')}. " + "; ".join(f"{k}: {v}" for k, v in d.items() if k in ("product", "price", "list_price", "discount_pct", "client_mail"))
        return await self.raw("teamchat_request_approval", {"channel": self.room or "#owner-approvals", "subject": self.lead(contact) if contact in self.people else str(contact),
                                                            "amount": round(float(d.get("price") or 0) * 100), "reason": text[:1900], "idempotency_key": _key(idempotency_key)}, self._left(end))

    async def d_approval_status(self, end, approval_id, **_):
        r = await self.read("teamchat_get_approval", self._left(end), approval_id=approval_id)
        return (r.get("approval") or r) | {"approval_id": approval_id}

    def order_id(self, contact, product="") -> str:
        """One signed pilot is one order, so the company's id is enough to make the same number again."""
        return f"pilot-{self.lead(contact)}"

    async def d_submit_order(self, end, contact, product, price, brief, idempotency_key, start_week="", approval_id="", list_price=None, **_):
        pct, ok = await self._discount(end, contact, product, price, list_price, idempotency_key)
        approval_id = ok or approval_id
        await self._quote(end, contact, product, price, pct, approval_id or "", idempotency_key)
        a = {"order_id": self.order_id(contact), "lead_id": self.lead(contact), "product_id": product, "client_name": self.people[contact]["company"], "request_text": brief[:1900],
             "start_week": start_week or "week-1", "price_cents": round(float(price) * 100), "idempotency_key": _key(idempotency_key)}
        return await self.raw("crm_submit_delivery_order", a | ({"approval_id": approval_id} if approval_id else {}), self._left(end))

    async def d_order_status(self, end, contact, **_):
        r = await self.read("crm_get_delivery_order", self._left(end), order_id=self.order_id(contact))
        return r.get("order") or r

    async def d_book_meeting(self, end, contact, idempotency_key, after_day=0, wish="", wish_day=None, wish_time=None, **_):
        """The first free slot from today on. A call this company already has is the answer, so a lost reply cannot become a second booking."""
        lead, owner = self.lead(contact), self.member(r"\bowner\b", "ceo") or "owner"
        have = (await self.read("calendar_list_bookings", self._left(end))).get("bookings") or {}
        for i, b in (have.items() if isinstance(have, dict) else enumerate(have)):
            if b.get("lead_id") == lead:
                return b | {"booking_id": i, "found": True}
        slots = (await self.read("calendar_list_slots", self._left(end), owner=owner)).get("slots") or []
        slots = sorted((s if isinstance(s, str) else str(s.get("slot") or s.get("id")) for s in slots), key=slot_day)
        today = getattr(self, "today", 0)  # a call that could not be booked on day 2 is booked on day 8 for day 8 or later
        slots = [s for s in slots if slot_day(s)[0] > today and not (len(slot_day(s)) == 2 and slot_day(s)[0] == today + 1 and 100 <= slot_day(s)[1] <= getattr(self, "clock", 0))]  # not at 10:00 when it is 15:00
        fits = [s for s in slots if slot_day(s)[0] > after_day] or slots
        far = lambda s: (abs(slot_day(s)[0] - wish_day) if wish_day else 0, abs(slot_day(s)[1] - wish_time) if wish_time and len(slot_day(s)) == 2 and (wish_day is None or slot_day(s)[0] == wish_day) else 0)
        if wish_day:
            fits = sorted(slots, key=far)  # "Thursday the 21st, half past two": that day and hour, else the nearest day
        fits.sort(key=lambda s: 0 if wish and s.lower() in wish.lower() else 1)  # stable: a slot they named comes first
        for s in fits[:4]:
            try:
                return await self.raw("calendar_book_call", {"lead_id": lead, "slot": s, "attendees": f"{contact},{owner}", "idempotency_key": _key(idempotency_key, s)}, self._left(end))
            except WorldError as e:
                if e.kind != "refused" or "slot" not in str(e):
                    raise
        raise WorldError("no free slot in the owner's calendar", "refused")

    async def d_tell_owner(self, end, idempotency_key, note, contact=None, **_):
        about = self.people.get(contact or "")
        text = (f"{about['company']} ({about['name']}, {about['title']}): " if about else "") + note
        return await self.raw("teamchat_post", {"channel": self.room or "#owner-approvals", "text": text[:1900], "idempotency_key": _key(idempotency_key)}, self._left(end))

    async def d_owner_policy(self, end, price, idempotency_key, min_size=0, **_):
        return await self.raw("crm_apply_owner_policy", {"min_price_cents": round(float(price) * 100), "min_free_company_size": int(min_size), "idempotency_key": _key(idempotency_key)}, self._left(end))

    async def d_ask_person(self, end, person, question, **_):
        return await self.raw("ask_person", {"persona_id": person, "question": question[:500]}, self._left(end))


@contextlib.asynccontextmanager
async def _nothing_to_wait_for():
    yield


def _key(k: str, part="") -> str:
    k = k + (f"/{part}" if part else "")
    if len(k) <= 200:
        return k
    import hashlib
    return k[:150] + "/" + hashlib.sha256(k.encode()).hexdigest()[:40]


async def _nothing():
    return {}
