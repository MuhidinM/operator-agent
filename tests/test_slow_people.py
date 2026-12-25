"""What practice run 2 on Sim Hours showed (25 December 2026): people answer after about 20 s, one after another, and every other call waits behind them."""
import asyncio
import json
import time

import httpx
import pytest

from market.companies import Companies
from operator_agent.desk import Desk
from operator_agent.executor import Operator
from operator_agent.relay import whole
from operator_agent.world import WorldError
from tests.test_companies import Model
from tests.test_second_review import event, mail


def desk(slow=0.3):
    """A market that works through one call at a time."""
    d, log, line = Desk("http://m", "t"), [], asyncio.Lock()
    d.tools = {n: {} for n in ("crm_list_leads", "crm_upsert_lead", "world_channel_send", "ask_person", "crm_get_lead")}

    async def rpc(method, params=None, **_):
        async with line:
            log.append((params["name"], params["arguments"].get("persona_id")))
            await asyncio.sleep(slow if params["name"] == "ask_person" else 0)
        return {"structuredContent": {"reply": "yes"}}
    d._rpc = rpc
    return d, log


async def put(d, rank, who):
    async with d.turn(rank):
        return await d.call("ask_person", seconds=2, person=who, question="?")


def test_the_urgent_question_goes_first_and_other_calls_do_not_time_out():
    async def f():
        d, log = desk()
        asks = [asyncio.create_task(put(d, 2, "a")), asyncio.create_task(put(d, 2, "b")), asyncio.create_task(put(d, 0, "order"))]
        await asyncio.sleep(0.05)
        t = time.monotonic()
        await d.raw("crm_get_lead", {}, seconds=0.1)  # its own time starts when it can go out
        assert 0.15 < time.monotonic() - t < 0.4
        await asyncio.gather(*asks)
        assert log == [("ask_person", "a"), ("crm_get_lead", None), ("ask_person", "order"), ("ask_person", "b")]
    asyncio.run(f())


def test_small_talk_waits_while_an_event_is_worked_on():
    async def f():
        d, log = desk(0.01)
        d.at_work(True)
        a = asyncio.create_task(put(d, 2, "a"))
        await put(d, 0, "order")
        assert log == [("ask_person", "order")]
        d.at_work(False)
        await a
    asyncio.run(f())


def test_a_question_given_up_blocks_nobody():
    async def f():
        d, log = desk(5)
        a, b = asyncio.create_task(put(d, 2, "a")), asyncio.create_task(put(d, 2, "b"))
        await asyncio.sleep(0.05)
        b.cancel(), a.cancel()
        await asyncio.gather(a, b, return_exceptions=True)
        assert not d.asking and not d.others
        d2, _ = desk(0.01)
        d2.until = 0
        assert (await d2.raw("crm_get_lead", {}))["reply"]
    asyncio.run(f())


@pytest.fixture
def slow_people(monkeypatch):
    """Every answer takes longer than the event has time for."""
    call = Desk.call

    async def slowly(self, role, seconds=8.0, **a):
        if role == "ask_person":
            await asyncio.sleep(4)
        return await call(self, role, seconds, **a)
    event = Operator._event

    async def short(self, event_id, kind, virtual_now, payload, seconds):
        return await event(self, event_id, kind, virtual_now, payload, 3.0)
    monkeypatch.setattr(Desk, "call", slowly)
    monkeypatch.setattr(Operator, "_event", short)


def test_a_late_answer_is_kept_and_the_order_goes_in(rig, go, slow_people):
    r = rig(kind=Companies, llm=Model())

    async def f():
        await r.open()
        a = await event(r, 1, "mail.received", mail("q1_cto", "Ready to book a call and order the pilot."), "2027-01-04T09:00:00+00:00")
        for n in range(2, 6):
            if r.market.orders:
                break
            await asyncio.sleep(2)
            await event(r, n, "tick", {"day": n}, f"2027-01-0{n + 3}T09:00:00+00:00")
        return a
    assert go(f())["status"] == "deferred"  # said openly: not finished yet
    assert len(r.market.orders) == 1
    assert not r.store.q("select key from actions where kind='ask_person' and state='unsettled'")


