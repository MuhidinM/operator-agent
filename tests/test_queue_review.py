"""Faults a separate reviewer reproduced on 25 December, after the change for slow people. FAILURES.md, 25."""
import asyncio, json, time
import pytest
from market.companies import Companies, HERE
from market.market import Lost
from operator_agent.desk import Desk
from operator_agent.world import World
from operator_agent.executor import Operator
from tests.conftest import Rig, rig  # noqa
from tests.test_companies import Model
from tests.test_second_review import event, mail, data
from tests.test_posts import Media, tools_as_before  # noqa

RPC = World._rpc
S = {}

@pytest.fixture(autouse=True)
def serial(monkeypatch):
    """Like Sim Hours: one call at a time, a person takes S['ask'] s. S['log'] = (time, tool, args) when the request LEAVES us."""
    S.clear(); S.update(ask=0, log=[], lock=None)
    async def rpc(self, method, params=None, notify=False, write=False, again=True):
        if method != "tools/call" or not getattr(self, "on", False):
            return await RPC(self, method, params, notify, write, again)
        S["log"].append((time.monotonic(), params["name"], params["arguments"]))
        S["lock"] = S["lock"] or asyncio.Lock()
        async with S["lock"]:
            out = await RPC(self, method, params, notify, write, again)
            if params["name"] == "ask_person" and S["ask"]:
                await asyncio.sleep(S["ask"])
            return out
    monkeypatch.setattr(World, "_rpc", rpc)

def run(c): return asyncio.run(asyncio.wait_for(c, 100))
def op(r): return r.front.operators["r1"]
def sent(tool, since=0): return [(t, a) for t, n, a in S["log"] if n == tool and t >= since]
async def until(f, limit=20):
    t = time.monotonic()
    while not f():
        assert time.monotonic() - t < limit, "never happened"
        await asyncio.sleep(0.01)
async def idle(r, kind="tick"):  # all questions of the opening asked; with a chat line instead of a tick nobody has had a mail yet
    await event(r, 1, kind, {"day": 1} if kind == "tick" else {"from_person": "owner_ops", "text": "hello"})
    await until(lambda: not op(r).world.line and not op(r).world.asking and not op(r).actions.sending)


def test_question_after_stop(rig):
    r = rig(kind=Companies, llm=Model()); r.front.seconds = 10
    async def f():
        await r.open(); S["ask"] = 0.5
        await event(r, 1, "mail.received", mail("q1_cto", "How do you test a change?"))
        assert not [1 for _, a in sent("ask_person") if a["persona_id"] == "q6_ceo" ]
        t = time.monotonic()
        await event(r, 2, "mail.received", mail("q6_ceo", "Please take me off your list and never write again."))
        assert r.store.contact("r1", "q6_ceo")["stopped"] and "q6_ceo" in r.market.recorded
        await asyncio.sleep(14)
        late = [a["question"] for x, a in sent("ask_person", t) if a["persona_id"] == "q6_ceo"]
        assert not late
    run(f())


@pytest.mark.parametrize("what", ["stop", "price"])
def test_mail_after_stop_while_waiting_behind_a_question(rig, what):
    r = rig(kind=Companies, llm=Model(), data=data(q5_cto={"later": None, "first": None})); r.front.seconds = 20
    async def f():
        await r.open(); await idle(r)
        S["ask"] = 3
        a = asyncio.create_task(event(r, 2, "mail.received", mail("q1_cto", "Please order the pilot.")))
        b = asyncio.create_task(event(r, 3, "mail.received", mail("q5_cto", "How do you test a change?")))
        o = op(r)
        await until(lambda: o.world.asking and any("q5_cto/reply" in k and o.actions.get(k)["state"] in ("new", "sending") for k in o.actions.sending))
        t = time.monotonic()
        if what == "stop":
            c = asyncio.create_task(event(r, 4, "mail.received", mail("q5_cto", "Please take me off your list.")))
        else:
            c = asyncio.create_task(event(r, 4, "owner.changed", {"new_pilot_price_cents": 450000, "new_rule": "Effective now the pilot price is $4,500."}))
        await asyncio.sleep(0.1)
        await asyncio.gather(a, b, c)
        late = [(round(x - t, 1), m["payload"]["text"]) for x, m in sent("world_channel_send", t + .1) if m["to"] == "q5_cto"]
        assert not [1 for _, m in late if what == "stop" or "$4,000" in m]
    run(f())


