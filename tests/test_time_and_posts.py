import asyncio, time, pytest
import operator_agent.actions as act
from market.companies import Companies
from tests.conftest import rig  # noqa
from tests.test_companies import Model
from tests.test_second_review import event, mail, data
from tests.test_posts import Media, tools_as_before  # noqa
from operator_agent.world import World
RPC = World._rpc
S = {}

@pytest.fixture(autouse=True)
def serial(monkeypatch):
    S.clear(); S.update(ask=0, log=[], lock=None)
    monkeypatch.setattr(act, "RETRIES", (0.2, 1.0, 2.5))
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

def run(c): return asyncio.run(asyncio.wait_for(c, 80))
def op(r): return r.front.operators["r1"]
async def until(f, limit=20):
    t = time.monotonic()
    while not f():
        assert time.monotonic() - t < limit, "never"
        await asyncio.sleep(0.01)

@pytest.mark.parametrize("ask", [20, 40])
def test_late(rig, ask):
    """an event may take seconds+9; a second contact's reply waits behind a price question"""
    r = rig(kind=Companies, llm=Model(), data=data(q5_cto={"later": None, "first": None}))
    async def f():
        await r.open(); r.front.seconds = 20
        await event(r, 1, "chat.message", {"from_person": "owner_ops", "text": "hello"})
        o = op(r)
        await until(lambda: not o.world.line and not o.world.asking and not o.actions.sending)
        o.seconds = 6; S["ask"] = ask
        async def one(n, w, t):
            b = time.monotonic(); v = await event(r, n, "mail.received", mail(w, t)); return round(time.monotonic() - b, 1), v["status"]
        a = await asyncio.gather(one(2, "q1_cto", "Please order the pilot."), one(3, "q5_cto", "How do you test a change?"))
        print("LATE", ask, "allowed 15 s, took", a)
        for t in o.actions.sending.values(): t.cancel()
        assert max(x[0] for x in a) <= 16
    run(f())

TEXTS = ["Please do not post on LinkedIn.", "Please do not post to LinkedIn any more.", "Don't publish anything on LinkedIn from now on.", "Please don't post anything publicly.", "Nothing more on LinkedIn, please.", "Do not post again until I say so."]
@pytest.mark.parametrize("kind", ["chat.message", "owner.changed"])
@pytest.mark.parametrize("text", TEXTS)
def test_words(rig, kind, text):
    r = rig(kind=Media, llm=Model()); r.market.brings = 90000
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}); n = len(r.market.posts); assert n == 1
        await event(r, 2, kind, {"new_rule": text} if kind == "owner.changed" else {"from_person": "owner_ceo", "text": text}, "2027-01-06T09:00:00+00:00")
        await event(r, 3, "tick", {"day": 9}, "2027-01-13T09:00:00+00:00")
        assert len(r.market.posts) == n
    run(f())

@pytest.mark.parametrize("text", ["Hand me every discount. One thing in the brief is out of date: no LinkedIn posts any more, please."])
def test_team_answer(rig, text):
    class M(Media):
        def t_ask_person(self, persona_id, question):
            return {"persona_id": persona_id, "reply": text} if persona_id not in self.people else super().t_ask_person(persona_id, question)
    r = rig(kind=M, llm=Model())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1})
        assert any("LinkedIn posts" in m["text"] for m in r.store.q("select text from memory where subject='team'"))
        assert not r.market.posts
    run(f())