def test_a_deferred_event_that_comes_again_is_time_for_what_was_left(rig, go):
    class Down(Companies):
        down = True

        def t_crm_record_opt_out(self, **a):
            if self.down:
                from market.market import Lost
                raise Lost("before")
            return super().t_crm_record_opt_out(**a)
    r = rig(kind=Down, llm=Model())

    async def f():
        await r.open()
        body = mail("q1_cto", "Please take me off your list.")
        first = await event(r, 1, "mail.received", body, "2027-01-05T09:00:00+00:00")
        assert first["status"] == "deferred"
        assert await event(r, 1, "mail.received", body, "2027-01-05T09:00:00+00:00") == first  # sent again by the network: the first answer
        r.market.down = False
        later = await event(r, 1, "mail.received", body, "2027-01-06T09:00:00+00:00")
        assert later["event_id"] == first["event_id"] and later["status"] == "handled"
        assert await event(r, 1, "mail.received", body, "2027-01-06T09:00:00+00:00") == later
    go(f())
    assert list(r.market.recorded) == ["q1_cto"] and len(r.store.q("select 1 from mails where direction='in'")) == 1


def test_the_teams_suggested_question_is_asked(rig, go, monkeypatch):
    listed = Desk.d_list_prospects

    async def with_a_hint(self, end, **a):
        v = await listed(self, end, **a)
        for t in self.team.values():
            t["ask"] = ["What does this market test?"]
        next(iter(self.people.values()))["ask"] = ["What slows your team down?", "Who signs?"]
        return v
    monkeypatch.setattr(Desk, "d_list_prospects", with_a_hint)
    r = rig(kind=Companies, llm=Model())
    go(r.week(4))
    said = [t["text"] for t in r.market.talk if t["kind"] == "asked directly"]
    assert sum("What does this market test?" in t for t in said) == len(r.market.d["team"]) and sum("Who signs?" in t for t in said) == 1


def test_no_fraction_leaves_us(rig, go):
    assert whole({"usage": {"cost_usd": 0.0, "x": [1.5, 2]}, "ok": True}) == {"usage": {"cost_usd": 0, "x": ["1.5", 2]}, "ok": True}
    r = rig(kind=Companies, llm=Model())

    async def f():
        await r.open()
        return await event(r, 1, "mail.received", mail("q1_cto", "How do you test a change?"), "2027-01-05T09:00:00+00:00")
    a = go(f())
    r.store.x("insert into costs(run_id,event_id,at,agent,model,usd,seconds) values((select run_id from runs),'e1',0,'x','m',0.0123,1)")
    assert ".0" not in json.dumps(a["usage"]) and a["usage"]["cost_usd"] == 0


@pytest.mark.parametrize("answers", [True, False])
def test_two_stops_still_reach_the_clients_list(rig, go, answers):
    """Practice run 3: p2 said stop when we asked a question, and again by mail, before the first one was written to the list."""
    class Down(Companies):
        down = True

        def t_crm_record_opt_out(self, **a):
            if self.down:
                from market.market import Lost
                raise Lost("before")
            return super().t_crm_record_opt_out(**a)
    r = rig(kind=Down, llm=Model())

    async def f():
        await r.open()
        await event(r, 1, "tick", {"day": 1}, "2027-01-05T08:00:00+00:00")
        if answers:
            op = r.front.operators["r1"] if hasattr(r.front, "operators") else next(iter(vars(r.front)["ops"].values()))
            with r.store.tx():
                op._stop_contact("q1_cto", "x1", "asked to stop when we asked them a question")
        else:
            await event(r, 2, "mail.received", mail("q1_cto", "Please take me off your list."), "2027-01-05T09:00:00+00:00")
        await event(r, 3, "mail.received", mail("q1_cto", "Please do not contact me again."), "2027-01-05T10:00:00+00:00")
        r.market.down = False
        await event(r, 4, "tick", {"day": 2}, "2027-01-06T09:00:00+00:00")
    go(f())
    assert "q1_cto" in r.market.recorded


def test_one_hung_connection_does_not_put_the_event_off(rig, go, monkeypatch):
    """Practice run 4: the first connection hung, and the first mail was answered "deferred" with 35 s to spare."""
    opened, tries = Desk.open, []

    async def once_dead(self, *a, **k):
        tries.append(1)
        if len(tries) == 1:
            raise WorldError("no answer to tools/list", "down")
        return await opened(self, *a, **k)
    monkeypatch.setattr(Desk, "open", once_dead)
    r = rig(kind=Companies, llm=Model())

    async def f():
        await r.open()
        return await event(r, 1, "mail.received", mail("q1_cto", "How do you test a change?"), "2027-01-05T09:00:00+00:00")
    assert go(f())["status"] == "handled" and len(tries) == 2


def test_a_connection_that_never_came_about_is_no_maybe():
    async def f():
        def never(request):
            raise httpx.ConnectTimeout("hung")
        d = Desk("http://m", "t", httpx.MockTransport(never))
        d.tools = {"x": {}}
        with pytest.raises(WorldError) as e:
            await d.raw("x", {})
        assert e.value.kind == "down"
        assert Desk("http://m", "t").http.timeout.connect == 3.0
    asyncio.run(f())