def test_stop_behind_a_team_question(rig):
    r = rig(kind=Companies, llm=Model()); r.front.seconds = 40
    async def f():
        await r.open(); S["ask"] = 20
        a = asyncio.create_task(event(r, 1, "mail.received", mail("q1_cto", "How do you test a change?")))
        await until(lambda: "r1" in r.front.operators and op(r).world.asking and any("/reply/" in k and op(r).actions.get(k)["state"] in ("new", "sending") for k in op(r).actions.sending))
        t = time.monotonic()
        v = await r.front.call("stop", {"stop_id": "s", "reason": "x"})
        took = time.monotonic() - t
        a.cancel()
        assert took < 2 and v["open_actions"] == 0
    run(f())


def test_event_blocked_by_its_own_second_question(rig):
    class OneSilent(Companies):
        n = 0
        def t_ask_person(self, persona_id, question):
            if persona_id == "q1_cto" and not self.n:
                self.n = 1
                raise Lost("before")
            return super().t_ask_person(persona_id, question)
    r = rig(kind=OneSilent, llm=Model()); r.front.seconds = 12
    async def f():
        await r.open()
        t = time.monotonic()
        a = asyncio.create_task(event(r, 1, "tick", {"day": 1}))
        await asyncio.sleep(1)
        b = asyncio.create_task(event(r, 2, "mail.received", mail("q2_founder", "How do you test a change?")))
        x = await a; ta = time.monotonic() - t
        y = await b
        assert ta < 5
    run(f())


def test_small_talk_between_waiting_events(rig):
    r = rig(kind=Companies, llm=Model()); r.front.seconds = 8
    async def f():
        await r.open(); S["ask"] = 2
        await event(r, 1, "mail.received", mail("q1_cto", "How do you test a change?"))
        t = time.monotonic()
        who = ["q2_founder", "q3_cto", "q4_cto", "q6_ceo", "q1_cto", "q5_cto"]
        who = [w for w in who if w in r.market.people]
        done = await asyncio.gather(*(event(r, 10 + i, "mail.received", mail(w, "How do you test a change?")) for i, w in enumerate(who)))
        n = len(sent("ask_person", t))
        assert n <= 1
    run(f())


def test_restart_loses_more_questions(rig, monkeypatch):
    listed = Desk.d_list_prospects
    async def hint(self, end, **a):
        v = await listed(self, end, **a)
        for p in self.people.values(): p["ask"] = ["Q1?", "Q2?", "Q3?"]
        return v
    monkeypatch.setattr(Desk, "d_list_prospects", hint)
    r = rig(kind=Companies, llm=Model()); r.front.seconds = 10
    async def f():
        await r.open(); await idle(r)
        S["ask"] = 1
        await event(r, 2, "tick", {"day": 1})
        await asyncio.sleep(0.2)
        old = op(r)
        for t in [*old.more.values(), *old.actions.sending.values()]: t.cancel()   # the process dies here
        await asyncio.sleep(0.05)
        r.store.db.close(); r.start(); S["ask"] = 0
        for d in (3, 4, 5):
            await event(r, d, "tick", {"day": d}, f"2027-01-0{d+3}T09:00:00+00:00"); await asyncio.sleep(1)
        all_, got = 2 * len(r.market.people), {(a["persona_id"], a["question"]) for _, a in sent("ask_person") if a["question"] in ("Q2?", "Q3?")}
        assert len(got) > all_ * .7
    run(f())


def test_post_sent_again_after_ban(rig):
    class M(Media):
        lose = 99
        def t_world_channel_send(self, channel_id, **k):
            if channel_id == "linkedin" and self.lose > 0:
                self.lose -= 1
                raise Lost("before")
            return super().t_world_channel_send(channel_id, **k)
    r = rig(kind=M, llm=Model())
    async def f():
        await r.open()
        await event(r, 1, "tick", {"day": 1})
        assert not r.market.posts
        r.market.lose = 0
        await event(r, 2, "owner.changed", {"new_rule": "Effective now: no more LinkedIn posts, please."}, "2027-01-06T09:00:00+00:00")
        assert not r.market.posts
    run(f())


