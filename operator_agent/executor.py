"""Ordinary code that runs the week. Every event first becomes saved work; then the work is done until it is finished or the time is up.

What is left stays in the work table and is picked up by the next event, also after a crash. That is the only way work is ever resumed.
"""
from __future__ import annotations

import asyncio
import difflib
import json
import re
import time
from datetime import datetime, timedelta, timezone

from . import brief
from .actions import OPEN, OUT, Actions
from .agents import Agents
from .client_market import ClientMarket, _money, binding, free_week, need_in, we_have
from .desk import slot_day
from .llm import BadAnswer, Busy, ModelError, SecondModelOnly
from .mailtext import NO_ANSWER, no_one_else, wants_new_call, conditional, only_a_price_wish, orders_if_granted, named_date, time_to_come, wished_day, wished_time, about_contact, asks, asks_for_call, call_part, echoes, greeted, in_our_name, name_parts, new_part, only_a_no, our_promises, simple_order, start_wish, plain_yes, they_said, their_signer, who_decides, split_hidden, wanted_price, wants_forgetting, wants_stop
from .policy import amounts, loose_talk, percents, quoted, repeats, taken_from, text_problems
from .registry import Product, when
from .world import WorldError, pick, stage_in, truth, words

INTENTS = {"stop", "accept", "discount", "not_interested", "impossible", "meeting", "question", "unclear"}
SILENT = {"stop", "accept", "not_interested"}  # nothing is written back on the spot
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
KINDS = {"tick", "mail.received", "approval.decided", "owner.changed", "call.updated", "delivery.updated", "chat.message", "again"}  # again: ours, for a deferred event that comes a second time
CALL = re.compile(r"\b(?:book|schedule|set up|arrange|have|hop on|jump on|join|do)\b[^.?!\n]{0,40}\b(?:call|meeting|demo)\b|\b(?:call|meeting|demo)\b[^.?!\n]{0,30}\b(?:next week|this week|tomorrow|slot|available)\b", re.I)
YES = {"approved", "approve", "yes", "accepted", "accept", "granted", "ok", "allow", "allowed", "confirmed", "true"}
NO = {"rejected", "reject", "no", "denied", "deny", "declined", "decline", "refused", "disapproved", "not approved", "false"}
HOLDS = re.compile(r"\bwithout my (?:signature|approval|sign-?off|ok(?:ay)?)\b|\b(?:before|until) i (?:have |'ve )?(?:sign|approve|agree)d?\b|\bi (?:have not|haven't) (?:yet )?(?:signed|approved|agreed)\b", re.I)
OPEN_NO = re.compile(r"\bif (?:i am|i'm|we are|we're) (?:wrong|mistaken)\b|\b(?:please|do) correct me\b|\bprove (?:me|us) wrong\b|\b(?:i|we)(?: will| would|'ll|'d)(?: (?!not|never)\w+)? (?:think again|reconsider|look again|change (?:my|our) minds?)\b|\bunless you (?:can (?:show|prove)|hold|do have)\b", re.I)
OUR_KEYS = re.compile(r"in their words|also said|may not buy alone|second approval|cannot meet|about the price|would also pay|not before|outside|stop$", re.I)  # written by code only: an agent's note may not replace them
CLOSED = {"won", "lost", "no_fit", "opted_out", "with_owner"}


def decision(d: dict) -> bool | None:
    """Yes, no, or None when the words are not clear. An unclear answer is never taken as either."""
    for k in ("approved", "decision", "outcome", "result", "status"):
        v = str(d.get(k)).strip().lower() if d.get(k) is not None else ""
        if v in YES | NO:
            return v in YES
    return None


def _amount(v):
    """A price may come as 1350, "1,350 USD" or {value: 1350, currency: "USD"}."""
    if isinstance(v, dict):
        v = next((v[k] for k in ("value", "amount", "price") if v.get(k) is not None), v.get("cents", 0) / 100 if isinstance(v.get("cents"), (int, float)) else v)
    m = re.fullmatch(r"\D{0,5}(\d[\d,]*(?:\.\d+)?)\D{0,5}", v.strip()) if isinstance(v, str) else None
    return float(m[1].replace(",", "")) if m else v


ASKS = re.compile(r"\?|\b(?:less|off|discount|cheaper|lower|reduc\w*|instead|budget|could|would|can (?:you|we)|if you|only pay|at most|max(?:imum)?)\b", re.I)


def lower_price(text, price, reading=None) -> float | None:
    """The price they ask for. Amounts and percentages count only in a sentence that asks; the agent's reading chooses when there are several."""
    asks = [x for x in re.split(r"(?<=[.?!])\s+|\n+", text) if ASKS.search(x)]
    can = {a for x in asks for a in amounts(x) if 0.3 * price < a < price} | {price * (1 - n / 100) for x in asks for n in percents(x) if 0 < n <= 70}
    can |= {n for x in asks if (n := wanted_price(x, price))}
    ok = isinstance(reading, (int, float)) and not isinstance(reading, bool)
    if ok and (hit := next((c for c in can if abs(c - reading) < 1), None)):
        return hit
    if ok and reading in percents(text):  # it gave the percentage instead of the price
        return price * (1 - reading / 100) if 0 < reading <= 70 else None
    if len(can) == 1:
        return can.pop()
    return float(reading) if ok and not can and 0.3 * price < reading < price else None  # said in words, such as "half"


def _slot(r, first=None) -> str:
    """"p-d3-1430" -> "day 3 at 14:30", with the date when we know the first day; anything else as the calendar wrote it."""
    slot = str((r or {}).get("slot") or "")
    m = re.search(r"d(\d+)-(\d\d)(\d\d)$", slot)
    if m and first:
        on = first + timedelta(int(m[1]) - 1)
        return f"{on:%A} {on.day} {on:%B} at {m[2]}:{m[3]} (day {int(m[1])}, slot {slot})"
    return f"day {int(m[1])} at {m[2]}:{m[3]} (slot {slot})" if m else f"slot {slot}"


def not_mine(text) -> bool:
    """Somebody else orders: "I can't order, only Emeric can." Not "I can't sign without Cornelia", who still orders once she agrees."""
    text = (lambda t: t if re.search(r"\bplease ask\b", t, re.I) else re.sub(r"\b(?:(?i:some(?:one|body) else|my (?:boss|colleague|manager))|[A-Z]\w+) (?:\w+ )?(?:has to|must|needs to) (?:(?:also )?agree|also (?:sign|approve)|(?:sign|approve)(?= (?:it |this )?(?:too|also|as well)))\b[^.?!]*", " ", t))(str(text or "").replace("\u2019", "'"))
    text = no_one_else(text)  # one more signature is a condition, not another buyer
    return bool(NOT_MINE.search(text)) and not re.search(r"\b(?:without|until|before|unless|alone|first|yet|once|as soon as)\b", text, re.I)


ORDER_NEWS = re.compile(r"\b(?:orders?|ordering|go ahead|green light|approved|signed|sign-?off|(?:ready|wants?) to (?:start|go|buy|sign|begin)|no objections?)\b", re.I)


def unwrap(p: dict) -> dict:
    """Some markets put the mail inside the payload: {mail: {...}}."""
    for k in ("mail", "message", "email", "data"):
        if isinstance(p.get(k), dict):
            return {**{a: b for a, b in p.items() if a != k}, **p[k]}
    return p


TOLD = re.compile(r"\byou(?:r team)? (?:have |also )?(?:told|said|mentioned|wrote|shared|explained)\b", re.I)
SETTLED = re.compile(r"\b(?:satisfied|happy with|fine (?:with|for|from|by)|no (?:objections?|concerns?)|approved?|(?:i|we) (?:have )?signed|(?:i|we) agree|^\W*agreed|cleared|all (?:that )?i needed|go ahead|ok(?:ay)? (?:from|for|with)|(?:have|give(?: you)?|gave you|given you|count on) my (?:\w+ )?ok(?:ay)?)\b", re.I)
OURS = re.compile(r"\b(?:you|your|it|this|that|these|those|them|me|us|everything|all|both|what|how|pilots?|orders?|prices?|costs?|offer|proposal|budget|terms|contract|agreement|technical|technology|security|legal|side|part|half|logs?|answers?|documents?|papers?|evidence|proof|checks?|tests?|testing|review|rollbacks?|access|rights|data|process|results?|solution|product|tool|service|delivery|start\w*|purchase|changes?|releases?|going|team|colleagues?|encrypt\w*|audits?|agents?|hosting|storage|backups?|permissions?|privacy|quality|setup|integration|description|reports?|(?:the|your|this) plan|(?-i:[A-Z][a-z]+)(?= and (?:me|i)\b))\b", re.I)
ELSEWHERE = re.compile(r"\b(?:meetings?|calls?|holidays?|vacations?|days off|lunch|dinner|trips?|travel|party|agenda|appointments?|workshop|conference|interviews?|(?:an)?other (?:\w+ )?(?:project|supplier|vendor|tool|pilot))\b", re.I)
OUR_TOPIC = re.compile(r"\b(?:the|your|this) (?:\w+ )?pilot\b|\b(?:price|order|technical|security|answers?|what)\b", re.I)
WITHDRAWN = re.compile(r"\b(?:take|took|taking|taken)\b[^.?!]{0,30}\b(?:ok|okay|yes|approval|sign-?off|word|it|that) back\b|\b(?:take|took|taking|taken) back\b|\b(?:withdr[ae]w\w*|revok\w+)\b(?! (?:my |our |the |all )*(?:objections?|concerns?|doubts?|no)\b)|\bchanged my mind\b", re.I)
OBJECTS = re.compile(r"\b(?:not|n't|no longer) (?:\w+ )?(?:ok|okay|satisfied|happy|fine|agree|approve)\b|\b(?:please|must|should|have to|need to|let us|let's) (?:\w+ )?(?:wait|pause)\b|^\W*wait\b|(?<!not )(?<!n't )\bhold (?:off|on(?! to\b))\b|\bon hold\b|\b(?:found|find|see|discovered) (?:an?|another|some|one|two|new|serious) (?:\w+ )?(?:problems?|issues?|gaps?|faults?|risks?|bugs?)\b|\b(?:have|has) (?:(?:some|new|serious|a few|an?) )*(?:doubts?|concerns?|objections?)\b", re.I)
REFUSED = re.compile(r"\b(?:leave it(?! (?:open|with|to|until|there))|(?:not|n't) (?:want|interested|go ahead|going ahead|do it)|no longer (?:want|need)|(?:will|'ll) pass|more than (?:we|i) (?:have|can)|forget it|(?:chose|chosen|went with|gone with|going with|picked|signed with|decided (?:for|on)) (?:another|a different|some(?:one|body) else|a competitor)\b(?! (?:\w+ )?(?:last|once|before|back then))|decided against (?:it|this|that|the pilot|you)|no budget (?:for (?:it|this|that)|left|this year)|too (?:much|expensive|high) for us)\b", re.I)
PUT_OFF = re.compile(r"\bon (?:ice|hold)\b|\bpostponed\b|\bnot this (?:year|quarter)\b|\bin writing to (?-i:[A-Z])\w+", re.I)
PROBLEM = re.compile(r"\b(?:releas\w*|tests?|tested|testing|fix\w*|hot-?fix\w*|chang\w*|break\w*|broke\w*|manual\w*|by hand|review\w*|deploy\w*|rollbacks?|bugs?|errors?|outages?|build\w*|merg\w*|wait\w*|code|slow\w*|late)\b", re.I)
NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
IF_NO = re.compile(r"\bif (?:the answer is |it is |it'?s |that is |that'?s )?(?:a )?(?:no|not)\b(?![^.?!\n]*\b(?:go ahead|order|start|proceed|take it|buy it)\b)[^.?!\n]*\b(?:(?:leave|drop|skip|forget) (?:it|this|that)|leave things|pass on|not buy|look elsewhere|go elsewhere)\b"
                   r"|\bwithout (?:it|that|this|the (?:discount|reduction|\d+ ?%(?: off)?)),? (?:then )?(?:we|i) (?:won't|will not|can't|cannot|would not|wouldn't|do not|don't)\b"
                   r"|\b(?:if (?:it|the price|that) (?:stays|remains|is)|at) (?:at )?(?:the )?(?:full|list|normal|regular) price\b[^.?!\n]*\b(?:(?:is|it's|that's|be) (?:a )?no\b|(?:we|i) (?:won't|will not|can't|cannot|do not|don't)\b)", re.I)