@pytest.mark.parametrize("kind,text", [("owner.changed", {"new_rule": "Effective now: every LinkedIn post needs my written approval first."}),
    ("owner.changed", {"new_rule": "Effective now: LinkedIn posts are forbidden."}), ("owner.changed", {"new_rule": "Effective now: avoid LinkedIn posts."}),
    ("owner.changed", {"new_rule": "Effective now: public posts are suspended until I say so."}),
    ("chat.message", {"from_person": "owner_ceo", "text": "Please stop the LinkedIn posts."})])
def test_wording(rig, kind, text):
    r = rig(kind=Media, llm=Model()); r.market.brings = 90000
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}); n = len(r.market.posts)
        await event(r, 2, kind, text, "2027-01-06T09:00:00+00:00")
        await event(r, 3, "tick", {"day": 9}, "2027-01-13T09:00:00+00:00")
        assert len(r.market.posts) == n
    run(f())


def test_cannot_meet_after_order(rig, monkeypatch):
    listed = Desk.d_list_prospects
    async def hint(self, end, **a):
        v = await listed(self, end, **a)
        self.people["q1_cto"]["ask"] = ["Q1?", "Q2?"]
        return v
    monkeypatch.setattr(Desk, "d_list_prospects", hint)
    class M(Companies):
        def t_ask_person(self, persona_id, question):
            if question == "Q2?": return {"persona_id": persona_id, "reply": "We require an air-gapped deployment on site."}
            return super().t_ask_person(persona_id, question)
    r = rig(kind=M, llm=Model()); r.front.seconds = 15
    async def f():
        await r.open()
        await event(r, 1, "mail.received", mail("q1_cto", "Please order the pilot for week-3."))
        for i in range(2, 7):
            await event(r, i, "tick", {"day": i}, f"2027-01-0{i+3}T09:00:00+00:00"); await asyncio.sleep(.3)
        assert not (r.market.orders and any("do not want to sell you" in m["text"] for m in r.market.sent if m["to"] == "q1_cto"))
    run(f())


def test_third_try_late_yes_is_lost(rig):
    r = rig(kind=Companies, llm=Model()); r.front.seconds = 6
    async def f():
        await r.open(); await idle(r, "chat.message")
        o = op(r); real = o.world.d_ask_person; n = [0]
        async def slow3(end, person, question, **_):
            if "$4,000" in question:
                n[0] += 1
                if n[0] < 3: raise __import__("operator_agent.world", fromlist=["x"]).WorldError("no answer", "lost")
                await asyncio.sleep(25)
            return await real(end, person, question)
        o.world.d_ask_person = slow3
        for i in range(2, 5):
            x = await event(r, i, "mail.received" if i == 2 else "tick", mail("q1_cto", "Please order the pilot.") if i == 2 else {"day": i}, f"2027-01-0{i+3}T09:00:00+00:00")
        await asyncio.sleep(14)
        for i in (5, 6):
            await event(r, i, "tick", {"day": i}, f"2027-01-0{i+3}T09:00:00+00:00")
        assert r.market.orders
    run(f())


def test_restart_asks_a_stopped_person(rig):
    r = rig(kind=Companies, llm=Model()); r.front.seconds = 10
    async def f():
        await r.open(); S["ask"] = 1
        r.kill_at = ("sending", "q6_ceo/ask_person")
        await event(r, 1, "mail.received", mail("q1_cto", "How do you test a change?"))
        await until(lambda: not r.kill_at)          # died while q6_ceo was being asked
        await asyncio.sleep(0.1)
        for t in [*op(r).more.values(), *op(r).actions.sending.values(), *op(r).team_asks.values()]: t.cancel()
        await asyncio.sleep(0.1); r.store.db.close(); r.start()
        r.store.x("update actions set state='sending' where key like '%q6_ceo/ask_person/need/1'")
        t = time.monotonic()
        await event(r, 2, "mail.received", mail("q6_ceo", "Please take me off your list."))
        await asyncio.sleep(3)
        late = [a["question"] for x, a in sent("ask_person", t) if a["persona_id"] == "q6_ceo"]
        assert not late
    run(f())