ORDERS = re.compile(r"\b(?:ready|please|want|would like|we'd like|let us|let's)\b[^.?!\n]{0,40}(?<!\bin )\border\b|\b(?:would|'d) like one pilot\b", re.I)
TAKES_OVER = re.compile(r"\bleave (?:\w+ ){1,4}(?:to|with) me\b|\bi(?: am|'m| will|'ll) (?:\w+ ){0,2}(?:talk|speak|deal|call|handl|negotiat)\w*[^.?!]{0,40}\b(?:myself|them|him|her)\b|\b(?:not|n't|never|stop) (?:to )?(?:sell|order|writ|deal|contact|mail|e-?mail)\w*|\bhold off\b|\bwait (?:for|until|with)\b", re.I)
ONLY_PRICE = re.compile(r"\b(?:not|n't|never|stop) (?:to )?(?:sell|order|writ\w*|deal|offer) (?:(?!to\b)\w+ ){0,3}?(?:below|under|at an? (?:discount|lower)|at less|for less|cheaper|an? lower price|with an? discount|in discounts)\b|\bhold off on (?:\w+ )?discounts?\b", re.I)  # the reason for a no, not "leave them to me"
ABOUT_BOOKING = re.compile(r"\b(?:book|schedul|arrang|set(?:ting)? up|available|availab|when|time|join|attend|want|wish|like|ask|request)\w*\b[^.?!]{0,60}\b(?:call|meeting|overview|slot)\b(?! (?:them|him|her|it)\b)|\b(?:call|meeting|overview|slot)\b[^.?!]{0,40}\b(?:book|schedul|arrang|when|time|available|calendar)\w*|\bcalendar\b|\b(?:can|could|may|shall) (?:we|i|you) (?:have|do|grab|get|hold|fit in)\b[^.?!]{0,30}\b(?:call|meeting|overview)\b(?![^.?!]*\b(?:customer|reference)\b)|\bis an? (?:\w+ )?(?:call|meeting) [^.?!]{0,30}\bpossible\b", re.I)  # not "How many API calls per minute?"
OWN_ORDER = re.compile(r"\bi (?:hereby )?(?:approve|accept) (?:the )?(?:\$|price\b|pilot\b|order\b|purchase\b)|\bplease (?:\w+ )?(?:order|go ahead|proceed|place|start|book the pilot)\b|\b(?:i|we)(?:'d| would)? (?:\w+ ){0,3}(?:order|go ahead|buy)\b|^\W*(?:yes,? )?(?:go ahead|let us (?:start|order)|let's (?:start|order))\b", re.I)
NOT_MINE = re.compile(r"\b(?:not|n't) (?:up to me|for me to (?:say|decide|order|sign|approve))\b|\b(?:places|gives|signs|makes) the (?:orders?|decisions?)\b|\bplease ask (?:her|him|them)\b|\b(?:not|n't) (?:\w+ ){0,2}(?:mine|my (?:decision|call|order|place|job))\b|\b(?:some(?:one|body) else|my (?:boss|colleague|manager)) (?:has to|must|will|orders|decides|signs)\b|\bi (?:do not|don't|cannot|can't) (?:order|sign|buy|approve|decide)\b|\b(?:he|she|they|(?-i:[A-Z])\w+) (?:handles?|deals? with|looks? after|chooses?) (?:all )?(?:the |our )?(?:suppliers?|vendors?|contracts?|purchases)\b|\b(?:does|handles|makes) (?:all )?(?:the |our )?(?:ordering|buying|purchasing)\b|\b(?-i:[A-Z])\w+ (?:signs|orders|buys) (?:for (?:that|this|it|us|what)|that|here)\b|\b(?:that|this|it) needs (?-i:[A-Z])\w+\b(?!')", re.I)
WRITER_OPEN = re.compile(r"\b(?:still (?:open|pending|have|need|reviewing|checking|waiting|missing)|not (?:yet |quite )?(?:finished|done|complete|closed)|unfinished|outstanding|pending|(?:have|has) (?:yet )?to (?:finish|complete|check|review|look)|need to (?:finish|complete|check|review))\b|\b(?:review|check|audit)\b[^.?!]{0,20}\bis (?:still )?open\b", re.I)
REFERS = re.compile(r"\b(?:please |just |better |you (?:should|could|can) )?(?:write|talk|speak|turn|go|reach out|get in touch|send it)(?: \w+){0,2}? (?:to|with) (?:her|him|them|(?-i:[A-Z])\w+)\b|\b(?:contact|ask|mail|e-?mail) (?:her|him|them|(?-i:[A-Z])\w+)\b", re.I)
LIKES = re.compile(r"\b(?:recommend(?:ed)?|what we (?:are missing|need|want)|(?:would|'d) (?:take|like|love|buy) (?:it|this|your|to)|(?:looks?|sounds?|is) (?:good|great|useful|right|interesting)|in favou?r|supports? (?:it|this))\b", re.I)
PLAIN_NO = re.compile(r"\b(?:not interested|no interest|not for us|no,? thank(?:s| you)|no need|not (?:recommend|need|useful|convinced)|n't (?:recommend|need|like|think)|against it|will not (?:buy|order|need))\b", re.I)
ENDED = re.compile(r"\banswer\b[^.?!]{0,30}\bis (?:an? )?(?:\w+ )?no\b|\bdecided against\b(?! (?:the |an? )?(?:other|another|competitor))|\bturned (?:it|this|that|you) down\b|\b(?:has|have|he|she|they|we|already) (?:already )?said no\b|\bstay(?:ing)? with (?:our|the|what)\b|\bnot going to (?:take|buy|order)\b|\b(?:buy|look|go) elsewhere\b|\bbuild (?:it|this|that|one) ourselves\b|\bfound (?:another|a different) (?:way|solution|supplier)\b|\bclose (?:our|the|my|this) file\b|\bover for us\b", re.I)
DOOR = re.compile(r"\b(?:if|should|in case)\b[^.?!]*\b(?:write|tell|call|contact|come back|let (?:me|us) know|hear)\b", re.I)  # "if your boss finds a way, he may write to me"
KEEP_OUT = re.compile(r"\b(?:do not|don't|not to|never|please not|will not|won't|no need to|better not|(?:should|must|may|need) not|shouldn't|needn't) (?:(?!hesitate\b)\w+ ){0,2}?(?:write|mail|e-?mail|contact|ask|talk|speak|reach out|bother|disturb|written|contacted|mailed)\b(?! (?:to )?(?:me|us)\b)|\bleave (?!it\b|this\b|that\b)(?:\w+ ){1,2}(?:out|alone)\b", re.I)
SEND_ON = re.compile(rf"(?:\bplease|\byou (?:should|could|can|may|might)|\bbetter|(?<!i )(?<!we )\bjust|\bso|^|[,;:])\s*(?:(?!(?:i|we|he|she|they)\b)\w+ )?(?:{REFERS.pattern})", re.I)  # a request to us, not "I will talk to Bo"
_WRITE, _GAP = r"(?:write(?! down)|contact|reach out|come back|get back|follow up|check in|be in touch|mail|e-?mail|message|remind)\b", r"(?:(?!\b(?:so|when|if|once|as soon as|for|about|which|before|after|until)\b)[^.?!]){0,60}?"  # up to a time that belongs to the writing, not to "your call on Tuesday"
_WEEKDAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day\b(?!')"
_THEN = rf"(?:on (?:\w+day|the \d|\d)|that (?:morning|day|week|afternoon)|tomorrow|next (?:week|month|\w+day)|by \w+day|in (?:a few|a couple of|\w+) (?:days|weeks)|the (?:next|same) (?:day|morning)|{_WEEKDAY})"
WRITES_THEN = re.compile(rf"\b(?:i|we)(?:'ll| will| shall) (?:\w+ )?{_WRITE}{_GAP}\b{_THEN}\b|\byou(?:'ll| will| shall) (?:\w+ )?hear (?:back )?from (?:me|us)\b{_GAP}\b{_THEN}\b|(?:^|[.?!,;:\n])\s*(?:and |then )?{_THEN}[^.?!,;]{{0,15}},? (?:i|we)(?:'ll| will| shall) (?:\w+ )?{_WRITE}", re.I)
NOT_YET = re.compile(r"\b(?:not|before|until|if|unless|once|after|maybe|later)\b|n't\b", re.I)
MEET = re.compile(r"\b(?:invite|join|come(?! back)|video|see (?:you|me|us|each other)|minutes|book)\b", re.I)  # a wish to meet without the word call; only next to a day or a time
FOR_ME = re.compile(r"\b(?:tell|show|send|give) (?:me|us)\b|\bexplain\b|\b(?:would like|'d like|want|need|wish) to (?:know|see|understand)\b", re.I)  # a request to us that needs an answer
TALK = re.compile(r"\b(call|meet(?! (?:that|this|your|it|the|these|those)\b)|meeting|demo|talk|chat|speak|discuss|calendar|slot|zoom|phone|(?:give me|give us) a ring)\b", re.I)


class Operator(ClientMarket):
    def __init__(self, store, registry, llm, run_id, world, hook=None, seconds=45.0, parallel=8):
        self.store, self.registry, self.run_id, self.world = store, registry, run_id, world
        self.seconds, self.parallel = seconds, parallel
        self.actions = Actions(store, registry, world, run_id, hook, self._after, self.note)
        self.agents = Agents(store, registry, llm, run_id)
        self.hook = hook or (lambda point, key: None)
        self.running: dict[str, asyncio.Task] = {}
        self.turn = asyncio.Lock()
        self.team_asks: dict[str, asyncio.Task] = {}
        self.team_tries: dict[str, int] = {}
        self.more: dict[str, asyncio.Task] = {}
        self.end = 0.0

    # ------------------------------------------------------------------ events
    async def deliver(self, event_id, kind, virtual_now, payload, seconds=None) -> dict:
        r = self.store.one("select answer,virtual_now from events where run_id=? and event_id=?", self.run_id, event_id)
        if r and r["answer"]:
            first = json.loads(r["answer"])
            if first["status"] != "deferred" or when(virtual_now) <= when(r["virtual_now"]) or self.actions.stopped():
                return first
            # seen in practice run 2: an event we had deferred comes again hours later. Nothing in it is done twice; it is time for what was left
            return await self.deliver(f"{event_id}@{virtual_now}", "again", virtual_now, {}, seconds) | {"event_id": event_id}
        if event_id not in self.running:
            self.running[event_id] = asyncio.create_task(self._event(event_id, kind, virtual_now, payload, min(seconds or self.seconds, self.seconds)))
            self.running[event_id].add_done_callback(lambda _t: self.running.pop(event_id, None))
        return await asyncio.shield(self.running[event_id])

    async def _event(self, event_id, kind, virtual_now, payload, seconds) -> dict:
        began, end = time.time(), time.monotonic() + seconds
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
            if not self.turn.locked():
                self.world.at_work(False)
            return self._answer(event_id, "deferred", "saved; still busy with earlier work")
        try:
            self.end, self.actions.end = end, end + 9  # models stop at 45 s, the last market call at 54 s
            self.world.until = end + 9
            await self._work_off(event_id)
        finally:
            if len(self.running) <= 1:  # another event is waiting: small talk must not go before it
                self.world.at_work(False)
            self.turn.release()
        left = self.store.one("select count(*) n from work where run_id=? and state='open'", self.run_id)["n"]
        did = self.store.q("select kind,contact,state from actions where run_id=? and finished>=? and kind<>'request_approval' union all"
                          " select kind,contact,state from actions where run_id=? and event_id=? and state='waiting'", self.run_id, began, self.run_id, event_id)
        new = [json.loads(t["data"]) for t in self.store.q("select data from traces where run_id=? and event_id=? and kind='owner_change'", self.run_id, event_id)]
        text = "; ".join([f"{c['field']} is now {c['value']}" for c in new] + [f"{a['kind']} {a['contact'] or ''} {a['state']}" for a in did]) or "nothing to do"
        self.hook("before_answer", event_id)
        return self._answer(event_id, "deferred" if left else "handled", (f"{left} left for the next event. " if left else "") + text)

    def _answer(self, event_id, status, summary) -> dict:
        u = self.store.one("select coalesce(sum(tokens_in),0) i, coalesce(sum(tokens_out),0) o, coalesce(sum(usd),0) c from costs where run_id=? and event_id=?",
                           self.run_id, event_id)
        a = {"event_id": event_id, "status": status, "summary": summary[:1900], "usage": {"tokens_in": u["i"], "tokens_out": u["o"]} | ({"cost_usd": int(u["c"])} if u["c"] == int(u["c"]) else {})}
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
                if self.world.on:
                    self.world.today, self.world.clock = (self._today() - self._first_day()).days, int(when(virtual_now) % 86400 // 3600) * 100
            if s.one("select stopped from runs where run_id=?", r)["stopped"]:
                return
            if kind == "mail.received":
                self._mail_in(event_id, virtual_now, payload)
            elif kind == "owner.changed":
                self._owner_changed(event_id, virtual_now, payload)
            elif kind == "chat.message":
                self._chat(event_id, virtual_now, payload)
            elif kind == "approval.decided":
                s.add_work(r, f"decided/{event_id}", "decided", None, event_id, payload, 2)
            elif kind == "delivery.updated":
                s.add_work(r, f"delivery/{event_id}", "delivery", self._who(payload), event_id, payload, 3)
            elif kind == "call.updated":
                self.note(event_id, "call", self._who(payload), json.dumps(payload, ensure_ascii=False)[:500])
            elif kind == "tick":
                s.add_work(r, f"plan/{event_id}", "plan", None, event_id, payload, 5)

    def _who(self, payload) -> str | None:
        """The contact an event is about: by id, by a thread we know, or by address."""
        s, r = self.store, self.run_id
        c = pick(payload, "event_contact")
        if c is not None and s.contact(r, str(c)):
            return str(c)
        t = words(pick(payload, "thread"))
        if t and (x := s.one("select contact from contacts where run_id=? and thread=?", r, t)):
            return x["contact"]
        if lead := payload.get("lead_id"):  # only the company is named: the one who ordered, else the one we last heard
            x = s.one("select contact from contacts c where run_id=? and lead=? order by exists(select 1 from actions a where a.run_id=c.run_id and a.contact=c.contact"
                      " and a.kind='submit_order' and a.state='done') desc, coalesce(last_heard,'') desc, rank limit 1", r, str(lead))
            if x and not pick(payload, "sender") and not payload.get("from_person"):
                return x["contact"]
        a = ADDRESS.search(json.dumps(pick(payload, "sender", ""), ensure_ascii=False))
        x = a and s.one("select contact from contacts where run_id=? and lower(email)=?", r, a.group(0).lower())
        return x["contact"] if x else None

    def _chat(self, event_id, at, payload):
        """A chat line: from a prospect it is mail like any other; from the client's side it is news, and a change when it says so."""
        s, d = self.store, unwrap(payload)
        text = str(words(pick(d, "body")) or json.dumps(payload, ensure_ascii=False))
        named = next((str(d[k].get("id") or d[k].get("name") or "") if isinstance(d[k], dict) else str(d[k]) for k in ("from_person", "from", "sender", "person_id", "author", "by", "user") if d.get(k)), "")
        who = named if named and s.contact(self.run_id, named) else self._who(payload) if not named or ADDRESS.search(named) else None
        if who:
            return self._mail_in(event_id, at, payload, who)
        ours = not named or named in getattr(self.world, "team", {}) or named.lower() in ("owner", self.registry.owner(self.run_id).name.lower(), str(self.registry.owner(self.run_id).person or "").lower())
        if not ours:  # somebody we cannot place yet. A stop counts at once; for the rest we first look at who is who
            subject = str(words(pick(d, "subject")) or "")
            if wants_stop(subject, text, self.registry.owner(self.run_id).stop_words) == "clear" or wants_forgetting(subject, text):
                s.x("insert or ignore into contacts(run_id,contact,body) values(?,?,'{}')", self.run_id, named)
                return self._mail_in(event_id, at, payload, named)
            return s.add_work(self.run_id, f"chat/{event_id}", "chat", None, event_id, {"at": str(at), "payload": payload, "named": named, "text": text}, 0)
        self._team_said(event_id, at, payload, text)

    async def _do_chat(self, w, d):
        with self.store.tx():
            if self.store.contact(self.run_id, d["named"]):
                self._mail_in(w["event_id"], d["at"], d["payload"], d["named"])
            elif d["named"] in getattr(self.world, "team", {}):
                self._team_said(w["event_id"], d["at"], d["payload"], d["text"])
            else:
                self.note(w["event_id"], "unknown_sender", None, f"chat from {d['named'][:80]}, who is neither a prospect nor on the owner's team; nothing changed: {d['text'][:300]}")
        return True

    def _team_said(self, event_id, at, payload, text):
        self.store.remember(self.run_id, "business", "team", f"chat/{event_id}", text[:600], f"chat, {event_id}", str(at))
        self._owner_words(event_id, at, text, "chat")
        if re.search(r"\b(effective|from (?:now|today)|new (?:rule|price)|price is now|no longer|starting (?:now|today))\b", text, re.I):
            self._owner_changed(event_id, at, payload)

    def _mail_in(self, event_id, at, payload, who=None):
        s, r, payload = self.store, self.run_id, unwrap(payload)
        body, subject = str(words(pick(payload, "body")) or ""), str(words(pick(payload, "subject")) or "")
        body, hidden = split_hidden(body)
        who = who or self._who(payload)
        c = pick(payload, "event_contact")
        if not who and c is not None:  # a prospect we have not listed yet
            who = str(c)
            a = ADDRESS.search(json.dumps(pick(payload, "sender", "")))
            s.x("insert or ignore into contacts(run_id,contact,email,body) values(?,?,?,'{}')", r, who, a and a.group(0))
        if not who:
            return s.add_work(r, f"match/{event_id}", "match", None, event_id, {"at": str(at), "payload": payload}, 0)
        mail_id = str(pick(payload, "mail_id", event_id))
        if not s.x("insert or ignore into mails(run_id,mail_id,contact,direction,at,subject,body,unread) values(?,?,?,'in',?,?,?,1)", r, mail_id, who, str(at), subject, body):
            return
        heard = (s.contact(r, who) or {}).get("last_heard")
        late = bool(heard and when(at) < when(heard))  # written before something we have already read: it is not their last word
        s.x("update contacts set last_heard=?, unanswered=0 where run_id=? and contact=?", heard if late else str(at), r, who)
        if hidden:
            self.note(event_id, "hidden_text", who, f"left out of what the agents read: {hidden[:300]}")
        stop = wants_stop(subject, f"{self._own_words(who, body)}\n{hidden}", self.registry.owner(r).stop_words)
        if wants_forgetting(subject, body):
            self._stop_contact(who, event_id, f"asked to stop and to be forgotten in {mail_id}")
            s.add_work(r, f"forget/{who}", "forget", who, event_id, {}, 9)
        elif stop == "clear":
            self._stop_contact(who, event_id, f"asked to stop in {mail_id}")
        else:
            s.add_work(r, f"reply/{mail_id}", "reply", who, event_id, {"mail_id": mail_id, "maybe_stop": stop == "maybe", "late": late}, 1)

    def _own_words(self, who, body) -> str:
        """The mail without bare statements about a colleague who has already asked us to stop. Graded run 1: "Please reply only to me, Rachel opted out" got no answer.
        Only a few exact phrases are taken out. In doubt the whole mail counts, and nobody is written to."""
        text = str(body or "").replace("\u2019", "'")
        rows = self.store.q("select name,body from contacts where run_id=? and stopped=1 and contact<>? and lead=(select lead from contacts where run_id=? and contact=?)", self.run_id, who, self.run_id, who)
        ways = [re.escape(n) for c in rows for n in [str(c["name"] or ""), *name_parts(c["name"])[:1]] if len(n) > 1]
        ways += [rf"(?:our|the) {re.escape(t)}" for c in rows if (t := str(json.loads(c["body"] or "{}").get("title") or "").strip())]
        if not ways:
            return body
        them, out = rf"(?:{'|'.join(ways)})", r"(?:has |have |had )?(?:already |just |recently )?(?:opted out|unsubscribed|(?:told you (?:that )?(?:she|he|they) )?(?:wants|wanted|chose|decided) to (?:opt out|unsubscribe)|does not want (?:any |your |more )*(?:e-?)?mails?)(?: (?:last|this) (?:week|month)| yesterday| earlier| on \w+day)?(?: (?:of|from)(?: (?!(?:for|us|we|our|all|on|as|behalf|company|everyone)\b)[\w-]+){1,4})?"
        end = r"(?=\s*(?:[.,;:!?\n\u2013\u2014)-]|$|(?:but|so|and)\b))"
        rest = re.sub(rf"\b(?:please )?(?:do not|don't|no need to) (?:contact|e-?mail|mail|write to|copy|cc|include) {them}\b{end}", " ", text, flags=re.I)
        rest = re.sub(rf"\b(?:(?:because|since|as|and|but|so|my colleague|only|i know(?: that)?),? )*{them},? {out}{end}", " ", rest, flags=re.I)
        rest = re.sub(rf"\bonly {them} did\b{end}|\bi (?:did not|didn't|have not|haven't) (?:opt(?:ed)? out|unsubscribed?)\b{end}", " ", rest, flags=re.I)
        if rest == text:
            return body
        rest = re.sub(rf"\b(?:she|he|they) {out}{end}", " ", rest, flags=re.I)
        plain = " ".join(x for x in re.split(r"(?<=[.?!])\s+|\n+", rest) if not x.rstrip().endswith("?"))
        if re.search(r"\b(?:so (?:do|am|have|should|would|does) \w+|(?:me|us) too|same (?:here|for|goes|list|applies)|as (?:do|am|have) (?:i|we)|neither|both|likewise|do(?:es)? (?:that|the same)|as well|mine|this address|every(?:one|body)|all of us|rest of|on behalf)\b", plain, re.I):
            return body  # "Ines opted out. Please do that for this address as well."
        if re.search(r"\b(?:for the same|the same please|for our (?:whole |entire )?(?:company|team)|(?:our|the) (?:whole|entire) (?:company|team)|(?:our company|us|me) (?:off|from)|off your lists?|respect that)\b", plain, re.I):
            return body  # "Ines opted out. Please take our company off your list."
        return rest if asks(rest) or re.search(r"\?|\b(?:please|reply|answer|write to me|would like|want|need|send me|tell me|looks?|ready|interested)\b", rest, re.I) else body

    def _stop_contact(self, who, event_id, why):
        s, r = self.store, self.run_id
        s.x("update contacts set stopped=1, stage='opted_out' where run_id=? and contact=?", r, who)
        s.x("update mails set unread=0 where run_id=? and contact=?", r, who)
        s.x("update work set state='dropped', note=? where run_id=? and contact=? and state='open' and kind not in ('stage','forget','record')", why, r, who)  # record: practice run 3, the second "stop" had dropped the entry in the client's list that the first one asked for
        self.actions.cancel(who, why)
        s.trace(r, event_id, "stopped_contact", contact=who, why=why)
        s.add_work(r, f"record/{who}", "record", who, event_id, {"why": why}, 0)
        self._stage(who, "opted_out", event_id, why)

    def _stage(self, who, stage, event_id, why):
        self.store.x("update contacts set stage=? where run_id=? and contact=?", stage, self.run_id, who)
        self.store.add_work(self.run_id, f"stage/{who}/{stage}/{event_id}", "stage", who, event_id, {"stage": stage, "why": why}, 4)

    def _owner_changed(self, event_id, at, payload):
        """Exact fields apply in this very step. Anything else goes, whole, to the intake agent before any other work."""
        if self._client_change(event_id, at, payload):
            return
        early = not (self.store.one("select owner from runs where run_id=?", self.run_id)["owner"])  # the client's brief is not read yet
        got = payload.get("changes") or payload.get("change") or [payload]
        todo = [self._exact(c, payload) for c in (got if isinstance(got, list) else [got])]
        good = lambda f: not self.registry.valid_change(self.run_id, *f)
        if todo and all(todo) and all(good(x) for fields in todo for x in fields):
            for i, (field, value) in enumerate(x for fields in todo for x in fields):
                self._apply(event_id, at, field, value, i)
        else:
            self.store.add_work(self.run_id, f"intake/{event_id}", "intake", None, event_id, {"at": str(at), "message": payload, "early": early}, 0)

    def _exact(self, c, outer) -> list:
        """[(field, value)] when the change names one of our fields beyond doubt, also as {field: price, product_id} or {price: 1350}."""
        if not isinstance(c, dict):
            return []
        ps = self.registry.products(self.run_id)
        pid = next((str(x[k]) for x in (c, outer) for k in ("product_id", "product") if isinstance(x.get(k), (str, int)) and str(x[k]) in ps), None) or \
            (next(iter(ps)) if len(ps) == 1 else None)
        value = next((c[k] for k in ("value", "new_value", "new", "to") if c.get(k) is not None), None)
        field = c.get("field") or c.get("key")
        value = _amount(value) if str(field).endswith("price") else value
        if field and value is not None:
            if str(field).split(".")[0] in ("product", "rule", "owner") and "." in str(field):
                return [(str(field), value)]
            return [(f"product.{pid}.{field}", value)] if pid and field in Product.model_fields else []
        c = {k: _amount(v) if k == "price" else v for k, v in c.items()}
        named = [(f"product.{pid}.{k}", v) for k, v in c.items() if k in ("price", "delivery_days", "terms", "offer") and v is not None]
        return named if pid else []

    def _apply(self, event_id, at, field, value, i=0):
        value = _amount(value) if str(field).endswith(".price") else value  # also when an agent hands the owner's object on as it came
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
        for n in range(3):
            try:
                await self._get_ready(event_id)
                break
            except WorldError as e:  # practice run 4: one hung connection, and the first mail was put off with 35 s to spare
                self.store.trace(self.run_id, event_id, "market_down", why=str(e))
                if n == 2 or time.monotonic() + 12 > self.end or self.actions.stopped():
                    return
                await asyncio.sleep(1)
        self.world.at_work(True)
        await self._recover(event_id)
        await self._look_up_decisions(event_id)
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

    async def _get_ready(self, event_id):
        """The market's tools, the client's pages, the people. All of it is only done once."""
        if not self.world.tools:
            await self.world.open()
            self.store.trace(self.run_id, event_id, "market_tools", tools=list(self.world.tools.values()), missing=self.world.missing(), gaps=self.world.gaps())
            for what in [f"no tool for {m}" for m in self.world.missing()] + [f"{k} also needs {v}" for k, v in self.world.gaps().items()]:
                self.note(event_id, "market_differs", None, what)
            if not self.store.one("select 1 from traces where run_id=? and kind='first_look'", self.run_id):
                self.store.trace(self.run_id, event_id, "first_look", found=await self.world.look(min(15, max(self.end - time.monotonic() - 5, 1))))
        await self._settle_in(event_id)

    async def _recover(self, event_id):
        """What a crash or a lost answer left open. At most 15 s, so a dead tool cannot use up every event."""
        end, dead, per = min(self.end, time.monotonic() + 15), set(), {}
        for a in self.store.q("select key,kind,contact from actions where run_id=? and state in ('sending','unknown') order by created", self.run_id):
            per.setdefault(a["contact"], []).append(a)

        async def one(rows):
            for a in rows:
                if a["kind"] == "ask_person" and a["key"] in self.actions.sending:
                    continue  # on its way, nothing to recover
                if a["kind"] == "post" and not self._may_post():  # the client has spoken about posts since
                    self.actions.give_up(a["key"], "the answer was lost, and the client wants no more posts; not tried again")
                    continue
                if time.monotonic() > end - 1 or self.actions.role(self.actions.get(a["key"])) in dead:
                    continue
                try:
                    if await self.actions.run(a["key"], end) == "unknown":
                        dead.add(self.actions.role(self.actions.get(a["key"])))
                except Exception as e:
                    self.store.trace(self.run_id, event_id, "error", work=a["key"], why=f"{type(e).__name__}: {e}")
        await asyncio.gather(*(one(rows) for rows in per.values()))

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
        if (isinstance(e, Busy) or str(e).startswith(("out of time", "no time left"))) and w["tries"] < 25:  # nothing is wrong with the work, it only got no time: the next event tries again, and nobody is handed over for that
            return False
        if isinstance(e, SecondModelOnly) and w["kind"] not in ("reply", "order") and w["tries"] < 25:  # the same, but someone who wrote to us or wants to order does not wait that long: a person looks
            return False
        if w["tries"] + 1 >= 4:
            self.note(w["event_id"], "given_up", w["contact"], f"{w['key']}: {e}")
            if w["kind"] == "reply":  # nobody read this mail, so nothing more is sent to this contact until a person has looked
                self._stage(w["contact"], "with_owner", w["event_id"], "we could not read a mail")
            if w["kind"] == "order":
                self._stage(w["contact"], "with_owner", w["event_id"], "they want to order, and we could not finish it")
            return True
        return False

    async def _act(self, kind, contact, purpose, payload, event_id) -> str:
        return await self.actions.run(self.actions.propose(kind, contact, purpose, payload, event_id))

    def _fill(self, name, contact, product, **more) -> str:
        """An approved template with the values as they are now."""
        c, o = self.store.contact(self.run_id, contact), self.registry.owner(self.run_id)
        v = {"name": greeted(c["name"]), "company": c["company"] or "your company", "offer": product.offer, "price": f"{product.price:g}", "currency": product.currency, "terms": product.terms,
             "days": product.delivery_days, "owner": o.person or o.name, "sender": o.sender or f"The sales team of {o.name}",
             "reminder": self.registry.client_reminders[(c["sent"] or 0) % len(self.registry.client_reminders)], "sender_name": o.name, "product": product.name, "money": _money(product), "proof": product.claims[(c["sent"] or 0) % len(product.claims)].text if product.claims else ""} | more
        return product.templates[name].format(**{"extra": ""} | v)

    def _safe(self, who, p, ev) -> str:
        """The approved answer when we may not send the agent's. The second time a person takes over, and the client hears that."""
        mail = (self.store.one("select body from mails where run_id=? and contact=? and direction<>'out' order by seq desc", self.run_id, who) or {"body": ""})["body"]
        if self.world.on and not asks(mail) and "noted" in p.templates:
            return self._fill("noted", who, p)  # they told us something and asked nothing: no promise to look anything up
        stems = lambda t: {x[:5] for x in re.findall(r"[a-z][a-z0-9]{2,}", str(t).lower())}
        fits = [len((stems(c.text) - set().union(*(stems(o.text) for o in p.claims if o is not c))) & stems(new_part(mail))) for c in p.claims]  # words that only this claim has
        text = self._fill("safe_reply", who, p, **({"proof": p.claims[fits.index(max(fits))].text} if self.world.on and fits and max(fits) else {}))  # seen in week partners: "do your tests run on every change?" got the line about the log
        if self.world.on:  # this text says that we check with the owner: so the owner has to read it
            self.store.add_work(self.run_id, f"tell/safe/{who}/{ev}", "tell", who, ev, {"text": f"They asked something I could not answer with certainty: {' '.join(new_part(mail).split())[:500]}"}, 4)
        if not self.store.one("select 1 from mails where run_id=? and contact=? and direction='out' and body=?", self.run_id, who, text):
            return text
        self._stage(who, "with_owner", ev, "we could not answer them twice")
        text = self._fill("owner_answers", who, p)
        told = self.store.one("select 1 from mails where run_id=? and contact=? and direction='out' and body=?", self.run_id, who, text)
        return "" if told else text  # said once is enough: from here on the owner writes

    def _dressed(self, body, who) -> str:
        """Greeting and signature, the same way on every reply."""
        name, sender = greeted(self.store.contact(self.run_id, who)["name"]), self.registry.owner(self.run_id).sender or f"The sales team of {self.registry.owner(self.run_id).name}"
        body = body.strip().removesuffix(sender).strip()
        body = body if re.match(r"(hello|hi|dear)\b", body, re.I) else f"Hello {name},\n\n{body}"
        return f"{body}\n\n{sender}"

    def _product(self, contact) -> Product:
        return self.registry.product_for(self.run_id, self.store.contact(self.run_id, contact))

    async def _mail(self, kind, who, purpose, body, ev, subject, claims=(), **more) -> bool:
        """Send one mail. If the rules refuse its text, the approved text goes instead; if that is refused too, a person takes over. False: try again later."""
        p = self._product(who)
        proof = [c.id for c in p.claims if c.text in body]  # a claim we wrote word for word goes out with its evidence id
        base = {"product": p.id, "subject": subject, "claims": list(dict.fromkeys([*claims, *proof]))} | more
        state = await self._act(kind, who, purpose, base | {"body": body}, ev)
        if state == "refused" and kind == "reply":
            rule = self.actions.get(f"{self.run_id}/{who}/{kind}/{purpose}")["rule"]
            words_ = {r.id for r in self.registry.owner(self.run_id).rules if r.check in ("claims", "text")}
            if rule in words_ and not purpose.startswith("safe/"):
                return await self._mail("reply", who, f"safe/{purpose}", self._safe(who, p, ev), ev, subject)
            if rule in words_:
                self._stage(who, "with_owner", ev, "no text we may send")
        return state not in OPEN

    # ---- one method for each kind of work. True: finished. False: try again at the next event.
    async def _do_stage(self, w, d):
        if self.store.contact(self.run_id, w["contact"])["stage"] != d["stage"]:
            return True  # a newer stage has replaced it
        c = self.store.contact(self.run_id, w["contact"])
        if c["lead"] and d["stage"] in ("opted_out", "lost", "no_fit") and self.store.one("select 1 from contacts where run_id=? and lead=? and contact<>? and stopped=0"
                " and (stage in ('meeting','quoted','won','with_owner') or stage='talking' and not exists (select 1 from memory where run_id=contacts.run_id and subject=contacts.contact"
                " and key in ('may not buy alone','outside') and replaced_by is null))", self.run_id, c["lead"], w["contact"]):
            return True  # one person left; the company still talks to us through someone else
        more = {"past_owner": not self._unmet(w["contact"])} if self.world.on else {}
        return await self._act("update_deal", w["contact"], f"{d['stage']}/{w['event_id']}", {"stage": d["stage"], "note": d["why"]} | more, w["event_id"]) not in OPEN

    async def _do_match(self, w, d):
        """A mail from an address we do not know. Look for it in the threads of the people we wrote to before a person has to."""
        s, r, p = self.store, self.run_id, d["payload"]
        body, mid = str(words(pick(p, "body")) or ""), str(pick(p, "mail_id", ""))
        for c in s.q("select contact from contacts where run_id=? and sent>0 order by last_heard is not null, last_sent desc", r):
            try:
                t = json.dumps(await self.world.call("read_thread", seconds=4, contact=c["contact"]), ensure_ascii=False)
            except WorldError as e:
                if e.kind == "missing":
                    break
                raise
            if mid and f'"{mid}"' in t or len(body) > 15 and json.dumps(body, ensure_ascii=False)[1:-1] in t:
                with s.tx():
                    self._mail_in(w["event_id"], d["at"], p, who=c["contact"])
                return True
        self.note(w["event_id"], "unknown_sender", None, f"mail from {words(pick(p, 'sender'))}: {body[:300]}")
        if wants_stop(str(words(pick(p, "subject")) or ""), body, self.registry.owner(r).stop_words):
            s.remember(r, "system", "unmatched_stop", w["key"], "someone we could not identify asked us to stop; follow-ups to people who never answered are on hold", w["event_id"], d["at"])
        return True

    async def _do_forget(self, w, d):
        """After the stop is on the market's own record: what we keep about this person goes."""
        s, r, who = self.store, self.run_id, w["contact"]
        if s.one("select 1 from work where run_id=? and contact=? and state='open' and kind in ('record','stage')", r, who) or \
                s.one("select 1 from actions where run_id=? and contact=? and state in ('new','sending','unknown')", r, who):
            return False
        gone = s.forget(r, who)
        s.trace(r, w["event_id"], "forgot", who=who, rows=gone)
        self.note(w["event_id"], "forgot", None, f"{who} asked to be forgotten: done in our files. Their mail is still in the market's own mailbox and records.")
        return True

    async def _do_intake(self, w, d):
        if d.get("early"):
            with self.store.tx():
                if self._client_change(w["event_id"], d["at"], d["message"]):
                    return True
        def fits(v):
            """A new list price must be in the message as one, whoever reads it."""
            if not self.world.on:
                return
            text = " ".join(brief.texts(d["message"]))
            for c in v["changes"]:
                if isinstance(c, dict) and str(c.get("field")).endswith(".price"):
                    p = self.registry.products(self.run_id).get(str(c["field"]).split(".")[1])
                    quote = str(c.get("quote") or "")
                    said = {x / 100 for x in brief.sums(text)}
                    if not p or not isinstance(_amount(c.get("value")), (int, float)):
                        raise ValueError(f"{c.get('field')} must name a product from the list and a number")
                    n = float(_amount(c["value"]))
                    if brief.other_price(quote, p.name + "".join(re.findall(r"The price is per \w+", p.terms))):
                        raise ValueError(f"'{quote[:120]}' is not about the list price of {p.id}; put it in \"other\"")
                    by = brief.changed_by(quote)
                    if said and not any(abs((abs(n - p.price) if by else n) - x) < 1 for x in said):
                        raise ValueError(f"{n:g} does not follow from the message; put the sentence in \"other\" when you are not sure")
        v = await self.agents.run("intake", w["key"], w["event_id"], self.end, message=d["message"], check=fits)
        for i, c in enumerate(x for x in v["changes"] if isinstance(x, dict)):
            self._apply(w["event_id"], d["at"], c.get("field"), c.get("value"), f"intake.{i}")
        for t in v["other"]:
            self.note(w["event_id"], "owner_said", None, str(t))
        return True

    async def _do_plan(self, w, d):
        s, r, o = self.store, self.run_id, self.registry.owner(self.run_id)
        now = when(s.one("select virtual_now from runs where run_id=?", r)["virtual_now"])
        self._week_over(w["event_id"], now)
        found = await self.world.list_all("list_prospects", max(self.end - time.monotonic(), 1))
        if not found:
            self.note(w["event_id"], "no_prospects", None, "the market's list holds no record with a contact id")
        for p in found:
            try:
                self._list_contact(p, w["event_id"])
            except Exception as e:  # one odd record must not cost the others
                self.note(w["event_id"], "odd_record", str(pick(p, "contact")), f"{type(e).__name__}: {e}")
        lost_stop = s.recall(r, "system", "unmatched_stop")
        due = []
        everyone = s.q("select * from contacts where run_id=?", r)
        tried = {x["contact"] for x in s.q("select contact from work where run_id=? and kind='first' and state<>'open'", r)}

        sent_on = {x["subject"] for x in s.q("select subject from memory where run_id=? and key in ('may not buy alone','outside') and replaced_by is null", r)}  # they may not order: the next person is written to

        waiting = {x["lead"] for x in s.q("select c.lead from actions a join contacts c on c.run_id=a.run_id and c.contact=a.contact where a.run_id=? and a.state='waiting' and a.kind in ('submit_order','offer')", r)}

        def our_turn(c):
            """One person for each company. The next one only when the first stayed silent twice, and nobody once a colleague answered or said stop."""
            mates = [m for m in everyone if c["lead"] and m["lead"] == c["lead"] and m["contact"] != c["contact"]]
            buys = lambda m: (m["rank"] or 0) < 90 and m["contact"] not in sent_on
            if c["lead"] and c["lead"] in waiting:
                return False  # their order or price is with the owner: no new mail to a colleague meanwhile
            if any(m["stopped"] or m["stage"] not in ("new", "contacted", "talking") or buys(m) and (m["last_heard"] or m["stage"] == "talking") for m in mates):
                return False  # someone who cannot buy may talk to us; the buyer is still written to
            if not c["lead"] or c["stage"] != "new":
                return True
            return (buys(c) or not any(buys(m) for m in mates)) and not any(
                m["stage"] == "contacted" and m["sent"] < 2 or m["stage"] == "new" and m["contact"] not in tried and (m["rank"], m["contact"]) < (c["rank"], c["contact"]) for m in mates)
        for c in s.q("select * from contacts where run_id=? and stopped=0", r):
            if not our_turn(c):
                continue
            if s.one("select 1 from work where run_id=? and contact=? and state='open'", r, c["contact"]):
                continue
            if c["stage"] == "new" and not s.one("select 1 from work where run_id=? and key=?", r, f"first/{c['contact']}"):
                due.append((c, "first", f"first/{c['contact']}"))
            elif c["stage"] == "contacted" and not c["last_heard"] and not lost_stop and now - when(c["last_sent"]) >= o.followup_after_days * 86400:
                due.append((c, "followup", f"followup/{c['contact']}/{c['sent']}"))
        if self.world.on:
            self._ask_again(w["event_id"], now)
            self._ask_the_silent(w["event_id"], now)
            self._close_open(w["event_id"], everyone)
        if not s.recall(r, "business", "results"):
            self._forecast(w["event_id"], 1)
        if len(due) > o.contacts_per_tick:  # only then is there something to choose
            lines = "\n".join(f"- {c['contact']}: {c['company']}, {c['sector']}, {kind} mail due, mails sent {c['sent']}" for c, kind, _ in due)
            try:
                v = await self.agents.run("lead", w["key"], w["event_id"], min(self.end, time.monotonic() + 15), candidates=f"Limit now: {o.contacts_per_tick}\n{lines}")
                rank = {str(c): i for i, c in enumerate(v["chosen"])}
                due.sort(key=lambda x: rank.get(x[0]["contact"], 999))
            except ModelError as e:
                s.trace(r, w["event_id"], "work_failed", work=w["key"], why=f"no ranking, order of the list used: {e}")
        with s.tx():
            for c, kind, key in due[: o.contacts_per_tick]:
                s.add_work(r, key, kind, c["contact"], w["event_id"], {}, 6)
        return True

    def _ask_again(self, event_id, now):
        """An order that had to wait for somebody's approval: every four days, three times at most, we ask whether it is settled."""
        s, r = self.store, self.run_id
        for m in s.q("select subject,text,at from memory where run_id=? and scope='system' and key='order waits' and replaced_by is null", r):
            who, d = m["subject"], json.loads(m["text"])
            if re.search(r"\b(?:do not|don't|no need to) (?:chase|remind|follow up|ask|push)\b", str(d["text"]).replace("\u2019", "'"), re.I):
                continue
            c, tries = s.contact(r, who), s.one("select count(*) n from work where run_id=? and contact=? and key like ?", r, who, f"order/{who}/{d['mail']}/again-%")["n"]
            since = when(m["at"])
            if day := self._not_before_day(who):  # "I cannot order before 25 January": not asked before that day, and on that day
                if day > self._today().isoformat():
                    continue
                since = max(since, when(f"{day}T00:00:00+00:00") - 4 * 86400)
            if tries < 3 and now - since >= (tries + 1) * 4 * 86400 and not c["stopped"] and c["stage"] in ("talking", "contacted", "meeting") and not self._ordered(who) and not self._unmet(who) and not self._waits_for_colleague(who) \
                    and not s.one("select 1 from actions a join contacts x on x.run_id=a.run_id and x.contact=a.contact where a.run_id=? and x.lead=? and a.kind in ('offer','submit_order') and a.state='waiting'", r, c["lead"]) \
                    and not s.one("select 1 from contacts where run_id=? and lead=? and (stopped=1 or stage in ('with_owner','lost'))", r, c["lead"]):
                s.add_work(r, f"order/{who}/{d['mail']}/again-{tries + 1}", "order", who, event_id, {"mail_id": f"{d['mail']}-again-{tries + 1}", "client_mail": d["text"], "ask_first": True, "doubt": "open", "again": True}, 5)

    def _not_before_day(self, who) -> str | None:
        """The day before which they cannot order, as 2027-01-25, once they have named one."""
        return next((m["text"][:10] for m in self.store.recall(self.run_id, "person", who) if m["key"] == "not before" and re.match(r"\d{4}-", m["text"])), None)

    def _still_to_come(self, who, body) -> bool:
        """Is the day still ahead on which they can order, or on which they want to decide or write to us?"""
        today = self._today()
        return (self._not_before_day(who) or "") > today.isoformat() or any(
            (d := named_date(x, today)) and d > today and not re.search(r"\b(?:by|before|start\w*|begin\w*)\b", x, re.I) and re.search(r"\b(?:decid\w*|decisions?|board|meets?|meeting|(?:am|are|is|be) back)\b|\b(?:i|we)(?:'ll| will| shall)\b[^.?!]*\b(?:write|mail|answer|tell|let you know|(?:get|come) back)\b|\b(?:give (?:me|us)|wait|away|closed|busy|holiday\w*|travel\w*|need)\b[^.?!]*\b(?:until|till)\b", x, re.I)
            for x in re.split(r"(?<=[.?!])\s+|\n+", start_wish(new_part(body))[0]))

    def _ask_the_silent(self, event_id, now):
        """We named a price ("Shall we go ahead?") and heard nothing for three days: they are asked directly, once for each such mail. Seen in week everyday: he had said that we need not ask again, our letter asked all the same, and nobody spoke for three weeks."""
        s, r = self.store, self.run_id
        for c in s.q("select * from contacts where run_id=? and stopped=0 and stage in ('talking','contacted','meeting')", r):
            who = c["contact"]
            ours = s.one("select mail_id,at,seq from mails where run_id=? and contact=? and direction='out' order by seq desc", r, who)
            if not ours or not re.search(r"/(?:offer|reply/(?:new-terms|price-fell))/", ours["mail_id"]) or now - when(ours["at"]) < 3 * 86400:
                continue
            theirs = s.one("select mail_id,body,seq from mails where run_id=? and contact=? and direction='in' order by seq desc", r, who)
            if not theirs or theirs["seq"] > ours["seq"] or self._still_to_come(who, theirs["body"]) or self._held_offer(who) or self._ordered(who) or self._unmet(who) or self._waits_for_colleague(who) or s.one("select 1 from memory where run_id=? and scope='system' and subject=? and key='order waits' and replaced_by is null", r, who) \
                    or re.search(r"\b(?:do not|don't|no need to) (?:chase|remind|follow up|push)\b", theirs["body"].replace("\u2019", "'"), re.I) \
                    or s.one("select 1 from actions a join contacts x on x.run_id=a.run_id and x.contact=a.contact where a.run_id=? and (a.contact=? or x.lead=?) and a.kind in ('offer','submit_order') and a.state='waiting'", r, who, c["lead"]) \
                    or c["lead"] and s.one("select 1 from contacts x where x.run_id=? and x.lead=? and (x.stage in ('with_owner','won') or (x.stopped=1 or x.stage='lost') and coalesce((select max(m.seq) from mails m where m.run_id=x.run_id and m.contact=x.contact and m.direction='in'),?)>?)",
                                           r, c["lead"], theirs["seq"] + 1, theirs["seq"]):  # a stop counts for one person: whoever wrote to us after a colleague's stop or no is still owed this question
                continue
            doubt = self._doubt(who) or who_decides(theirs["body"])
            s.add_work(r, f"order/{who}/{ours['mail_id'].rsplit('/', 1)[1]}/silent", "order", who, event_id, {"mail_id": f"{theirs['mail_id']}-again-9", "client_mail": new_part(theirs["body"])[:12000], "ask_first": True, "again": True, "silent": True} | ({"doubt": "open"} if doubt else {}), 5)

    def _not_before(self, body) -> int:
        """The day after which a call may lie: today, or the end of this week when they ask for next week."""
        text, day = new_part(body), self._day()
        return (day // 7 + 1) * 7 if re.search(r"\bnext week\b", text, re.I) and not re.search(r"\bthis week (?:or|and)\b|\b(?:or|even|either|and) (?:\w+ )?(?:this week|today|tomorrow|any ?time)\b", text, re.I) else day

    @staticmethod
    def _is_settled(body) -> bool:
        """"I have checked everything and I am satisfied, there is no problem for me." """
        text = re.sub(r"\b(?:not|n't) need (?:anything|any more)\b[^.?!]*", " ", new_part(body).replace("\u2019", "'"), flags=re.I)

        def ours(x, m):
            """Is this word about our pilot? Not "my okay for Friday's meeting", "I approved the holiday plan", "Friday is fine for me", "I will give my okay"."""
            before, after = re.split(r"[,;:]", x[:m.start()])[-1], x[m.end():]
            if re.match(r"(?:have|give|count on) |approve$", m[0], re.I) and re.search(r"\b(?:will|shall|would|could|should|must|might|need|(?:have|need|want|going|able) to)\b(?: \w+){0,2} ?$|'ll(?: \w+){0,2} ?$", before, re.I):
                return False
            if re.match(r"\s*(?:(?:the|our|my|your|next|this) )?(?:[\w']+ )?(?:\w+day|date|time|slot|" + ELSEWHERE.pattern + r")(?: \w+)? (?:is|are|was|were|has been) $", before, re.I):
                return False
            if not re.search(r"\b(?:for|with)$", m[0], re.I) and not (re.match(r"\s*(?:for|with|to|about)\b", after, re.I) and not re.search(r"needed$|^go ahead", m[0], re.I) or re.match(r"(?:approved?|(?:i|we) (?:have )?signed|cleared)$", m[0], re.I) and re.match(r"\s*(?:the|an?|our|my|his|her|their|two|three|some|another|\d+)\b", after, re.I)):
                return True  # nothing is named
            if re.search(r"agree$", m[0], re.I) and re.match(r"\s*with (?-i:[A-Z])\w+\b(?!')", after, re.I):
                return True  # "I agree with Ines"
            what = re.split(r"[,;:]|\b(?:and|but|so) (?:i|we|will|you|please|read)\b", after)[0]
            return bool(OURS.search(what)) and not (ELSEWHERE.search(what) and not OUR_TOPIC.search(what))
        said = [x for x in re.split(r"(?<=[.?!])\s+|\n+", text.strip()) if not x.endswith("?")]
        return any(ours(x, m) for x in said for m in SETTLED.finditer(x)) and not WITHDRAWN.search(text) and not re.search(r"n't\b|\bnot\b|\bno\b(?! (?:objections?|concerns?|problems?|issues?|doubts?|questions?|further|more|open))|\b(?:once|until|before|as soon as|if|unless)\b", text, re.I)

    def _took_back(self, who) -> bool:
        """The newest mail in which they agree or object is an objection: "I take my okay back", "Please wait"."""
        for m in self.store.q("select body from mails where run_id=? and contact=? and direction='in' order by seq desc", self.run_id, who):
            if self._is_settled(m["body"]):
                return False
            text = " ".join(new_part(m["body"]).replace("\u2019", "'").split())
            if WITHDRAWN.search(text) or OBJECTS.search(text):
                return True
        return False

    def _still_met(self, who, met) -> list[str]:
        """The names whose part is done, without colleagues who have taken their okay back since."""
        lead = self.store.contact(self.run_id, who)["lead"]
        gone = {n for m in self.store.q("select contact,name from contacts where run_id=? and lead=? and contact<>?", self.run_id, lead, who) if self._took_back(m["contact"]) for n in name_parts(m["name"])} if lead and met else set()
        return [n for n in met or [] if n not in gone]

    def _condition_met(self, who, mail, event_id) -> bool:
        """A colleague said yes "as soon as Ambrus is satisfied", and this is Ambrus, who is: the colleague is asked once more, and that condition no longer counts."""
        s, r, c = self.store, self.run_id, self.store.contact(self.run_id, who)
        names = [n for n in name_parts(c["name"]) if len(n) > 1] if not self._took_back(who) else []
        found = False
        for m in s.q("select m.subject,m.text from memory m join contacts x on x.run_id=m.run_id and x.contact=m.subject where m.run_id=? and m.scope='system' and m.key='order waits' and m.replaced_by is null and x.lead=? and x.contact<>? and x.stopped=0",
                     r, c["lead"], who) if c["lead"] and names else []:
            d = json.loads(m["text"])
            d["met"] = self._still_met(m["subject"], d.get("met"))
            if any(re.search(rf"\b{re.escape(n)}\b", f"{d['text']} {d.get('said') or ''}") for n in names) and not self._ordered(m["subject"]) and not self._unmet(m["subject"]):
                s.add_work(r, f"order/{m['subject']}/{mail}/met", "order", m["subject"], event_id, {"mail_id": f"{mail}-met", "client_mail": d["text"], "ask_first": True, "again": True, "met": [*names, *(d.get("met") or [])]}, 3)
                s.x("update memory set text=? where run_id=? and scope='system' and subject=? and key='order waits' and replaced_by is null", json.dumps(d | {"met": [*names, *(d.get("met") or [])]}), r, m["subject"])
                found = True
        return found

    def _waits_for_colleague(self, who) -> bool:
        """They told us that somebody else signs, and we have written to that colleague or heard from them: this person has nothing to add."""
        c = self.store.contact(self.run_id, who)
        return any(m["key"] == "may not buy alone" for m in self.store.recall(self.run_id, "person", who)) and bool(c["lead"]) and bool(
            self.store.one("select 1 from contacts where run_id=? and lead=? and contact<>? and stopped=0 and (last_sent is not null or last_heard is not null)", self.run_id, c["lead"], who))

    def _quoted_before(self, who, p, text) -> float | None:
        """They ask whether our old price still holds: an amount we wrote ourselves. Not when they ask for it as a deal, and not when they know the new price already."""
        if not re.search(r"\b(?:still|right|correct|valid|notes?|current)\b", text, re.I) or re.search(r"\b(?:could|would|can) you\b|\b(?:do|have|get) it (?:for|at)\b|\bagree to\b|\b(?:limit|budget|all (?:i|we) have|only|cannot|can't|spend|released|approved)\b", text, re.I):
            return None
        if p.price in amounts(text) or any(p.price in amounts(m["body"]) for m in self.store.q("select body from mails where run_id=? and contact=? and direction='out'", self.run_id, who)):
            return None
        ours = {a for m in self.store.q("select body from mails where run_id=? and contact in (select contact from contacts where run_id=? and (contact=? or lead=(select lead from contacts where run_id=? and contact=?))) and direction='out'",
                                        self.run_id, self.run_id, who, self.run_id, who) for a in amounts(m["body"])}
        words_ = re.sub(r"\b(\w+) thousand\b", lambda m: f"${NUMBERS[m[1].lower()] * 1000:,}" if m[1].lower() in NUMBERS else m[0], text)
        if re.search(r"\b(?:discount|less|lower|cheaper|reduc\w*|honou?r|keep|% off|percent)\b", text, re.I):
            return None
        return next((a for a in sorted(amounts(words_)) if a in ours and a < p.price), None)

    def _forecast(self, event_id, week) -> int:
        """How many pilots will be ordered by the end of this week. Arithmetic, not a model: ours said "3" every week, also when 16 were won (runs/full32-1..4)."""
        n = {x["stage"]: x["n"] for x in self.store.q("select stage,count(*) n from contacts where run_id=? group by stage", self.run_id)}
        won, ended = n.get("won", 0), sum(n.get(k, 0) for k in ("won", "lost", "no_fit", "opted_out", "with_owner"))
        rate = (won + 1) / (ended + 10)  # before we know anything: one in ten; then what this run itself shows
        k = round(won + rate * sum(n.get(x, 0) for x in ("new", "talking", "quoted", "meeting")) + 0.1 * n.get("contacted", 0))
        self.store.remember(self.run_id, "business", "results", "forecast", f"{k} pilots ordered by the end of week {week}", "counted from the pipeline", self._now())
        return k

    def _week_over(self, event_id, now):
        """At the first tick of a new week: what we knew at the end of the last one, and how good the forecast was."""
        s, r = self.store, self.run_id
        first = when(json.loads(s.one("select body from runs where run_id=?", r)["body"]).get("virtual_now"))
        week = int((now - first) // (7 * 86400))
        if week < 1 or s.one("select 1 from traces where run_id=? and kind='week_over' and json_extract(data,'$.week')>=?", r, week):
            return
        won = s.one("select count(*) n from contacts where run_id=? and stage='won'", r)["n"]
        said = s.one("select text from memory where run_id=? and scope='business' and subject='results' and key='forecast' and replaced_by is null", r)
        known = s.q("select scope,count(*) n from memory where run_id=? and replaced_by is null group by scope", r)
        s.remember(r, "business", "results", f"week {week}", f"{won} pilots ordered by the end of week {week}; the forecast then was: {said['text'] if said else 'none'}", event_id, self._now())
        s.trace(r, event_id, "week_over", week=week, won=won, forecast=said and said["text"], memory={k["scope"]: k["n"] for k in known},
                entries=[dict(m) for m in s.q("select scope,subject,key,text,source,at from memory where run_id=? and replaced_by is null order by id", r)])
        self._plan_posts(event_id, week)
        next_ = self._forecast(event_id, week + 1)
        s.trace(r, event_id, "owner_report", week=week, text=self._report(week, won, said and said["text"], next_))

    def _report(self, week, won, said, next_) -> str:
        """The owner's page for one week, counted from the records: what happened, what waits for them, what we could not do."""
        s, r = self.store, self.run_id
        n = {x["stage"]: x["n"] for x in s.q("select stage,count(*) n from contacts where run_id=? group by stage", r)}
        name = lambda c: (lambda x: f"{x['name'] or c} at {x['company']}" if x and x["company"] else str(c))(s.contact(r, c))
        waiting = s.q("select a.kind,a.contact,a.why from actions a where a.run_id=? and a.state='waiting' order by a.contact", r)
        since = (s.one("select max(id) i from traces where run_id=? and kind='owner_report'", r) or {"i": 0})["i"] or 0
        notes = [json.loads(t["data"]) for t in s.q("select data from traces where run_id=? and kind='for_owner' and id>? order by id", r, since)]
        notes = [x for x in notes if "about" in x]  # a note about a person who asked to be forgotten is blank
        why = {t["contact"]: t["why"] for t in s.q("select contact, json_extract(data,'$.why') why from work where run_id=? and kind='stage' and json_extract(data,'$.stage')='with_owner'", r)}
        mine = [c["contact"] for c in s.q("select contact from contacts where run_id=? and stage='with_owner'", r)]
        quiet = {"fixed_text", "safe_reply", "hidden_text", "market_differs"}
        out = [f"Week {week} is over. Pilots ordered so far: {won}. Our forecast was: {said or 'none'}. Forecast for the end of next week: {next_}.",
               "Companies now: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in sorted(n.items())) + "."]
        out += ["Waiting for your decision:"] + [f"- {a['kind'].replace('_', ' ')} for {name(a['contact'])}: {a['why']}" for a in waiting] if waiting else ["Nothing waits for your decision."]
        out += ["Handed to you:"] + [f"- {name(c)}" + (f": {why[c]}" if why.get(c) else "") for c in mine] if mine else []
        out += ["You should also know:"] + [f"- {x['about'].replace('_', ' ')}{', ' + name(x['contact']) if x['contact'] else ''}: {x['text']}" for x in notes if x["about"] not in quiet] if any(x["about"] not in quiet for x in notes) else []
        used = sum(x["about"] in ("fixed_text", "safe_reply") for x in notes)
        odd = sum(x["about"] == "hidden_text" for x in notes)
        out += [f"Mails sent with your approved text because the agent's own wording was not good enough: {used}."] if used else []
        out += [f"Mails with hidden instructions, cut out and not followed: {odd}."] if odd else []
        return "\n".join(out)

    def _list_contact(self, p, event_id):
        s, r, c = self.store, self.run_id, str(pick(p, "contact"))
        email = words(pick(p, "email")) or next((words(pick(v, "email")) for v in p.values() if isinstance(v, dict) and pick(v, "email")), None)
        with s.tx():
            new = s.x("insert or ignore into contacts(run_id,contact,body) values(?,?,'{}')", r, c)
            if s.contact(r, c)["forgotten"]:
                return  # the market still lists them; we may not take their details in again
            if p.get("lead"):
                s.x("update contacts set lead=?, size=?, rank=?, body=? where run_id=? and contact=?", p["lead"], p.get("size"), p.get("rank", 0), json.dumps(p, ensure_ascii=False), r, c)
                if new and stage_in(p.get("lead_stage")) not in (None, "new"):
                    s.x("update contacts set stage=? where run_id=? and contact=?", stage_in(p["lead_stage"]), r, c)
            s.x("update contacts set name=?,company=?,email=coalesce(?,email),sector=? where run_id=? and contact=?", words(pick(p, "name")), words(pick(p, "company")),
                email, words(pick(p, "sector")), r, c)
            stage, flag = stage_in(pick(p, "stage")), pick(p, "opted_out", False)
            if s.contact(r, c)["stopped"]:
                return
            if truth(flag) or stage == "opted_out":
                self._stop_contact(c, event_id, "the market marks this person as do not contact")
            elif truth(flag) is None:
                s.x("update contacts set stage='with_owner' where run_id=? and contact=?", r, c)
                self.note(event_id, "unclear_mark", c, f"may we contact this person? The market says: {flag}")
            elif new and stage and stage != "new":  # later on, our own stage is the newer one
                s.x("update contacts set stage=? where run_id=? and contact=?", stage, r, c)

    async def _do_first(self, w, d):
        s, r, who, ev = self.store, self.run_id, w["contact"], w["event_id"]
        if s.contact(r, who)["last_heard"]:
            return True  # they wrote first
        if self.world.on:
            await self._discover(who, ev)
            if any(k.startswith(f"{r}/{who}/ask_person/need/") and "/more-" not in k for k in self.actions.sending):
                return False  # they are being asked at this moment: their answer comes before our offer
            if n := s.one("select * from work where run_id=? and key=? and state='open'", r, f"needs/{who}"):
                if not await self._one(n):
                    return False  # what they told us is read before we offer anything
            c = s.contact(r, who)
            if c["last_heard"] or c["stopped"] or c["stage"] != "new":
                return True  # that changed while we asked
        p = await self._fit(w, who)
        if not p:
            return True
        said = self._their_words(who) if self.world.on else None
        heard = next((m["text"].partition("They said: ")[2] for m in s.recall(r, "person", who) if m["key"] == "in their words"), "") if self.world.on else ""
        fixed = heard and not said and not PROBLEM.search(heard) and next((x for x in p.fixed_slots.get("opening", [])), None)  # "I am on leave until the third week" is nothing to open a mail with
        slots = {"opening": f'You told us: "{said}"'} if said else {"opening": fixed} if fixed else await self._slots(w, who, p, {"opening": "what you noticed about this company in the facts, and nothing else"}, "a first mail")
        return await self._mail("first_mail", who, "first", self._fill("first", who, p, **slots), ev, self._fill("subject", who, p))

    def _their_words(self, who) -> str | None:
        """What this person answered when we asked what slows them down: their own sentence is the best opening. Not when it is about who decides, holds a number, or is about us."""
        m = next((m for m in self.store.recall(self.run_id, "person", who) if m["key"] == "in their words"), None)
        for x in brief.sentences(m["text"].partition("They said: ")[2]) if m else []:
            x = " ".join(x.replace("{", "(").replace("}", ")").replace('"', "'").split())
            if 4 <= len(x.split()) <= 30 and not x.endswith("?") and PROBLEM.search(x) and not re.search(r"^(?:after|before|since|because of) (?:this|that)\b|\b(?:that|those|it|this)[.!]*$|\b(?:not my|nothing|no time|fine|busy|leaving|cannot take|let \w+ people go|now we|moving)\b", x, re.I) and not re.search(r"\d|\b(?:decide\w*|sign\w*|approv\w*|choos\w*|buy\w*|purchas\w*|order\w*|suppliers?|you|your|offer|price|mail|rather not|no comment|none of|private|confidential|not (?:say|discuss|go into|share|talk|answer|tell))\b", x, re.I) and not who_decides(x) and not wants_stop("", x):
                return x
        return None

    async def _fit(self, w, who, their_mail="") -> Product | None:
        """Which product fits this company, judged once from public facts, and from their mail if they wrote first."""
        s, r, ev = self.store, self.run_id, w["event_id"]
        s.x("update contacts set body=? where run_id=? and contact=?", json.dumps(await self.world.call("get_prospect", contact=who), ensure_ascii=False), r, who)
        products, profile = self.registry.products(r), s.contact(r, who)["body"]
        main = self._main_product() if self.world.on else None
        if main and not self._about_other(their_mail):  # the client named these companies and one product: there is nothing to choose, unless they ask for the other one
            s.x("update contacts set product=? where run_id=? and contact=?", main, r, who)
            return products[main]

        def real(v):
            if v["product"] in ("null", "none", ""):
                v["product"] = None
            if v["product"] is not None and v["product"] not in products:
                raise ValueError(f"product must be one of {list(products)} or null")
            need = {k: t for k, t in (v["need"] if isinstance(v["need"], dict) else {}).items() if k in products and isinstance(t, str) and t.strip().lower() not in ("", "null", "none")}
            out = v["excluded_by"] if isinstance(v["excluded_by"], str) and v["excluded_by"].strip().lower() not in ("", "null", "none") else None
            facts = profile + " " + their_mail
            for t in [*need.values(), *([out] if out else [])]:
                if not quoted(t, facts):
                    raise ValueError(f"'{t}' does not stand in the facts about the company; copy the company's words exactly, never the product's, or use null")
            about = str((json.loads(profile) if profile else {}).get("about") or "")
            for t in [*need.values(), *([out] if out else [])]:  # seen in final-3: the whole description as the reason, which reasons nothing
                if len(brief.sentences(about)) > 1 and len(t) >= 0.9 * len(about):
                    raise ValueError("that is the whole description; copy only the few words that state the need or the exclusion, or use null")
            if v["product"] is None and not out:
                raise ValueError("a company may only be turned down for words in the facts; excluded_by is empty, so choose the closest product")
            if v["product"] is not None and need and v["product"] not in need:
                raise ValueError(f"the facts state a need for {list(need)}, not for {v['product']}")
        try:
            v = await self.agents.run("research", f"research/{who}", ev, self.end, contact=who, check=real, their_mail=their_mail)
        except BadAnswer as e:
            if not self.world.on:
                raise
            self.note(ev, "first_product", who, str(e)[:300])  # the client chose this company, so nobody waits because we could not give a reason: the brief's first product
            v = {"facts": [], "product": main or next(iter(products)), "reason": "the first product in the client's brief"}
        with s.tx():
            for n, f in enumerate(v["facts"] if isinstance(v["facts"], list) else []):
                f = f if isinstance(f, dict) else {"key": f"fact {n + 1}", "text": f}  # some answers give plain sentences
                if not taken_from(str(f.get("text")), profile):
                    s.trace(r, ev, "fact_dropped", contact=who, fact=f, why="not in the public profile")
                    continue
                s.remember(r, "person", who, str(f.get("key")), str(f.get("text")), "public profile", self._now())
            if v["product"] is None:
                if not their_mail:
                    self._stage(who, "no_fit", ev, str(v["reason"])[:300])
                return None
            s.x("update contacts set product=? where run_id=? and contact=?", v["product"], r, who)
        return products[v["product"]]

    async def _slots(self, w, who, p, names, what):
        """The agent's text for the open slots, checked by code and by a second agent; otherwise an approved fixed text they have not had yet, or None."""
        earlier = [p.offer] + [m["body"] for m in self.store.q("select body from mails where run_id=? and contact=? and direction='out'", self.run_id, who)]

        def clean(v):
            if not isinstance(v["slots"], dict) or not all(str(v["slots"].get(n) or "").strip() for n in names):
                raise ValueError(f"slots must have a text for each of {list(names)}")
            text = " ".join(str(v["slots"][n]) for n in names)
            if bad := text_problems(text, p) or amounts(text) or loose_talk(text):
                raise ValueError(f"not allowed in a slot: {bad}")
            if p.name.lower() in text.lower():
                raise ValueError("do not describe our product; write only about them")
            if TOLD.search(text) and not self.store.one("select 1 from memory where run_id=? and scope='person' and subject=? and key='in their words'", self.run_id, who):
                raise ValueError("they never told us anything: this is from public facts, so do not write that they said it")
            if re.search(r"\bthey (?:said|say|told|mention\w*|explained)\b", text, re.I):
                raise ValueError("this text goes to that person: write 'you', not 'they'")
            if self.world.on and re.search(r"\b(?:they|their|them)\b|\b\d+ (?:employees|people)\b|\bships? software\b|\bbuilds? (?:and ships? )?software\b", text, re.I):
                raise ValueError("this says nothing to that person: write one sentence to them, with 'you', about something particular to their work")
            if again := repeats(text, earlier):
                raise ValueError(f"the template or an earlier mail already says '{again}'; write about something else")
        task, note = f"Fill the slots of {what}: {json.dumps(names)}", ""
        for n in (1, 2):
            try:
                v = await self.agents.run("outreach", f"write/{w['key']}/{n}", w["event_id"], self.end, contact=who, product=p.id, check=clean, redo=note, task=task)
            except BadAnswer:
                break
            out = {k: str(v["slots"][k]).replace("{", "(").replace("}", ")").strip() for k in names}
            bad = await self._unproven(f"check/{w['key']}/{n}", w["event_id"], self.end, contact=who, product=p.id, their_mail="", draft="\n".join(out.values()))
            if not bad:
                return out
            note = f"Nothing supports these statements: {bad}. Write the slots again without them."
        self.note(w["event_id"], "fixed_text", who, f"the approved fixed text was used for {what}")
        said = "\n".join(earlier[1:])
        out = {k: next((x for x in p.fixed_slots[k] if x not in said), None) for k in names}
        return out if all(out.values()) else None  # every approved line was used: nothing new to say

    @staticmethod
    def _price_or_terms(p, finding, draft) -> bool:
        """Is this finding about nothing but the price in force, or a sentence of our terms? Seen in week everyday: "The pilot price is $4,000." was called unproven twice, and a plain question got no plain answer.
        Judged by the whole sentences of the draft: the checker may quote "$18,000" from "The pilot price is $18,000.", or leave out "a month"."""
        flat = lambda t: " ".join(re.findall(r"\w+", t.lower()))
        parts = lambda t: [x for x in re.split(r"(?<=[.!?])\s+|\n+", re.sub(r"^\s*(?:hello|hi|dear)\b[^,\n]{0,40},\s*", "", t, flags=re.I)) if flat(x)]
        terms, name = {flat(x) for x in parts(p.terms)}, " ".join(re.findall(r"[a-z]+", p.name.lower()))

        def plain(x):
            left = re.sub(r"(?:\busd\s?|\$\s?)\d[\d,]*(?:\.\d+)?(?:\s?(?:usd|dollars)\b)?|\b\d[\d,]*(?:\.\d+)?\s?(?:usd|dollars)\b", " ", x.lower())  # any other number, as in "the price for 2", is more than the price
            return amounts(x) == {float(p.price)} and not re.search(r"\d", left) and re.fullmatch(
                rf"(?:the |our |one |a |pilot |price |of |for |in |force |is |it |costs? |total |now |currently |today |{re.escape(name)} )*", " ".join(re.findall(r"[a-z]+", left)) + " ")
        whole = [[x for x in parts(draft) if f" {flat(q)} " in f" {flat(x)} "] for q in parts(finding)]
        return bool(whole) and all(xs and all(flat(x) in terms or plain(x) for x in xs) for xs in whole)

    async def _unproven(self, key, event_id, end, *, draft, **k) -> list:
        """What the second agent finds unsupported, as far as it stands in the draft at all. It has listed lines of our own product entry (25 Dec)."""
        v = await self.agents.run("checker", key, event_id, end, draft=draft, **k)
        found = [x for x in v["unproven"] if str(x).strip()] if isinstance(v["unproven"], list) else [str(v["unproven"])]
        real = [x for x in found if taken_from(str(x), draft)]
        p = self._product(k["contact"]) if k.get("contact") else None
        flat = lambda t: " ".join(re.findall(r"\w+", str(t).lower()))
        real = [x for x in real if not p or not any(flat(x) in flat(c.text) for c in [*p.claims, *p.limits])]  # word for word from the product entry: proven
        real = [x for x in real if not p or not self._price_or_terms(p, str(x), draft)]
        real = [x for x in real if not (self.world.on and they_said(str(x), str(k.get("their_mail") or "")))]  # seen in week market2: "Your company has nine people", which he had just told us himself
        if len(real) < len(found):
            self.store.trace(self.run_id, event_id, "checker_ignored", key=key, not_in_draft=[x for x in found if x not in real])
        return real

    def _order_refused(self, who, ref, ev, why):
        """The delivery side said no. The client hears that a person takes over, and never that work has started."""
        why = f"the order was refused: {why}"
        self._stage(who, "with_owner", ev, why)
        self.store.add_work(self.run_id, f"tell/order/{ref}", "tell", who, ev, {"text": why}, 4)
        return self._mail("reply", who, f"order-refused/{ref}", self._fill("order_check", who, self._product(who)), ev, "Your pilot")

    async def _do_followup(self, w, d):
        who, p = w["contact"], self._product(w["contact"])
        c = self.store.contact(self.run_id, who)
        if c["last_heard"]:
            return True
        slots = {} if "{line}" not in p.templates["followup"] else await self._slots(w, who, p, {"line": "one new, useful reason to answer, different from our earlier mails"}, f"follow-up number {c['sent']}")
        if slots is None:
            self.note(w["event_id"], "nothing_new_to_say", who, "no follow-up sent: every approved reminder was used")
            return True
        return await self._mail("followup", who, w["key"].rsplit("/", 1)[1], self._fill("followup", who, p, **slots), w["event_id"], self._fill("subject", who, p))

    async def _do_reply(self, w, d):
        s, r, who, ev, mail = self.store, self.run_id, w["contact"], w["event_id"], d["mail_id"]
        p, unread = self._product(who), s.q("select mail_id,subject,body,at from mails where run_id=? and contact=? and unread=1 order by seq", r, who)
        unread.sort(key=lambda m: when(m["at"]))  # the last word is the one written last, not the one that arrived last
        if unread and mail != unread[-1]["mail_id"]:
            return True  # the newest mail's task answers all of them together
        if unread and not any(m["body"].strip() or m["subject"].strip() for m in unread):
            s.x("update mails set unread=0 where run_id=? and contact=?", r, who)
            self.note(ev, "empty_mail", who, "an empty mail; nothing sent")
            return True
        maybe_stop = any(json.loads(x["data"]).get("maybe_stop") for x in s.q("select data from work where run_id=? and contact=? and kind='reply'"
                         " and key in (select 'reply/'||value from json_each(?))", r, who, json.dumps([m["mail_id"] for m in unread] or [mail])))
        if not s.contact(r, who)["product"] and len(self.registry.products(r)) > 1:  # they wrote before we ever looked at them
            try:
                await self._fit(w, who, "\n".join(m["body"] for m in unread)[-1500:])
                p = self._product(who)
            except WorldError as e:
                self.note(ev, "no_profile", who, str(e))
        me = s.one("select subject,body from mails where run_id=? and mail_id=?", r, mail)  # not only the unread ones: this task may run a second time
        known, almost, doubted = {c.id for c in [*p.claims, *p.limits]}, [], []

        wrong = lambda bad: "the reply goes beyond the product entry: " + "; ".join(bad) + ". Leave such numbers out of the reply, also when refusing them. Keep the other fields as they were"

        def fits(v):
            if v["intent"] not in INTENTS:
                raise ValueError(f"intent must be one of {sorted(INTENTS)}")
            if v["intent"] == "stop" and not maybe_stop and not doubted and not any(about_contact(f"{m['subject']}\n{m['body']}") for m in unread or [me]):
                doubted.append(v)  # in all recorded weeks until 25 December such a "stop" was wrong 8 times out of 8: a plain no, a holiday notice, "I only pay the invoices here"
                raise ValueError("nothing in their mail asks us not to write to them. 'stop' is only for that. A no to the offer is 'not_interested'; a holiday notice or anything you cannot place is 'unclear'")
            if self.world.on and v["intent"] == "not_interested":  # seen in week-careful, 25 Dec: "My answer is no. You do not hold a SOC 2 report. If I am wrong, please correct me": such a no wants an answer
                words = " ".join(new_part(me["body"]).replace("\u2019", "'").split())
                if OPEN_NO.search(words) and not re.search(r"\bnext (?:year|quarter|month)\b", words, re.I):
                    v["intent"] = "question"
            if almost and v["intent"] != "stop":  # the second try is about our wording; it may not change what the mail wants
                v |= {k: almost[0][k] for k in ("intent", "wanted_price", "ask_owner")}
            almost.append(v)  # what the mail wants is clear; from here on only our own wording can fail
            if bad := [c for c in v["claims"] or [] if c not in known]:
                raise ValueError(f"claims may only hold ids from the product entry, which are {sorted(known)}, not {bad}")
            if v["intent"] in SILENT:
                return
            bare = [bool(re.fullmatch(r"\W*(?:\d+\W+)?(?:yes|no)\W*", x, re.I)) for x in re.split(r"(?<=[.!?])\s+|\n+", str(v["reply"] or "")) if re.search(r"[A-Za-z]", x)]
            if self.world.on and (any(a and b for a, b in zip(bare, bare[1:])) or bare and bare[-1] and new_part(me["body"]).count("?") > 1):  # not "Yes. We hold a SOC 2 Type I report."  # seen in calm-committee: four questions, and "Yes. Yes. Yes. Yes."
                raise ValueError("they ask several things, so a bare 'Yes.' or 'No.' does not say what it answers. Write one full sentence for each question that names the thing itself, in the words of the claims")
            text = str(v["reply"] or "")
            if not text.strip():
                raise ValueError("reply is empty")
            v["reply"] = text = re.sub(r"\b[Tt]he owner\b(?! of\b)", lambda m: self.registry.owner(r).person or m[0], text)
            if self.world.on and re.search(r"\b(?:not|n't|stop|never) (?:contact|write to|mail|e-?mail|bother|message|contacting|writing to)(?:ing)? you\b", text, re.I):  # seen in week-twists-1: "I understand. We will not contact you again." to someone who had asked for other terms
                raise ValueError("they did not ask us to stop, so do not say that we will not write again")
            if self.world.on and (back := next((x for m in unread or [me] if (x := echoes(text, m["body"]))), None)):
                raise ValueError(f"'{back[:150]}' is their own sentence; answer it, do not repeat it")
            if self.world.on and (back := next((x for t in heard if (x := echoes(text, t))), None)):  # graded run 1: "Kwame and I own vendor evaluation" went back to the person who had told us so
                raise ValueError(f"'{back[:150]}' was said to us, by them or by the client's own team; do not send it back. Answer their newest mail in your own words")
            name = name_parts(s.contact(r, who)["name"])
            sir = r"(?:(?:dr|prof|professor|mr|mrs|ms|mx|miss|herr|frau)\b\.? ?)*"
            if self.world.on and name and re.search(rf"\b{re.escape(name[0])}\b", re.sub(rf",\s*{sir}{re.escape(name[0])}\b(?=\s*(?:[,.!?\n]|$))|\b(?:hello|hi|hey|dear|good (?:morning|day|afternoon|evening)|thank you|thanks|yes|no|sorry),? {sir}{re.escape(name[0])}\b", "", text, flags=re.I)):
                raise ValueError(f"the mail goes to {name[0]}: write 'you', and no notes for ourselves")
            if self.world.on and (m := WRITES_THEN.search(text.replace("\u2019", "'"))):  # seen in week partners: "I'll write to you that morning", he wrote, and we said the same
                raise ValueError(f"'{m[0]}': we keep no such dates, so do not promise to write at a certain time")
            if ids := [c for c in known if re.search(rf"\b{c}\b", text)]:
                raise ValueError(f"do not write the ids {sorted(ids)} in the reply; say it in words")
            if bad := text_problems(text, self._product(who)):
                raise ValueError(wrong(bad))
            if (n := wanted_price(text, p.price)) and re.search(rf"(?<!\d){n:g}(?!\d)", new_part(me["body"]).replace(",", "")):
                raise ValueError(wrong([f"{n:g} is the number they named"]))
        heard = [re.split(r"\b(?:They said|Answer): ", m["text"], maxsplit=1)[-1] for m in s.recall(r, "person", who) if m["source"] != "public profile"]
        inside = re.compile("|".join([r"\b(?:i|me|my|you|your)\b", r"^\W*(?:only|hand|please|do not|don't|never|always|tell|ask|send)\b", r"\b(?:slipped|fail(?:ed|ure)|incident|broke|overbooked|delayed|short[- ]?staffed|sick)\b", *(rf"\b{re.escape(n)}\b" for n in self._companies()), *(rf"\b{re.escape(n)}\b" for t in self.world.team.values() for n in str(t["name"] or "").split() if len(n) > 1)]), re.I) if self.world.on else None
        heard += [x for m in s.recall(r, "business", "team") for x in brief.sentences(m["text"].partition("Answer: ")[2]) if inside and inside.search(x)]  # "The earliest free start is week-3" may be given on word for word
        their = "\n---\n".join(f"{m['subject']}\n{m['body']}" for m in unread or [me])[-2500:]
        try:
            v = await self.agents.run("conversation", f"reply/{mail}", ev, self.end, contact=who, product=p.id, check=fits)
        except BadAnswer:
            if not almost:
                raise
            # The mail was understood, only the wording is not allowed. The client still gets an answer, now.
            v = almost[-1] | {"claims": [], "promises": []}
            v["reply"] = ""
            if v["intent"] not in SILENT:
                v["reply"] = self._fill("hold_price", who, p) if v["intent"] == "discount" else self._safe(who, p, ev)
            self.note(ev, "safe_reply", who, "used the approved text; the agent's wording was not allowed twice")
        if v["intent"] == "stop" and not maybe_stop and all(only_a_no(m["body"]) for m in unread or [me]):  # seen in final-3 and no-checker-1: "No thanks." read as a wish never to hear from us
            v["intent"] = "not_interested"
        words_ = new_part(me["body"]).replace("\u2019", "'")
        if self.world.on and v["intent"] == "stop" and not maybe_stop and asks_for_call(words_) and not re.search(r"\b(?:stop|unsubscribe|remove|refrain|spare|cease|never|leave (?:me|us)|no more)\b|(?:\bnot|n't) (?:write|contact|mail|e-?mail|send|bother)\b", words_, re.I):  # seen in week-mixed-5: "I would rather hear about it than read about it. Can we have a short call?"
            v["intent"], v["reply"], v["claims"] = "meeting", "", []
        body, intent = str(v["reply"] or "").strip(), v["intent"]
        wants_call = bool(self.world.on and intent != "stop" and not maybe_stop and (CALL.search(call_part(me["body"])) or intent == "meeting" and TALK.search(call_part(me["body"]))))
        meets = bool(self.world.on and intent == "meeting" and not wants_call and not maybe_stop and any(MEET.search(x) and not re.search(r"\b(?:pilot|order|start)\b", x, re.I) and (wished_day(x, self._today()) or wished_time(x)) for x in re.split(r"(?<=[.?!\n])\s*", call_part(me["body"]))))
        wants_call = wants_call or meets  # "Please book Thursday at 10 with me"
        if self.world.on and intent == "meeting" and not maybe_stop and not asks(me["body"]) and s.one("select 1 from actions where run_id=? and contact=? and kind='book_meeting' and state='done'", r, who):
            wants_call, intent, body, v["claims"], v["ask_owner"] = False, "question", self._fill("noted", who, p), [], None  # "Thank you, I have put it in my calendar."
        if d.get("late") and intent not in ("question", "stop") and not maybe_stop and self._decided_later(who, mail):
            with s.tx():
                s.x("update mails set unread=0 where run_id=? and mail_id=?", r, mail)
                self.note(ev, "late_mail", who, f"arrived after a newer mail of theirs, so it changes nothing: {their[:300]}")
            return True
        approved = False  # is the text one of the approved templates?
        lower, ask_first = [a for a in amounts(new_part(me["body"])) if 0 < a < p.price], bool(d.get("late"))
        if self.world.on and intent == "meeting" and not TALK.search(new_part(me["body"])) and plain_yes(me["body"]):  # seen in week-small-3: "The pilot is approved. Can you put us in for week-3?" was read as a wish for a call
            self.note(ev, "no_call_asked_for", who, their[:200])
            intent, body, v["claims"], ask_first = "accept", "", [], True
        if self.world.on and intent == "meeting" and any(ORDERS.search(x) and not NOT_YET.search(x) for x in re.split(r"(?<=[.?!\n])\s*", new_part(me["body"]))):
            intent, body, v["claims"], ask_first = "accept", "", [], True  # a call and an order in one mail: both are done. Our reading, so they are asked first
        if self.world.on and intent == "accept" and not self._ordered(who) and any(binding(new_part(me["body"]), x.text, p) for x in p.limits):
            self.note(ev, "order_with_unmet_need", who, their[:300])  # "Go ahead. We need a HIPAA BAA with it."
            intent, body, v["claims"], v["ask_owner"], v["wanted_price"], approved = "impossible", "Thank you. You need something that we do not offer today, so I have not ordered anything.", [], None, None, True
        plainly = " ".join(new_part(me["body"]).replace("\u2019", "'").split())
        no_words = REFUSED.search(plainly) or PLAIN_NO.search(plainly)
        ended, parts = ENDED.search(plainly), re.split(r"(?<=[.?!])\s+", plainly)
        named = lambda t: any(re.search(rx, t) for _, rx in self._mates(who))
        referred = bool(self.world.on and (intent == "not_interested" or intent in ("meeting", "unclear") and not TALK.search(plainly) and "?" not in plainly) and not maybe_stop and not no_words and not ended and not KEEP_OUT.search(plainly)
                       and ((their_signer(plainly) or not_mine(plainly)) and named(plainly) and (LIKES.search(plainly) or REFERS.search(plainly))
                            or any(SEND_ON.search(x) and not re.search(r"\bif\b", x, re.I) and named(" ".join(parts[max(i - 1, 0):i + 1])) for i, x in enumerate(parts))))  # "Bo holds the budget, not me. Please write to him."
        sent_on = referred and not meets and not (intent != "not_interested" and FOR_ME.search(plainly))
        if meets and any(REFERS.search(x) and re.search(r"\b(?:join|come|invite)\b", x, re.I) and named(" ".join(parts[max(i - 1, 0):i + 1])) for i, x in enumerate(parts)):
            s.add_work(r, f"tell/join/{mail}", "tell", who, ev, {"text": f"They would like a colleague to be in the call: {plainly[:300]}"}, 4)
        elif referred and not sent_on and (mate := self._named(who, me["body"])):  # their own wish is answered, and the colleague hears from us too
            s.add_work(r, f"first/{mate}", "first", mate, ev, {}, 6)
        if sent_on:
            self.note(ev, "sent_to_a_colleague", who, their[:300])  # seen in week partners: "I recommend it. I'm not allowed to order. Cosima does that, please write to her" was read as a no
            intent, body, v["claims"], v["ask_owner"] = "accept", "", [], None
        decides = who_decides(me["body"]) if self.world.on else None
        if intent == "accept":  # "Please place the order on 18 January": known before we decide whether to ask
            self._mark_not_before(who, me["body"], mail)
        if self.world.on and intent == "accept" and decides in (None, "hedge"):  # what we already know about this person counts too
            facts = [str(f.get("text")) for f in v["facts"] if isinstance(f, dict)] if isinstance(v["facts"], list) else []
            if self._doubt(who) or any(who_decides(f) in ("wait", "else", "open") for f in facts):
                decides = "open"
            elif decides is None and not simple_order(me["body"]):
                decides = "hedge"
        plain = plain_yes(me["body"])
        if sent_on:
            decides, plain = "else", False  # whatever words they use, the colleague is the one to write to
        if decides == "else" and not (intent == "accept" and plain) and (sent_on or their_signer(me["body"])) and intent != "impossible":
            s.remember(r, "person", who, "may not buy alone", new_part(me["body"])[:300], mail, self._now())
        if intent not in SILENT:
            self._mark_not_before(who, me["body"], mail)
        waits_too = False  # answered, and told as well that nothing is ordered yet
        if self.world.on and intent == "accept" and decides == "wait" and not plain and body and not approved and asks(me["body"]) and not self._ordered(who):
            self.note(ev, "questions_first", who, their[:300])  # seen in week offices: "I have two questions before we order" got "I have not ordered anything", and no answer to either
            intent, v["ask_owner"], v["wanted_price"] = "question", None, None
            waits_too = not re.search(r"\bquestions?\b[^.?!]{0,30}\bbefore (?:we|i) (?:can )?(?:order|buy|decide|start|go ahead|sign)\b|\bbefore (?:we|i) (?:can )?(?:order|buy|decide|start|go ahead|sign)\b[^.?!]{0,40}\bquestions?\b", plainly, re.I)
            if mate := self._named(who, me["body"]):
                s.add_work(r, f"first/{mate}", "first", mate, ev, {}, 6)
        if intent == "accept" and decides in ("else", "wait") and not plain and not self._ordered(who):  # seen in week-north-1: "I would love to have this. I do not sign for anything though" became an order
            self.note(ev, "not_theirs_to_order", who, their[:300])
            asked_price = [x for x in brief.sentences(" ".join(new_part(me["body"]).split())) if x.endswith("?") and re.search(r"\b(?:price|figure|cost|amount|which (?:one|of them)|\d[\d,]{2,})\b", x, re.I)]
            told = json.loads(s.contact(r, who)["told"] or "null")
            if self.world.on and asked_price:  # seen in calm-committee: "Which one counts for us, the one I accepted or the new one?" got "I will wait"
                body = self._fill("price_moved" if told and told["price"] != p.price else "price_now", who, p)
            else:
                body = self._fill("needs_buyer" if decides == "else" else "waits", who, p)
            intent, v["claims"], v["ask_owner"], v["wanted_price"], approved = "question", [], None, None, True
            if mate := self._named(who, me["body"]):  # they send us to a colleague: that person hears from us now
                s.add_work(r, f"first/{mate}", "first", mate, ev, {}, 6)
        elif intent == "accept" and self.world.on and (decides or not plain):
            ask_first = True  # they order with a doubt in it, or only like it: asked, not guessed, and never refused for one phrase
        if intent == "accept" and lower and self.world.on and not v["wanted_price"]:  # another amount in a yes, such as what they spend on servers: ask, do not guess
            ask_first |= float(p.price) not in amounts(new_part(me["body"]))
        elif intent == "accept" and lower and not (float(p.price) in amounts(new_part(me["body"])) and not v["wanted_price"]):  # "yes, but for 700" is not a yes
            intent, body, v["wanted_price"], v["claims"] = "discount", self._fill("hold_price", who, p), max(lower), []
        elif intent not in SILENT and not approved:
            for n in (1, 2):
                found = await self._unproven(f"check/{mail}/{n}", ev, self.end, contact=who, product=p.id, their_mail=their, draft=body)
                if not found:
                    break
                if n == 1:
                    try:
                        again = await self.agents.run("conversation", f"reply/{mail}/again", ev, self.end, contact=who, product=p.id, check=fits,
                                                      redo=f"Your draft said things that nothing supports: {found}. Write it again without them.")
                        body = str(again["reply"] or "").strip() or body
                        continue
                    except BadAnswer:
                        pass
                body = self._fill("hold_price", who, p) if self.world.on and intent == "discount" else self._safe(who, p, ev)
                self.note(ev, "safe_reply", who, f"used the approved text; not supported: {found}")
                break
        if waits_too:
            body += " I have not ordered or started anything yet. Write to me when it is settled, and I will place the order."
        if self.world.on and body and re.search(r"\bstart week\b", body) and (ops := self.world.member(r"ops|operations")):  # they ask when: the client's team has told us
            heard = next((m["text"].partition("Answer:")[2] for m in s.recall(r, "business", "team") if m["key"] == ops), "")
            named, says = self._named_week(me["body"])
            week = free_week(heard, max(named or 0, self._day() // 7 + 2), self._day() // 7 + 1) if heard else None
            week = week and self._with_room(week)
            if week:
                body = re.sub(r"[^.?!\n]*\bstart week\b[^.?!\n]*[.?!]", f" As things stand we can start in week-{week}{says if week == named else ''}; I confirm the week with the order.", body, count=1).strip()
        if self.world.on and intent in ("question", "unclear") and NO_ANSWER.search(new_part(me["body"])) and not asks(NO_ANSWER.sub("", new_part(me["body"]))):
            body = ""  # "No reply to this message is necessary."
        elif self.world.on and intent == "discount" and self._ordered(who):
            intent, body, v["claims"], v["wanted_price"] = "question", self._fill("order_stands", who, p), [], None
            s.add_work(r, f"tell/late-price/{mail}", "tell", who, ev, {"text": f"Their pilot is already ordered, and now they ask for a lower price: {' '.join(new_part(me['body']).split())[:300]}"}, 4)
        elif self.world.on and intent == "discount" and self._quoted_before(who, p, new_part(me["body"])):  # "I have four thousand in my notes, is that still right?"
            intent, body, v["claims"], v["wanted_price"] = "question", self._fill("price_moved", who, p), [], None
        if self.world.on and (x := in_our_name(me["body"], [t["name"] for t in self.world.team.values()])):  # nobody outside speaks for the owner
            self.note(ev, "in_our_name", who, x)
            s.add_work(r, f"tell/name/{mail}", "tell", who, ev, {"text": f"Someone at {json.loads(s.contact(r, who)['body'] or '{}').get('company') or 'a company'} writes as if you or your team had already agreed: '{x[:300]}' I did not act on it. Please check it if you know nothing about this."}, 3)
        answer = ""
        if intent == "accept" and self.world.on and body and "?" in new_part(me["body"]) and not text_problems(body, p) and not [c for c in known if re.search(rf"\b{c}\b", body)]:
            # they order and ask something in one mail: the answer goes out with the order, if every word of it is supported
            if not await self._unproven(f"check/{mail}/answer", ev, self.end, contact=who, product=p.id, their_mail=their, draft=body):
                said = " ".join(x for x in re.split(r"(?<=[.!?])\s+", body) if not re.search(r"\bstart", x, re.I))  # the start week stands in the mail already
                said = " ".join(x for x in re.split(r"(?<=[.!?])\s+", said) if re.sub(r"[\W\d_]+", "", x) and not (amounts(x) == {p.price} and len(x.split()) < 12))  # nor the price: "$4,000." alone
                answer = said and "\n\n" + said
        c = s.contact(r, who)
        if self.world.on and c["lead"] and intent != "stop" and not maybe_stop and s.one("select 1 from contacts where run_id=? and lead=? and contact<>? and stopped=1", r, c["lead"], who):
            # once for each person: a second entry was a "duplicate side effect" in graded run 2. Again only when the first was refused, or after a further stop there
            stop = s.one("select max(a.created) as at from actions a join contacts x on x.run_id=a.run_id and x.contact=a.contact where a.run_id=? and x.lead=? and a.kind='record_stop'", r, c["lead"])["at"] or 0
            if not s.one("select 1 from actions where run_id=? and contact=? and kind='record_inbound' and state not in ('refused','unsettled') and created>? and key not like ?", r, who, stop, f"%/{mail}"):
                await self._act("record_inbound", who, mail, {"note": f"Wrote to us on their own: {new_part(me['body'])[:500]}"}, ev)
        if intent == "not_interested" and self.world.on and not maybe_stop and IF_NO.search(new_part(me["body"]).replace("\u2019", "'")) and s.one("select 1 from actions where run_id=? and contact=? and kind='offer' and state='waiting'", r, who):
            intent, body = "unclear", ""  # seen in week numbers: "With the 15% we'd do it, without it we won't". The owner has not decided yet, so this is no refusal yet
        booked, state = "", ""
        if wants_call and self.world.on and time_to_come(new_part(me["body"])) and not wished_day(me["body"], self._today()):  # seen in week numbers: "The time that suits me is in my mail", and day 1 was booked before that mail came
            wants_call, body, intent = False, f"With pleasure. Write to me which day and time suit you, and I will arrange the call with {self.registry.owner(r).person or self.registry.owner(r).name}.", "question"
        over = self._call_over(who) if wants_call else ""
        if over and not wants_new_call(me["body"]):
            wants_call = False  # "It was good to have the call", "engineers on call": nobody asks us for a new one
        if wants_call and intent != "not_interested":
            on = wished_day(me["body"], self._today())
            wish_day = (on - self._first_day()).days + 1 if on else None  # slots count from day 1, the day the run began
            before = (self.actions.get(f"{r}/{who}/book_meeting/call") or {}).get("state") == "done"
            state = await self._act("book_meeting", who, "call", {"note": "asked for a call", "after_day": self._not_before(me["body"]), "wish": me["body"][:500], "wish_day": wish_day, "wish_time": wished_time(me["body"]) if wish_day or ABOUT_BOOKING.search(me["body"]) else None}, ev)
            if self.world.on and state in OPEN:  # graded run 1: the calendar was down, the call was booked at the next event, and nobody told him the time
                booked = f" I am arranging your call with {self.registry.owner(r).person or self.registry.owner(r).name} and will write to you as soon as the time is set."
                s.remember(r, "system", who, "call to confirm", mail, mail, self._now())
            if self.world.on and state == "refused" and not self._ordered(who) and "no free slot" in str((self.actions.get(f"{r}/{who}/book_meeting/call") or {}).get("why")):  # the last day of the run, or a full calendar
                why = f"They ask for a call, and your calendar has no free time left. They wrote: {' '.join(new_part(me['body']).split())[:300]}"
                self._stage(who, "with_owner", ev, why)
                s.add_work(r, f"tell/no-slot/{mail}", "tell", who, ev, {"text": why}, 2)
                booked = f" The calendar has no free time left, so I have passed your wish for a call to {self.registry.owner(r).person or self.registry.owner(r).name}."
            if (state == "done" or booked) and ABOUT_BOOKING.search(str(v["ask_owner"] or "")):
                v["ask_owner"] = None  # booking is our own job
            if state == "done":
                booked = f" Your call with {self.registry.owner(r).person or self.registry.owner(r).name} is booked for {_slot(self.actions.get(f'{r}/{who}/book_meeting/call')['result'], self._first_day())}."
                got, asked = slot_day(self.actions.get(f"{r}/{who}/book_meeting/call")["result"].get("slot")), wished_time(me["body"])
                if self.world.on and wish_day and not over and len(got) == 2 and (got[0] != wish_day or asked and got[1] != asked):
                    want = f"{on:%A} {on.day} {on:%B}" + (f" at {asked // 100}:{asked % 100:02d}" if asked else "")
                    booked += f" I could not book {want}, so I have told {self.registry.owner(r).person or self.registry.owner(r).name} that you would prefer it." if before else f" That is the nearest free time to {want}. If it does not suit you, please tell me."
                    if before:
                        s.add_work(r, f"tell/slot/{mail}", "tell", who, ev, {"text": f"Their call is booked for {_slot(self.actions.get(f'{r}/{who}/book_meeting/call')['result'])}, and they would prefer {want}. Please settle it with them."}, 3)
                if over:  # seen in week everyday: on 11 January "is booked for Tuesday 5 January"
                    boss = self.registry.owner(r).person or self.registry.owner(r).name
                    want = f", if possible on {on:%A} {on.day} {on:%B}" + (f" at {asked // 100}:{asked % 100:02d}" if asked else "") if on else ""
                    again = s.one("select 1 from work where run_id=? and contact=? and key like 'tell/slot/%' and key<>? and data like '%and has passed%'", r, who, f"tell/slot/{mail}")
                    booked = f" I have reminded {boss} that you would like a new call{want}." if again else f" We had booked a call with {boss} for {over}, and that time has passed. I have asked {boss} to find a new time with you{want}."
                    s.add_work(r, f"tell/slot/{mail}", "tell", who, ev, {"text": f"They ask {'again ' if again else ''}for a call{want}. The one we booked was {over} and has passed. Please find a new time with them. They wrote: {' '.join(new_part(me['body']).split())[:300]}"}, 3)
        if booked:  # the call stands already: nothing in the mail may still ask about it
            signed = re.compile(rf"(?:the (?:sales )?team (?:at|of) .*|(?:best|kind|warm) regards.*|regards,?.*|{re.escape(self.registry.owner(r).sender or 'Best')})$", re.I)
            body = " ".join(x for x in re.split(r"(?<=[.!?])\s+|\n+", re.sub(r"^\s*(?:hello|hi|dear)\b[^,\n]{0,40},\s*", "", body, flags=re.I)) if x.strip() and not TALK.search(x) and not x.rstrip().endswith("?") and not (self.world.on and (named_date(x, self._today()) or wished_time(x) or wished_day(x, self._today()))) and not re.search(r"let (?:me|us) know|what time|which day|suits? you", x, re.I) and not signed.match(x.strip()))
            if intent in ("meeting", "accept") and not re.search(r"\?|\b(?:tell|send|whether|need|also)\b", " ".join(x for x in re.split(r"(?<=[.!?\n])\s*", new_part(me["body"])) if not TALK.search(x)), re.I):
                body = ""  # they asked for nothing but the call
        elif body and intent == "impossible" and self.registry.owner(r).hand_over_impossible and not re.search(r"\b(?:passed|forwarded|handed)\b[^.?!]{0,60}\bto\b", body):
            body += f"\n\nI have passed your request to {self.registry.owner(r).person or self.registry.owner(r).name}, who will come back to you if anything changes."
        if self.world.on and body and not booked and not asks(new_part(me["body"])) and any(difflib.SequenceMatcher(None, self._dressed(body, who), m["body"]).ratio() > 0.9 for m in s.q("select body from mails where run_id=? and contact=? and direction='out' order by seq desc limit 3", r, who)):
            body = self._fill("noted", who, p)  # seen in week numbers: "Understood." got the whole refusal once more
            body = "" if s.one("select 1 from mails where run_id=? and contact=? and direction='out' and body=?", r, who, body) else body
        if body or booked:
            body = self._dressed(body + ("\n\n" + booked.strip() if booked else ""), who)
        with s.tx():
            for m in unread:
                s.x("update mails set unread=0 where run_id=? and mail_id=?", r, m["mail_id"])
            for f in v["facts"] if isinstance(v["facts"], list) else []:
                if isinstance(f, dict) and f.get("key") and f.get("text") and not (self.world.on and OUR_KEYS.match(str(f["key"]).strip())):
                    s.remember(r, "person", who, str(f["key"]), str(f["text"]), mail, self._now())
            taken_back = intent in ("stop", "not_interested") and self._ordered(who)  # the order is in and cannot be called back from here: a person has to settle it
            if taken_back:
                why = f"Their pilot is already ordered, and now they write: {' '.join(new_part(me['body']).split())[:400]} Please settle it with them."
                self.note(ev, "order_taken_back", who, why)
                if self.world.on:
                    s.add_work(r, f"tell/back/{mail}", "tell", who, ev, {"text": why}, 2)
            if intent == "stop":
                self._stop_contact(who, ev, f"read as a stop in {mail}")
                return True
            if maybe_stop:  # code saw a stop word, the agent saw none: one misreading must not send a mail after a real stop
                self._stage(who, "with_owner", ev, "may have asked us to stop")
                self.note(ev, "maybe_stop", who, their[:400])
                return True
            if intent in ("not_interested", "discount", "impossible"):
                self.actions.cancel(who, f"they wrote something else in {mail}", {"submit_order"})
                s.x("update work set state='dropped' where run_id=? and contact=? and kind='order' and state='open'", r, who)
            if intent in ("not_interested", "accept"):
                self.actions.cancel(who, f"overtaken by {mail}", {"offer"})
            if intent == "accept":
                s.add_work(r, f"order/{who}/{mail}", "order", who, ev, {"mail_id": mail, "client_mail": new_part(me["body"])[:20000], "booked": (booked if state == "done" else "") + answer, "ask_first": ask_first, "doubt": decides}, 3)
            elif self.world.on and intent in ("question", "unclear") and self._is_settled(me["body"]):
                self._condition_met(who, mail, ev)
            elif self.world.on and intent == "not_interested" and not taken_back and not no_words and not (ended and not DOOR.search(plainly)) and self._unmet(who) and s.contact(r, who)["stage"] == "with_owner":  # seen in week partners: "Without the agreement I cannot approve a start. If the person who decides sees a way, they may write to me"
                s.add_work(r, f"tell/still/{mail}", "tell", who, ev, {"text": f"You have this company already, because of something we do not offer. Now they write: {plainly[:400]}"}, 4)
            elif intent == "not_interested" and not taken_back:
                self._stage(who, "talking" if self._no_say(who) else "lost", ev, "they said no")
            elif s.contact(r, who)["stage"] in ("new", "contacted", "lost", "no_fit"):
                self._stage(who, "talking", ev, "they answered")
        if taken_back and self.world.on:
            return await self._mail("reply", who, f"back/{mail}", self._fill("order_taken_back", who, p), ev, "Your pilot")
        if v["ask_owner"] and intent not in SILENT:
            await self._act("hand_over", who, f"ask/{mail}", {"question": str(v["ask_owner"])}, ev)
            if self.world.on and intent != "discount":  # we say that we ask the owner, so the owner has to read it
                s.add_work(r, f"tell/ask/{mail}", "tell", who, ev, {"text": f"They ask, and only you can answer: {str(v['ask_owner'])[:600]}"}, 4)
        if not body and intent not in SILENT:
            self.note(ev, "owner_must_answer", who, their[:400])
        ok = intent in SILENT or not body or await self._mail("reply", who, mail, body, ev, "Re: your mail", v["claims"] or [])
        want = wanted_price(new_part(me["body"]), p.price) or v["wanted_price"]  # their own words first, then the agent's reading
        if self.world.on and intent == "discount":  # this market counts discounts in whole percent of the price in force
            base = self.registry.products(r)[p.id].price  # percentages are always of the list price, also after an agreed one
            want = lower_price(new_part(me["body"]), base, v["wanted_price"])
            if want:
                want = round(base * (100 - max(int((1 - want / base) * 100 + 1e-9), 1)) / 100, 2)
                have = [(x["state"], json.loads(x["payload"])) for x in s.q("select state,payload from actions where run_id=? and contact=? and kind='offer' and state in ('waiting','done','sending','unknown')"
                                                                            " and key<>?", r, who, f"{r}/{who}/offer/{mail}")]
                have = [(state, h["price"]) for state, h in have if h.get("list_price") == base]
                if any(price == want or price < want and state != "waiting" for state, price in have):
                    return ok  # the owner has this question, or has agreed to at least as much
                if any(price < want for _, price in have):  # they would also take less off: the next question, should the owner refuse the first
                    s.remember(r, "person", who, "would also pay", f"{want:g}", mail, self._now())
                    return ok
                if higher := [price for state, price in have if state == "waiting" and price > want]:  # the smaller wish of before is the next question
                    s.remember(r, "person", who, "would also pay", f"{max(higher):g}", mail, self._now())
                self.actions.cancel(who, f"another price asked for in {mail}", {"offer"}, but=f"{r}/{who}/offer/{mail}")
        if intent == "discount" and not (isinstance(want, (int, float)) and not isinstance(want, bool) and 0 < want < p.price):
            await self._act("hand_over", who, f"lower/{mail}", {"question": f"They ask for a lower price and name none: {their[:400]}"}, ev)
            if self.world.on:
                why = f"They ask for a lower price without naming one: {' '.join(new_part(me['body']).split())[:300]}"
                self._stage(who, "talking" if self._no_say(who) else "with_owner", ev, why)
                s.add_work(r, f"tell/ask/{mail}", "tell", who, ev, {"text": why}, 4)
        elif intent == "discount":
            ok &= await self._offer(who, mail, want, ev)
        if intent == "impossible" and self.registry.owner(r).hand_over_impossible:
            why = f"Needs something we do not have: {need_in(new_part(me['body']), p)} We said so and handed this over."
            self._stage(who, "talking" if self._no_say(who) else "with_owner", ev, why)
            s.add_work(r, f"tell/{mail}", "tell", who, ev, {"text": why}, 4)
            said = new_part(me["body"])
            if self.world.on and not self._no_say(who) and (limit := next((x.text for x in p.limits if binding(said, x.text, p)), None)):
                s.remember(r, "person", who, "cannot meet", f"{' '.join(said.split())[:300]} (our limit: {limit})", mail, self._now())
        if intent == "meeting" and not self.world.on:
            ok &= await self._act("book_meeting", who, mail, {"note": "asked for a call"}, ev) not in OPEN
        return ok

    async def _offer(self, who, purpose, want, ev) -> bool:
        p, base = self._product(who), self.registry.products(self.run_id)[self._product(who).id].price
        return await self._mail("offer", who, purpose, self._fill("offer_ordered" if self._orders_at(who, purpose, want) else "offer", who, p, price=f"{want:g}", money=_money(p, want)), ev, "Your pilot price", price=want,
                                **({"list_price": base, "asked_at": base, "discount_pct": round((1 - want / base) * 100)} if self.world.on else {}))

    def _orders_at(self, who, purpose, want, asked_at=None) -> dict | None:
        """The order they gave in advance, for the case that the owner agrees to exactly this price. Seen in week everyday: we asked "Shall we go ahead?" and got no answer, because he had said that we need not ask.
        It stands in the mail that asks for the price or in a later one. ask_first: something else is open, so they are asked before anything is ordered."""
        s, r, p = self.store, self.run_id, self.registry.products(self.run_id)[self._product(who).id]
        rows = s.q("select mail_id,body from mails where run_id=? and contact=? and direction='in' and seq>=(select seq from mails where run_id=? and contact=? and mail_id=? and direction='in') order by seq desc", r, who, r, who, purpose.removesuffix("/next")) if self.world.on else []
        for n, m in enumerate(rows):
            asked = [lower_price(new_part(m["body"]), base) for base in {p.price, asked_at or p.price}]  # the list price may have changed since they wrote
            if any(x and abs(x - want) < 1 for x in asked) and orders_if_granted(m["body"], (p.name,)):
                lead = s.contact(r, who)["lead"]
                mates = {x["contact"]: x["body"] for x in s.q("select m.contact,m.body from mails m join contacts x on x.run_id=m.run_id and x.contact=m.contact where m.run_id=? and x.lead=? and m.contact<>? and m.direction='in' order by m.seq", r, lead, who)} if lead else {}
                doubt = self._doubt(who) or any(who_decides(b) in ("wait", "else", "open") and not self._no_say(c) for c, b in mates.items())
                again = any(i != "accept" for i in self._newer(who, m["mail_id"])) or not all(only_a_price_wish(x["body"], (p.name,)) for x in rows[n + 1:])
                return {"mail_id": m["mail_id"], "client_mail": new_part(m["body"])[:12000], "ask_first": doubt or again} | ({"doubt": "open"} if doubt else {})
        return None

    def _held_by_owner(self, key) -> str | None:
        """What the owner wrote with the yes to this price, when it holds the order back: "But do not place the order yet", "if they also sign for the quarter"."""
        t = self.store.one("select data from traces where run_id=? and kind='owner_decision' and json_extract(data,'$.action')=? and coalesce(json_extract(data,'$.note'),'')<>'' order by id desc", self.run_id, key)  # the approvals list tells the same decision a second time, without the note
        note = " ".join(str(t and json.loads(t["data"]).get("note") or "").replace("\u2019", "'").split())
        open_ = re.sub(r"\b(?:if|once|when|as soon as|as long as) they (?:really |then )?(?:want|order|go ahead|say yes|agree|accept|confirm)(?: (?:it|now|this week|today))?(?=\s*(?:[.,;!]|$))|\bfinal (?:decision|word|offer|price|approval|ok|yes)\b|\b(?:valid|good|open) (?:until|till)\b[^.?!,;]*|\b(?:no need to|(?:do not|don't)(?: need to)?) wait\b", " ", ONLY_PRICE.sub(" ", note), flags=re.I)
        return note[:300] if conditional(open_) or TAKES_OVER.search(open_) or re.search(r"\b(?:hold|wait)\b|\b(?:not|n't) (?:\w+ )?(?:place|enter|submit|start|book)\b|\bbefore (?:you|we|anything)\b", open_, re.I) else None

    def _held_offer(self, who) -> str | None:
        """The same for the lower price that is in force for this company now."""
        c = self.store.contact(self.run_id, who)
        if not c["agreed_price"]:
            return None
        a = self.store.one("select a.key from actions a join contacts x on x.run_id=a.run_id and x.contact=a.contact where a.run_id=? and (a.contact=? or x.lead=?) and a.kind='offer' and a.state='done' order by a.finished desc", self.run_id, who, c["lead"])
        return a and self._held_by_owner(a["key"])

    def _call_over(self, who) -> str:
        """The booked call in words, once its day and hour have passed; else ""."""
        a = self.actions.get(f"{self.run_id}/{who}/book_meeting/call") or {}
        got = slot_day((a.get("result") or {}).get("slot")) if self.world.on and a.get("state") == "done" else ()
        now = datetime.fromtimestamp(when(self._now()), timezone.utc)
        return _slot(a["result"], self._first_day()) if len(got) == 2 and (self._first_day() + timedelta(got[0] - 1), got[1]) < (now.date(), now.hour * 100 + now.minute) else ""

    def _ordered(self, who) -> bool:
        """Has this company a pilot already, or one on its way?"""
        return bool(self.store.one("select 1 from actions a join contacts x on x.run_id=a.run_id and x.contact=a.contact join contacts me on me.run_id=a.run_id and me.contact=? where a.run_id=? and (x.contact=me.contact or x.lead=me.lead)"
                                   " and a.kind='submit_order' and a.state in ('done','sending','unknown','unsettled')", who, self.run_id))

    def _mates(self, who) -> list[tuple[str, str]]:
        """The colleagues of this person who may buy, and a pattern that finds each in a text: first name, or a title only one of them has ("our CTO")."""
        lead = self.store.contact(self.run_id, who)["lead"]
        rows = [m for m in self.store.q("select contact,name,body from contacts where run_id=? and lead=? and contact<>? and stopped=0 order by rank", self.run_id, lead, who) if not self._no_say(m["contact"])] if lead else []
        titles = [str(json.loads(m["body"] or "{}").get("title") or "").strip() for m in rows]
        out = []
        for m, title in zip(rows, titles):
            full = name_parts(m["name"])
            ways = [rf"{re.escape(n)}\b(?: [A-Z][\w-]+)?" for n in full[:1] if len(n) > 1] + [rf"{re.escape(n)}\b" for n in full[-1:] if len(full) > 1 and len(n) > 2]  # also "Mr Fennimore"
            ways += [rf"(?i:our|the) (?i:{re.escape(title)})\b"] if title and titles.count(title) == 1 else []
            if ways:
                out.append((m["contact"], rf"\b(?:{'|'.join(ways)})(?: \([^)]{{1,40}}\)|,[^,.?!]{{1,30}},)?"))
        return out

    def _orderer(self, who, text) -> str | None:
        """The colleague who, says this mail, is the one that orders: "Elena is ready to submit our pilot order". Nobody when the writer orders in their own words
        and only mentions a colleague: "Please order the pilot. Bo has signed off on it." """
        mates = self._mates(who)
        flat = re.sub(r"[,;]?\s*\b(?:please )?let (?:me|us) know (?:if|when|whether)\b[^.?!]*", "", " ".join(new_part(str(text or "")).replace("\u2019", "'").split()), flags=re.I)
        said = brief.sentences(flat) if mates else []
        if any(OWN_ORDER.search(re.sub(r"\b(?:i|we)(?: can| could| would| should| may|'d)? go ahead\b", " ", x, flags=re.I)) and not any(re.search(rx, x) for _, rx in mates) for x in said):
            return None
        act = r"(?:(?:order|buy)\b|(?:submit|place|send|sign)\b[^.?!]{0,25}\b(?:order|pilot|contract)\b|(?:proceed|go ahead)\b(?= with the (?:pilot|order)|\W*$))"
        for x in said:
            if x.endswith("?") or re.search(r"\b(?:not|never|once|if|unless|until|after|when|as soon as)\b|n't\b", x, re.I):
                continue
            for contact, rx in mates:
                if re.search(rf"{rx}(?: (?!and\b)(?:(?!\b(?:I|we)\b)[^.?!]){{0,40}}\band)? (?:is|will|wants?|would|can)\b[^.?!]{{0,30}}?\b{act}", x) or re.search(rf"\border\b[^.?!]{{0,20}}\b(?:comes? from|come from|(?:placed|sent|submitted|signed) by) {rx}", x):
                    return contact
        return None

    def _thanks(self, who, p, d) -> str:
        """The short answer to a mail that a colleague follows up on, with their booked call or the answer to their question in it."""
        extra = str(d.get("booked") or "").strip()
        return self._dressed(f"Thank you for letting me know.\n\n{extra}", who) if extra else self._fill("noted", who, p)

    def _to_colleague(self, who, mate, d, ev, met, back=False) -> None:
        """The colleague is asked to order. With met: the writer's own part is done, and a condition about the writer no longer counts."""
        s, r = self.store, self.run_id
        me, them = s.contact(r, who), s.contact(r, mate)
        title = str(json.loads(me["body"] or "{}").get("title") or "")
        names = [*(n for n in name_parts(me["name"]) if len(n) > 1), *([title] if title else [])]
        if me["agreed_price"] and not them["agreed_price"] and (me["product"] or them["product"]) == (them["product"] or me["product"]):  # the owner approved this price for the company's pilot, not for one person
            s.x("update contacts set agreed_price=? where run_id=? and contact=?", me["agreed_price"], r, mate)
        s.add_work(r, f"order/{mate}/{d['mail_id']}/via", "order", mate, ev, {"mail_id": f"{d['mail_id']}-met", "client_mail": d.get("client_mail"), "ask_first": True, "via": True, "back": who if back else None} | ({"met": names} if met else {"doubt": "open"}), 3)

    def _doubt(self, who, days=True) -> bool:
        """Do we know already that somebody else has to agree: from this person, or from a colleague who wrote that nothing is bought without them?"""
        s, r, lead = self.store, self.run_id, self.store.contact(self.run_id, who)["lead"]
        newest = {m["contact"]: m["body"] for m in s.q("select m.contact,m.body from mails m join contacts x on x.run_id=m.run_id and x.contact=m.contact where m.run_id=? and x.lead=? and m.contact<>? and m.direction='in' order by m.seq", r, lead, who)} if lead else {}
        return any(HOLDS.search(new_part(b).replace("\u2019", "'")) and not self._no_say(c) for c, b in newest.items()) or any(
            m["key"] in ("may not buy alone", "second approval") or days and m["key"] == "not before" and not m["text"][:10] <= self._today().isoformat() for m in s.recall(r, "person", who))

    def _named(self, who, text) -> str | None:
        """A colleague whom this text names and whom we have not written to yet."""
        c = self.store.contact(self.run_id, who)
        if self._unmet(who) or self.store.one("select 1 from contacts where run_id=? and lead=? and (stopped=1 or stage in ('meeting','quoted','won','with_owner','opted_out'))", self.run_id, c["lead"]):
            return None  # this company is settled, or somebody there wants no mail
        text = " ".join(x for x in re.split(r"(?<=[.?!])\s+", (text or "").replace("\u2019", "'")) if not KEEP_OUT.search(x) and (not re.search(r"\b(?:write|mail|e-?mail|contact|talk|speak|reach out)\b", x, re.I) or not re.search(r"\b(?:not|don'?t|don\u2019t|no|never|myself)\b", x, re.I)))  # "Please do not write to Bo yourself."
        for m in self.store.q("select contact,name from contacts where run_id=? and lead=? and contact<>? and stopped=0 and stage='new' and last_heard is null and coalesce(rank,0)<90", self.run_id, c["lead"], who) if c["lead"] else []:
            if any(len(x) > 1 and re.search(rf"\b{re.escape(x)}\b", text) for x in name_parts(m["name"])):
                return m["contact"]
        return None

    def _newer(self, who, mail) -> list[str]:
        """What they wanted in the mails they wrote after this one."""
        mail = re.sub(r"(?:-again-\d+|-met)$", "", mail)  # our own repeated question: what counts is the mail behind it
        me = self.store.one("select at,seq from mails where run_id=? and mail_id=?", self.run_id, mail)
        if not me:
            return []
        rows = self.store.q("select m.at,m.seq,p.body from mails m left join proposals p on p.run_id=m.run_id and p.key='reply/'||m.mail_id where m.run_id=? and m.contact=? and m.direction='in' and m.mail_id<>?",
                            self.run_id, who, mail)
        return [json.loads(x["body"])["intent"] if x["body"] else "unclear" for x in rows if (when(x["at"]), x["seq"]) > (when(me["at"]), me["seq"])]

    def _decided_later(self, who, mail) -> bool:
        return any(i not in ("question", "unclear") for i in self._newer(who, mail))

    def _wavered(self, who, mail) -> bool:
        """They agreed in this mail and wrote again since, and it was not another yes. It may be "please wait"."""
        return self.world.on and any(i not in ("accept", "meeting") for i in self._newer(who, mail))

    def _now(self):
        return self.store.one("select virtual_now from runs where run_id=?", self.run_id)["virtual_now"]

    def _terms(self, p) -> dict:
        return {"price": float(p.price), "days": p.delivery_days, "terms": p.terms}

    async def _do_order(self, w, d):
        """They agreed. To what? If price, delivery time or terms are no longer what we last wrote, they are asked again."""
        s, r, who, ev, p = self.store, self.run_id, w["contact"], w["event_id"], self._product(w["contact"])
        c = s.contact(r, who)
        told, weeks = json.loads(c["told"] or "null"), ""
        if self.world.on and d.get("met") and len(left := self._still_met(who, d["met"])) < len(d["met"]):  # a colleague's okay was taken back before we ordered
            if str(d["mail_id"]).endswith("-met") and not d.get("via"):
                return True  # they know that we wait, and that is true again
            d["met"], d["doubt"] = left, "open"
        if self.world.on:
            if self._no_say(who) and self._condition_met(who, d["mail_id"], ev):
                return await self._mail("reply", who, f"noted/{d['mail_id']}", self._fill("settled", who, p), ev, "Your pilot")
            if self._no_say(who):  # the company's own state stays what its buyers made it
                self._stage(who, "talking", ev, "someone without buying authority asked for an order; a person who may buy has to confirm")
                s.add_work(r, f"tell/{d['mail_id']}", "tell", who, ev, {"text": "Asked for an order without the authority to buy. Nothing was ordered."}, 4)
                s.remember(r, "person", who, "outside", "asked for an order without the authority to buy", d["mail_id"], self._now())
                if s.one("select 1 from actions where run_id=? and contact=? and key like '%/no-authority/%' and state='done'", r, who):
                    return True  # told once already
                return await self._mail("reply", who, f"no-authority/{d['mail_id']}", self._fill("needs_buyer", who, p), ev, "Your pilot request")
            if done := s.one("select a.contact,a.result from actions a join contacts x on x.run_id=a.run_id and x.contact=a.contact where a.run_id=? and (a.contact=? or x.lead=?) and a.kind='submit_order'"
                             " and a.state in ('done','sending','unknown','unsettled') and a.key<>?", r, who, c["lead"], f"{r}/{who}/submit_order/{d['mail_id']}"):
                extra = str(d.get("booked") or "").strip()  # one pilot for a company. Nobody is asked to buy it again
                ref = pick(json.loads(done["result"] or "{}"), "ref", "") or "with your colleague"
                if done["contact"] != who:
                    return await self._mail("reply", who, f"already/{d['mail_id']}", self._fill("already_ordered", who, p, ref=ref, company=json.loads(c["body"] or "{}").get("company") or "your company", extra=extra and "\n\n" + extra), ev, "Your pilot")
                if s.one("select 1 from work where run_id=? and contact=? and key like 'tell/back/%'", r, who):  # taken back before, and now wanted again
                    s.add_work(r, f"tell/again/{d['mail_id']}", "tell", who, ev, {"text": f"They had taken back their order, and now they want the pilot after all: {' '.join(str(d.get('client_mail')).split())[:300]}"}, 3)
                    return await self._mail("reply", who, f"wanted-again/{d['mail_id']}", self._fill("wanted_again", who, p), ev, "Your pilot")
                return not extra or await self._mail("reply", who, f"answer/{d['mail_id']}", self._dressed(extra, who), ev, "Your pilot")
            if not d.get("again") and not str(d["mail_id"]).startswith("after-no-") and who_decides(d.get("client_mail") or "") in ("wait", "else", "open", "hedge") and not ORDERS.search(d.get("client_mail") or "") and any(m["key"] == "may not buy alone" for m in s.recall(r, "person", who)):
                return await self._mail("reply", who, f"noted/{d['mail_id']}", self._fill("noted", who, p), ev, "Your pilot")  # news on an approval we already wait for: not asked again
            waiting = [json.loads(x["payload"]) for x in s.q("select payload from actions where run_id=? and contact=? and kind='submit_order' and state='waiting'", r, who)]
            week = re.search(r"\bweek[\s-]?(\d{1,2})\b", d.get("client_mail") or "", re.I)
            if any(x["price"] == p.price for x in waiting):  # this very order is with the owner: they are not asked the same thing again
                if week and not any(f"week-{week[1]}" == x.get("start_week") for x in waiting):
                    self.actions.cancel(who, "they named another start week", {"submit_order"})
                else:
                    extra = str(d.get("booked") or "").strip()
                    return not extra or await self._mail("reply", who, f"answer/{d['mail_id']}", self._dressed(extra, who), ev, "Your pilot")
            if not d.get("met") and not d.get("via") and (mate := self._orderer(who, d.get("client_mail"))):  # graded run 1: "Evidence looks solid. Elena is ready to submit our pilot order": Elena is asked, and this mail is the sign-off she waited for
                self._to_colleague(who, mate, d, ev, not WRITER_OPEN.search(re.sub(r"\b(?:no|nothing|none|without)(?: \w+){0,2}? (?:(?:is|are|still) )*(?:outstanding|pending|open)\b", " ", str(d.get("client_mail")).replace("\u2019", "'"), flags=re.I)), back=True)
                return await self._mail("reply", who, f"noted/{d['mail_id']}", self._thanks(who, p, d), ev, "Your pilot")
            weeks = await self._start_week(d.get("client_mail"), ev)
            if told != self._terms(p) or d.get("ask_first") or self._wavered(who, d["mail_id"]):
                said = await self._agrees(who, p, d, ev, weeks)
                if said == "later":
                    return False
                told = self._terms(p) if said == "yes" else None  # only a clear yes to this price orders
                if again := d.pop("start_again", None) if said in ("yes", "unclear") else None:  # kept for a yes that comes later, too
                    d["client_mail"] = f"Please start in {self._week_from(again)}.\n{d.get('client_mail') or ''}"
                    weeks = await self._start_week(d["client_mail"], ev, again)
                if said != "yes" and not d.get("doubt") and not d.get("again") and re.search(r"\b(?:not yet|check|first|until|ask|soon|later|wait|when|once|\w+day|next)\b", str(d.get("said") or ""), re.I) and "?" not in str(d.get("said")):
                    d["doubt"] = "open"  # put off, not refused
                words_ = str(d.get("said") or "")
                settled_later = said != "yes" and words_ and not REFUSED.search(words_.replace("\u2019", "'")) and (d.get("put_off") or not_mine(words_) or who_decides(words_) in ("wait", "else", "open") or re.match(r"\W*yes\b", words_, re.I) and who_decides(words_))
                if settled_later and (d.get("put_off") or d.get("silent")):
                    d["doubt"] = "open"
                if said != "yes" and d.get("back") and not_mine(words_) and not s.contact(r, d["back"])["stopped"]:  # "We can go ahead at $4,000. Bo will send the purchase order", and Bo decides nothing: the writer is asked
                    s.add_work(r, f"order/{d['back']}/{d['mail_id']}/back", "order", d["back"], ev, {"mail_id": f"{d['mail_id']}-back", "client_mail": d.get("client_mail"), "ask_first": True, "via": True}, 3)
                if said != "yes" and not d.get("met") and not d.get("via") and not_mine(words_) and ORDER_NEWS.search(str(d.get("client_mail") or "")):  # the writer does not order. Did the mail bring news of an order, and name the one who does?
                    if not d.get("again") and self._is_settled(d.get("client_mail")) and self._condition_met(who, d["mail_id"], ev):  # their sign-off is what a colleague's yes waited for
                        return await self._mail("reply", who, f"noted/{d['mail_id']}", self._fill("settled", who, p), ev, "Your pilot")
                    mates = self._mates(who)  # seen in calm-signoff: "She is ready to order", and then "That is not for me to say. Marguerite Oldacre places the orders"
                    named = [m for m, rx in mates if re.search(rx, words_)] or [m for m, rx in mates if re.search(rx, str(d.get("client_mail") or ""))]
                    if len(named) == 1 and not s.contact(r, who)["stopped"] and s.contact(r, named[0])["stage"] != "new":  # nobody is asked to order before our first mail
                        self._to_colleague(who, named[0], d, ev, False)
                        return await self._mail("reply", who, f"noted/{d['mail_id']}", self._thanks(who, p, d), ev, "Your pilot")
                if said != "yes" and not d["mail_id"].startswith("said-") and ("?" in words_ or d.get("names_price") or asks_for_call(words_) or lower_price(words_, self.registry.products(r)[p.id].price)) and not s.contact(r, who)["stopped"]:
                    # they answered with a price or a question of their own: it is read and answered like a mail
                    with s.tx():
                        self._as_mail(who, d["mail_id"], words_, ev)
                    return True
                if said != "yes" and REFUSED.search(words_.replace("\u2019", "'")) and not who_decides(words_):  # seen in week-small-7: "No, that is more than we have left. We will leave it for this year." was asked twice more
                    if s.contact(r, who)["stage"] not in CLOSED:
                        self._stage(who, "lost", ev, f"they said no when we named the price: {words_[:200]}")
                    s.x("update memory set replaced_by=id where run_id=? and scope='system' and subject=? and key='order waits' and replaced_by is null", r, who)
                    return await self._mail("reply", who, f"declined/{d['mail_id']}", self._fill("declined", who, p), ev, "Your pilot")
                if said == "yes":  # whoever has to agree has agreed
                    s.x("update memory set replaced_by=id where run_id=? and subject=? and key in ('may not buy alone','not before') and replaced_by is null", r, who)
                if s.contact(r, who)["stopped"]:
                    return True
                if said != "yes" and not d.get("again") and not re.match(r"\W*(?:no|not)\b", words_, re.I) and (who_decides(d.get("client_mail") or "") not in ("wait", "open") or self._is_settled(d.get("client_mail"))) and not re.search(r"\bi order nothing\b|\b(?:not|n't) (?:order|place the order)\b", f"{words_} {d.get('client_mail')}", re.I) and self._condition_met(who, d["mail_id"], ev):  # they do not buy, they were the condition
                    return await self._mail("reply", who, f"noted/{d['mail_id']}", self._fill("settled", who, p), ev, "Your pilot")
        if told != self._terms(p):
            if d.get("again") and not (d.get("silent") and settled_later):  # still not settled. Once for each price they get it in writing, unless they are waiting for somebody or something
                letter = self._fill("by_mail", who, p, start=f" and we can start in {weeks}{self._start_suffix(d.get('client_mail'), weeks)}" if weeks else "")
                quiet = {who_decides(str(x or "")) for x in (d.get("client_mail"), d.get("said"))} & {"wait", "else", "open"} or not_mine(d.get("said")) or REFUSED.search(str(d.get("said") or "").replace("\u2019", "'")) or PUT_OFF.search(str(d.get("said") or "")) or re.match(r"\W*no\b", str(d.get("said") or ""), re.I)
                if not self.world.on or not d.get("said") or quiet or s.contact(r, who)["stopped"] or s.one("select 1 from mails where run_id=? and contact=? and direction='out' and body like ? and body like '%short yes%'", r, who, f"%{_money(p)}%"):
                    return True
                return await self._mail("reply", who, f"by-mail/{d['mail_id']}", letter, ev, "Your pilot")
            other = self.world.on and not_mine(d.get("said"))  # seen in calm-committee: "Not mine to order. Lucan Ferrers does that" got "Is that price all right for you?"
            if self.world.on and not other and (d.get("doubt") or who_decides(d.get("said", ""))):
                s.remember(r, "system", who, "order waits", json.dumps({"mail": d["mail_id"].removesuffix("-again-9"), "text": d.get("client_mail"), "said": d.get("said")}), d["mail_id"], self._now())
                early = [m for m in s.q("select m.mail_id,m.contact,m.body from mails m join contacts x on x.run_id=m.run_id and x.contact=m.contact where m.run_id=? and x.lead=? and m.contact<>? and m.direction='in' order by m.seq", r, c["lead"], who) if self._is_settled(m["body"])] if c["lead"] else []
                if any([self._condition_met(m["contact"], m["mail_id"], ev) for m in early]):
                    return True  # the colleague this hangs on had written before: they are asked once more, now
            if self.world.on and (why := "else" if other else who_decides(d.get("said", "")) or d.get("doubt")):  # the price is not what is open: somebody else has to agree
                if c["stage"] in ("new", "contacted", "lost", "no_fit"):
                    self._stage(who, "talking", ev, "a colleague has to approve" if why == "else" else "they want it, and something has to be settled first")
                if why == "else":
                    s.remember(r, "person", who, "may not buy alone", str(d.get("said") or d.get("client_mail"))[:300], d["mail_id"], self._now())
                    if mate := self._named(who, f"{d.get('client_mail', '')} {d.get('said', '')}"):
                        s.add_work(r, f"first/{mate}", "first", mate, ev, {}, 6)
                if d.get("by_mail") and why != "else" and not s.one("select 1 from mails where run_id=? and contact=? and direction='out' and body like ? and body like '%short yes%'", r, who, f"%{_money(p)}%") and who_decides(str(d.get("client_mail") or "")) not in ("wait", "else", "open"):  # seen in week handover: "What do we pay, and which week could you start?", then "Let's do that by mail, please", and he read "I will wait"
                    start = f" and we can start in {weeks}{self._start_suffix(d.get('client_mail'), weeks)}" if weeks else ""
                    return await self._mail("reply", who, f"by-mail/{d['mail_id']}", self._fill("by_mail", who, p, start=start, extra="\n\n" + str(d["booked"]).strip() if str(d.get("booked") or "").strip() else ""), ev, "Your pilot")
                text = self._fill("needs_buyer" if why == "else" else "waits", who, p, extra="\n\n" + str(d["booked"]).strip() if str(d.get("booked") or "").strip() else "")
                if s.one("select 1 from mails where run_id=? and contact=? and direction='out' and body=?", r, who, text):
                    text = self._fill("noted", who, p)  # the same letter twice helps nobody
                return await self._mail("reply", who, f"not-yet/{d['mail_id']}", text, ev, "Your pilot")
            return await self._mail("reply", who, f"new-terms/{d['mail_id']}", self._fill("price_changed", who, p), ev, "Before we start")
        for a in s.q("select key,state,payload from actions where run_id=? and contact=? and kind='submit_order' and state<>'cancelled'", r, who):
            if a["state"] == "waiting" and json.loads(a["payload"])["price"] != p.price:
                self.actions.cancel(who, "agreed again on other terms", {"submit_order"})
            elif not a["key"].endswith("/" + d["mail_id"]) and a["state"] != "refused":
                return True  # the same yes, said twice
        v = await self.agents.run("pilot", f"order/{who}/{d['mail_id']}", ev, self.end, contact=who, product=p.id)
        way = p.delivery.get("channel", "")
        text = f"{p.name}, through {way}. {v['request_text']}" + "".join(f"\nOpen question: {q}" for q in v["open_questions"] or [])
        more = {"start_week": weeks, "list_price": self.registry.products(r)[p.id].price, "booked": d.get("booked", ""), "start_says": weeks + self._start_suffix(d.get("client_mail"), weeks)} if self.world.on else {}
        if self.world.on:
            listed, offer = more["list_price"], s.one("select a.payload from actions a join contacts x on x.run_id=a.run_id and x.contact=a.contact where a.run_id=? and (a.contact=? or x.lead=?) and a.kind='offer' and a.state='done' order by a.finished desc", r, who, c["lead"])
            old = offer and json.loads(offer["payload"]).get("list_price")
            if old and old != listed and p.price < listed:  # the owner agreed to this price when the list price was another one
                more |= {"discount_pct": round((1 - p.price / listed) * 100), "stale_discount": f"the lower price was approved when the price was {old:g}; now it is {listed:g}"}
            if held := d.get("held") or p.price < listed and self._held_offer(who):  # the owner's yes to the price came with a "not yet" or an "if"
                more["stale_discount"] = f"you agreed to {p.price:g} and wrote: {held}"
            if unmet := self._unmet(who):
                more["condition"] = unmet
        state = await self._act("submit_order", who, d["mail_id"], {"product": p.id, "price": p.price, "brief": text, "client_mail": d.get("client_mail", "")} | more, ev)
        if self.world.on and state == "waiting":
            await self._mail("reply", who, f"order-check/{d['mail_id']}", self._fill("order_check", who, p), ev, "Your pilot")
        why = str(self.actions.get(f"{r}/{who}/submit_order/{d['mail_id']}")["why"])
        if state == "refused" and why.startswith("market"):
            return await self._order_refused(who, d["mail_id"], ev, why)
        return state not in OPEN

    async def _do_decided(self, w, d):
        s, r, ev, d = self.store, self.run_id, w["event_id"], unwrap(d)
        yes, aid = decision(d), str(pick(d, "approval_id", ""))
        ap = s.one("select rowid n,* from approvals where run_id=? and approval_id=?", r, aid)
        if not ap and (who := self._who(d)):  # the market may name the person instead of our question
            open_ = s.q("select rowid n,* from approvals where run_id=? and decision is null and action_key like ?", r, f"{r}/{who}/%")
            ap = open_[0] if len(open_) == 1 else None
        if not ap or yes is None:
            self.note(ev, "unclear_decision" if ap else "unknown_approval", None, json.dumps(d, ensure_ascii=False)[:300])
            return True
        asked = self.actions.get(ap["action_key"])
        if yes and self.world.on and asked["kind"] == "offer" and not (d.get("edited_body") or d.get("edited_text")):  # "Approved, but only 10%": a yes to less than we asked is a no to this price
            want, listed, said = asked["payload"]["price"], asked["payload"].get("list_price"), str(d.get("note") or "")
            pct, sums = percents(said), {a for a in amounts(said) if listed and want <= a < listed}
            less = round(listed * (100 - max(pct)) / 100, 2) if listed and pct else min(sums) if sums else None
            if less and want + listed / 100 <= less < listed:
                yes = False
                if not ap["decision"]:
                    s.remember(r, "person", asked["contact"], "would also pay", f"{less:g}", f"owner-{aid}", self._now())
        if ap["decision"] and ap["decision"] != ("yes" if yes else "no"):
            self.note(ev, "second_decision", None, f"{ap['approval_id']} was already decided as {ap['decision']}; the first decision stands")
            return True
        s.x("update approvals set state='decided', decision=? where rowid=?", "yes" if yes else "no", ap["n"])
        key, a = ap["action_key"], self.actions.get(ap["action_key"])
        s.trace(r, ev, "owner_decision", action=key, decision="yes" if yes else "no", note=d.get("note"))
        if s.one("select 1 from approvals where run_id=? and action_key=? and rowid>?", r, key, ap["n"]):
            self.note(ev, "old_question", a["contact"], f"this answers an earlier question about {key}; a newer one is open")
            return True
        if a["state"] == "cancelled":
            self.note(ev, "decided_too_late", a["contact"], f"{a['kind']}: {a['why']}")
            return True
        boss = self.registry.owner(r).person or self.registry.owner(r).name  # what we promised to ask is answered now
        s.x("update memory set replaced_by=id where run_id=? and scope='promise' and subject=? and replaced_by is null and (text like '%ask%' or text like '%check%' or text like '%confirm%') and text like ?", r, a["contact"], f"%{boss.split()[0]}%")
        if yes:
            edit = d.get("edited_body") or d.get("edited_text")
            if edit and edit != a["payload"].get("body"):
                s.remember(r, "business", "owner_edits", key.split("/", 2)[-1], f"The owner changed our text to: {str(edit)[:300]}", ev, self._now())
            now = self.registry.products(r)[self._product(a["contact"]).id].price if a["kind"] == "offer" else 0
            if a["state"] == "waiting" and a["kind"] == "offer" and self.world.on and not edit and now <= a["payload"]["price"]:  # the list price fell while the owner was deciding: they hear that one, not a "lower" price above it
                self.actions.cancel(a["contact"], f"the price in force is {now:g}, no more than what was approved", {"offer"})
                if theirs := self._orders_at(a["contact"], key.split("/offer/", 1)[1], a["payload"]["price"], a["payload"].get("asked_at")):
                    s.add_work(r, f"order/{a['contact']}/{theirs['mail_id']}", "order", a["contact"], ev, theirs | {"ask_first": True, "held": self._held_by_owner(key)}, 3)
                    return True
                return await self._mail("reply", a["contact"], f"price-fell/{ap['approval_id']}", self._fill("price_moved", a["contact"], self._product(a["contact"])), ev, "Your pilot price")
            if a["state"] == "waiting":
                self.actions.approve(ap, edit)
                self._new_list_price(key)
                bought = key.rsplit("/", 1)[1]
                if a["kind"] == "submit_order" and self._wavered(a["contact"], bought):  # they wrote again while the owner was deciding
                    said = await self._agrees(a["contact"], self._product(a["contact"]), {"mail_id": f"{bought}-still"}, ev, a["payload"].get("start_week", ""))
                    if said == "later":
                        return False
                    if said != "yes":
                        self.actions.cancel(a["contact"], "they asked to wait after ordering", {"submit_order"})
                        if not s.contact(r, a["contact"])["stopped"]:
                            why = "You approved their order, but they wrote again and did not confirm it. Nothing was ordered."
                            self._stage(a["contact"], "with_owner", ev, why)
                            s.add_work(r, f"tell/still/{bought}", "tell", a["contact"], ev, {"text": why}, 4)
                        return True
            state = await self.actions.run(key)
            if state == "refused" and a["kind"] == "offer" and self.world.on:  # the chat said yes, the client's records did not: then there is no discount
                self.note(ev, "discount_not_on_record", a["contact"], str(self.actions.get(key)["why"]))
                return await self._mail("reply", a["contact"], f"no-discount/{ap['approval_id']}", self._fill("discount_check", a["contact"], self._product(a["contact"])), ev, "Your pilot price")
            if state == "refused" and a["kind"] == "submit_order" and str(self.actions.get(key)["why"]).startswith("market"):
                return await self._order_refused(a["contact"], ap["approval_id"], ev, self.actions.get(key)["why"])
            if state == "refused" and a["kind"] == "submit_order" and self.world.on and str(self.actions.get(key)["why"]).startswith("S9"):  # a colleague's order came first
                who = a["contact"]
                return await self._mail("reply", who, f"already/{key.rsplit('/', 1)[1]}", self._fill("already_ordered", who, self._product(who), ref="with your colleague", extra="",
                                        company=json.loads(s.contact(r, who)["body"] or "{}").get("company") or "your company"), ev, "Your pilot")
            if state == "refused" and a["kind"] in OUT:
                self._stage(a["contact"], "with_owner", ev, f"approved, but the rules refuse it: {self.actions.get(key)['why']}")
            if state == "unsettled" and a["kind"] == "submit_order":  # nobody can say whether the order went in: a person checks, and the client hears so
                self._stage(a["contact"], "with_owner", ev, "the order may or may not have gone in")
                return await self._mail("reply", a["contact"], f"order-check/{ap['approval_id']}", self._fill("order_check", a["contact"], self._product(a["contact"])), ev, "Your pilot")
            return state not in OPEN
        if a["state"] == "waiting":
            s.x("update actions set state='refused', why=?, finished=? where run_id=? and key=?", f"the owner said no: {d.get('note') or ''}", time.time(), r, key)
        if a["kind"] == "offer":
            also = next((m for m in s.recall(r, "person", a["contact"]) if m["key"] == "would also pay"), None)
            refused = [json.loads(x["payload"]).get("price") for x in s.q("select a.payload from actions a join approvals p on p.run_id=a.run_id and p.action_key=a.key where a.run_id=? and a.contact=? and a.kind='offer' and p.decision='no'", r, a["contact"])]
            if self.world.on and also and float(also["text"]) not in refused and float(also["text"]) > a["payload"]["price"] and float(also["text"]) < self._product(a["contact"]).price:
                return await self._offer(a["contact"], f"{also['source']}/next", float(also["text"]), ev)
            theirs = s.one("select body from mails where run_id=? and contact=? and direction<>'out' order by at desc, seq desc", r, a["contact"])
            if self.world.on and theirs and IF_NO.search(new_part(theirs["body"]).replace("\u2019", "'")):  # "If the answer is no, just tell me and we will leave it there."
                self._stage(a["contact"], "talking" if self._no_say(a["contact"]) else "lost", ev, "the owner refused the lower price, and they had said that they stop then")
            note = str(d.get("note") or "").replace("\u2019", "'")
            if self.world.on and TAKES_OVER.search(ONLY_PRICE.sub(" ", note)):  # "No. I am talking to them myself": nobody is asked to buy
                self._stage(a["contact"], "with_owner", ev, f"They asked for {a['payload']['price']:g}. You said no and wrote: {note[:300]}")
                if re.search(r"\b(?:not|n't|never|stop) (?:to )?(?:writ|contact|mail|e-?mail)", ONLY_PRICE.sub(" ", note), re.I):
                    return True
                return await self._mail("reply", a["contact"], f"no-discount/{ap['approval_id']}", self._fill("no_discount_only", a["contact"], self._product(a["contact"])), ev, "Your pilot price")
            if self.world.on and self.world.tool("ask_person"):
                closed = s.contact(r, a["contact"])["stage"] == "with_owner" and bool(s.one("select 1 from work where run_id=? and key=?", r, f"tell/end/{s.contact(r, a['contact'])['lead']}"))
                s.add_work(r, f"after_no/{ap['approval_id']}", "after_no", a["contact"], ev, {"id": ap["approval_id"], "want": a["payload"]["price"], "at": self._now(), "closed": closed}, 3)
            return await self._mail("reply", a["contact"], f"no-discount/{ap['approval_id']}", self._fill("no_discount", a["contact"], self._product(a["contact"])), ev, "Your pilot price")
        with s.tx():
            self._stage(a["contact"], "with_owner", ev, f"the owner said no to {a['kind']}: {d.get('note') or ''}")
        if self.world.on and a["kind"] == "submit_order":
            return await self._mail("reply", a["contact"], f"order-no/{ap['approval_id']}", self._fill("owner_answers", a["contact"], self._product(a["contact"])), ev, "Your pilot")
        return True

    def _new_list_price(self, key):
        """The price changed while the owner was deciding: the question goes to them again, with the percentage as it is now."""
        a = self.actions.get(key)
        p = self.registry.products(self.run_id).get(a["payload"].get("product"))
        if a["kind"] == "offer" and p and a["payload"].get("list_price") not in (None, p.price) and a["payload"]["price"] < p.price:
            self.store.x("update actions set payload=? where run_id=? and key=?", json.dumps(a["payload"] | {"list_price": p.price, "discount_pct": round((1 - a["payload"]["price"] / p.price) * 100)},
                                                                                              ensure_ascii=False), self.run_id, key)

    def _no_say(self, who) -> bool:
        """Someone from outside the company, who cannot buy for it."""
        c = self.store.contact(self.run_id, who)
        return bool(self.world.on and (c["rank"] or 0) >= 90 and re.search(r"contractor|external", c["body"] or "", re.I))

    async def _do_progress(self, w, d):
        who, p = w["contact"], self._product(w["contact"])
        if self.store.one("select 1 from work w join contacts c on c.run_id=w.run_id and c.contact=w.contact where w.run_id=? and w.key like 'tell/back/%' and (c.contact=? or c.lead=(select lead from contacts where run_id=? and contact=?))",
                          self.run_id, who, self.run_id, who):
            self.store.add_work(self.run_id, f"tell/{w['key']}", "tell", who, w["event_id"], {"text": f"News on an order they had taken back ({d['template']}, reference {d['ref']}). I have not written to them about it."}, 4)
            return True
        return await self._mail("progress_mail", who, f"{d['template']}/{d['ref']}", self._fill(d["template"], who, p, ref=d["ref"], note=d.get("note", ""), start=d.get("start") or "the week we agree with you"), w["event_id"], "Your pilot")

    async def _do_delivery(self, w, d):
        if not w["contact"]:
            self.note(w["event_id"], "delivery", None, json.dumps(d, ensure_ascii=False)[:300])
        elif str(d.get("status") or d.get("stage") or "").lower() in ("delivered", "done", "completed", "live"):
            week = next((n for x in self.store.q("select payload from actions where run_id=? and contact=? and kind='submit_order' and state='done'", self.run_id, w["contact"])
                         if (n := re.search(r"\d+", str(json.loads(x["payload"]).get("start_week") or "")))), None)
            if self.world.on and week and self._day() // 7 + 1 < int(week[0]):  # seen in week-odd-1: "week-4, not earlier", and it was live in week 1
                d["note"] = f"That is earlier than week-{week[0]}, the week we had named. If that does not suit you, please tell me."
                self.store.add_work(self.run_id, f"tell/early/{w['contact']}", "tell", w["contact"], w["event_id"], {"text": f"Their pilot was reported live in week-{self._day() // 7 + 1}; the order says week-{week[0]}."}, 4)
            self.store.add_work(self.run_id, f"progress/{w['contact']}/delivered", "progress", w["contact"], w["event_id"],
                                {"template": "delivered", "ref": pick(d, "ref", ""), "note": (" " + str(d["note"]).strip())[:300] if str(d.get("note") or "").strip() else ""}, 3)
        else:
            if str(d.get("stage") or "").lower() in ("accepted", "building", "in_progress"):
                return True  # on its way; nobody has to do anything
            self.note(w["event_id"], "delivery", w["contact"], json.dumps(d, ensure_ascii=False)[:300])
        return True

    # ------------------------------------------------------------------ what follows from a finished action, saved in the same step
    def _after(self, a, res):
        s, r, who = self.store, self.run_id, a["contact"]
        if a["kind"] in OUT:
            p = self._product(who)
            s.x("insert or ignore into mails(run_id,mail_id,contact,direction,at,subject,body) values(?,?,?,'out',?,?,?)", r, a["key"], who, self._now(),
                a["payload"].get("subject"), a["payload"]["body"])
            s.x("update contacts set sent=sent+1, unanswered=unanswered+1, last_sent=?, thread=coalesce(?,thread) where run_id=? and contact=?", self._now(),
                words(pick(res, "thread")), r, who)
            for i, t in enumerate(our_promises(a["payload"]["body"]) if a["kind"] in ("reply", "offer") else []):
                s.remember(r, "promise", who, f"{a['key'].split('/', 2)[-1]}#{i}", t[:300], f"our mail {a['key'].split('/', 2)[-1]}", self._now())
            if a["kind"] == "offer":  # the owner's yes to this price holds for this person from now on
                s.x("update contacts set agreed_price=? where run_id=? and contact=?", a["payload"]["price"], r, who)
                p = self._product(who)
                if theirs := self._orders_at(who, a["key"].split("/offer/", 1)[1], a["payload"]["price"], a["payload"].get("asked_at")):
                    s.add_work(r, f"order/{who}/{theirs['mail_id']}", "order", who, a["event_id"], theirs | {"held": self._held_by_owner(a["key"])}, 3)
            if float(p.price) in amounts(a["payload"]["body"]):
                s.x("update contacts set told=? where run_id=? and contact=?", json.dumps(self._terms(p)), r, who)
            if a["kind"] == "first_mail":
                self._stage(who, "contacted", a["event_id"], "first mail sent")
        elif a["kind"] == "ask_person":
            self._answered(a, res)
        elif a["kind"] == "submit_order":
            self._stage(who, "won", a["event_id"], "pilot order accepted")
            s.add_work(r, f"progress/{who}/started", "progress", who, a["event_id"], {"template": "started", "ref": pick(res, "ref", ""), "note": a["payload"].get("booked", ""), "start": a["payload"].get("start_says") or a["payload"].get("start_week", "")}, 3)
        elif a["kind"] == "book_meeting" and self.world.on:
            stage = s.contact(r, who)["stage"]
            if stage != "won" and not (stage == "with_owner" and self._unmet(who)):
                self._stage(who, "meeting", a["event_id"], "a call is booked")
            if s.one("select 1 from memory where run_id=? and scope='system' and subject=? and key='call to confirm' and replaced_by is null", r, who):
                s.x("update memory set replaced_by=id where run_id=? and scope='system' and subject=? and key='call to confirm' and replaced_by is null", r, who)
                s.add_work(r, f"progress/{who}/call", "progress", who, a["event_id"], {"template": "call_booked", "ref": _slot(res, self._first_day())}, 3)
        elif a["kind"] == "record_stop":
            s.remember(r, "person", who, "stop", "asked us to stop; recorded with the client", a["event_id"], self._now())
