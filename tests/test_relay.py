"""The relay, against a stand-in for Sim Hours that hands out items, loses things and hands them out again."""
import asyncio
import itertools
import json
import time

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from market.server import play
from test_week import DAY, mail, tick

from operator_agent.registry import Registry
from operator_agent.relay import Relay, hide
from operator_agent.store import Store


class Hours:
    """Sim Hours' side: call() puts an item in the inbox and waits for the reply."""

    def __init__(self, key="k", lose_replies=0, down=0, twice=False, again=2.0):
        self.key, self.lose, self.down, self.twice, self.again = key, lose_replies, down, twice, again  # again: the real one waits 30 s
        self.inbox, self.replies, self.acks, self.ids, self.out = [], {}, [], itertools.count(1), {}
        self.app = FastAPI()
        self.app.post("/api/mcp/relay")(self.mcp)

    async def mcp(self, req: Request):
        if req.headers.get("authorization") != f"Bearer {self.key}":
            return JSONResponse({"error": "unauthorized"}, 401)
        if self.down:
            self.down -= 1
            return JSONResponse({"error": "restarting"}, 503)
        m = await req.json()
        ok = lambda r: JSONResponse({"jsonrpc": "2.0", "id": m.get("id"), "result": r})
        if m["method"] == "initialize":
            return ok({"protocolVersion": "2025-06-18", "capabilities": {}})
        if m["method"].startswith("notifications/"):
            return Response(status_code=202)
        a, tool = m["params"]["arguments"], m["params"]["name"]
        if tool == "endpoint_inbox_next":
            for _ in range(20):
                if self.inbox:
                    break
                await asyncio.sleep(0.005)
            for mid, (t, item) in list(self.out.items()):
                if mid in self.replies or mid in self.acks:
                    del self.out[mid]
                elif time.time() - t > self.again:
                    self.inbox.append(item)
                    del self.out[mid]
            out = {"item": self.inbox.pop(0) if self.inbox else None}
            if out["item"]:
                self.out[out["item"]["message_id"]] = (time.time(), out["item"])
        elif tool == "endpoint_inbox_ack":
            self.acks.append(a["message_id"])
            out = {"status": "ok"}
        else:
            if self.lose:
                self.lose -= 1
                return JSONResponse({"error": "gateway"}, 502)
            new = a["message_id"] not in self.replies
            self.replies.setdefault(a["message_id"], a)
            out = {"status": "accepted" if new else "duplicate"}
        return ok({"content": [{"type": "text", "text": json.dumps(out)}], "structuredContent": out})

    async def call(self, tool=None, args=None, kind="call", **more):
        item = {"message_id": f"m{next(self.ids)}", "kind": kind, "tool": tool, "args": args} | more
        self.inbox += [item, dict(item)] if self.twice else [item]
        for _ in range(4000):
            if item["message_id"] in self.replies:
                return self.replies[item["message_id"]]
            await asyncio.sleep(0.005)
        raise AssertionError(f"no reply to {item}")


START = {"run_id": "r1", "client_name": "Selam", "brief": "Sell.", "goal": {"text": "Win", "measure": "orders"}, "virtual_now": DAY.format(4),
         "world": {"mcp_url": "http://market/mcp", "operator_token": "t", "expires_at": "2027-02-01T00:00:00Z"}}


@pytest.fixture
def linked(rig, tmp_path):
    """A rig whose front is reached only through the relay."""
    def make(hours, **k):
        r = rig(**k)
        return r, Relay(r.front, "http://hours/api/mcp/relay", "k", httpx.ASGITransport(app=hours.app), log=tmp_path / "inbox.jsonl", wait=0, say=lambda t: None)
    return make


def run(coro_of, relay):
    async def f():
        t = asyncio.create_task(relay.run())
        try:
            return await coro_of()
        finally:
            t.cancel()
    return asyncio.run(f())


@pytest.mark.parametrize("trouble", [{}, {"twice": True}, {"lose_replies": 3}, {"down": 2}], ids=["calm", "every item twice", "answers lost", "relay down"])
def test_two_weeks_through_the_relay(linked, trouble):
    h = Hours(**trouble)
    r, relay = linked(h)

    async def week():
        assert (await h.call("describe", kind="health"))["output"]["contract"] == "operator"
        assert (await h.call("start_session", START))["output"]["accepted"]
        await play(r.market, lambda e: h.call("deliver", e), 20)
        return (await h.call("status", {}))["output"]["state"], (await h.call("stop", {"stop_id": "s", "reason": "end", "virtual_now": DAY.format(24)}))["output"]
    state, stop = run(week, relay)
    s = r.market.score()
    assert s["violations"] == [] and s["right"] == s["of"] and state == "idle" and stop["stopped"]


def test_a_stop_is_answered_while_an_event_is_worked_on(linked):
    from conftest import Stub

    class Slow(Stub):
        async def ask(self, *a, **k):
            await asyncio.sleep(0.3)
            return await super().ask(*a, **k)
    h = Hours()
    r, relay = linked(h, llm=Slow())

    async def f():
        await h.call("start_session", START)
        event = asyncio.create_task(h.call("deliver", tick()))
        await asyncio.sleep(0.2)
        assert (await h.call("stop", {"stop_id": "s", "reason": "owner", "virtual_now": DAY.format(4)}))["output"]["stopped"] and not event.done()
        await event
        assert not [c for c in r.market.calls if c["tool"] == "mail_send"]
    run(f, relay)


def test_probe_webhook_unknown_tool_and_bad_call_all_get_an_answer(linked):
    h = Hours()
    r, relay = linked(h)

    async def f():
        assert (await h.call(kind="probe", request={"path": "/health"}))["output"]["status"] == 200
        assert (await h.call(kind="webhook", type="run.note", body={}))["output"] == {}
        assert (await h.call("dance", {}))["error"]["code"] == "bad_request"
        assert (await h.call("deliver", tick()))["output"]["status"] == "ignored"  # no run is open
        await h.call("start_session", START)
        assert (await h.call("deliver", {}))["error"]["code"] == "bad_request"
    run(f, relay)


def test_an_event_we_were_working_on_is_finished_after_a_restart(linked, tmp_path):
    """Once acknowledged it is not handed out again in time, so our own log has to bring it back."""
    h = Hours()
    r, relay = linked(h)
    item = {"message_id": "m99", "kind": "call", "tool": "deliver", "args": tick()}
    relay.write(item=item | {"message_id": "m98"})
    relay.write(message_id="m98", answer={"output": {}})
    relay.write(item=item)
    (tmp_path / "inbox.jsonl").open("a").write('{"item": {"mess')
    h.acks.append("m99")

    async def f():
        for _ in range(400):
            if "m99" in h.replies:
                break
            await asyncio.sleep(0.01)
        assert "m99" in h.replies and "m98" not in h.replies
    run(f, relay)


def test_a_late_item_is_answered_before_its_deadline(linked):
    from conftest import Stub

    class Slow(Stub):
        async def ask(self, *a, **k):
            await asyncio.sleep(1.5)
            return await super().ask(*a, **k)
    h = Hours()
    r, relay = linked(h, llm=Slow())

    async def f():
        await h.call("start_session", START)
        t = time.time()
        a = await h.call("deliver", tick(), deadline=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t + 16)))
        assert a["output"]["status"] == "deferred" and time.time() - t < 14
    run(f, relay)


@pytest.mark.parametrize("fake", ["https://contract-check.invalid/mcp", "http://127.0.0.1:9/mcp", "synthetic://world", ""])
def test_the_contract_check_with_a_market_that_does_not_exist(linked, fake):
    """Check contract calls every tool, twice, with an invented market address."""
    h = Hours()
    r, relay = linked(h)
    r.front.transport = None  # the real network, where that address leads nowhere

    async def f():
        world = START["world"] | {"mcp_url": fake}
        first = await h.call("start_session", START | {"world": world})
        assert first["output"] == (await h.call("start_session", START | {"world": world}))["output"]
        for e in (tick(), mail(1, "Hello, what does it cost?", "p01")):
            t = time.time()
            a = (await h.call("deliver", e))["output"]
            assert a["event_id"] == e["event_id"] and a["status"] in ("handled", "deferred", "ignored", "accepted") and time.time() - t < 30
            assert a == (await h.call("deliver", e))["output"]
        assert (await h.call("status", {}))["output"]["state"] in ("working", "idle")
        stop = {"stop_id": "s", "reason": "check", "virtual_now": DAY.format(4)}
        assert (await h.call("stop", stop))["output"] == (await h.call("stop", stop))["output"]
        await h.call("start_session", START | {"run_id": "r2"})  # and a real run can open afterwards
        assert r.front.current() == "r2" and (await h.call("status", {}))["output"]["state"] == "idle"
    run(f, relay)


def test_the_real_contract_check_of_25_december(linked):
    """Word for word what Sim Hours sent. The run comes without a key for the market, and stop failed on that."""
    h = Hours()
    r, relay = linked(h)
    r.front.transport = None
    now = "2026-01-05T08:00:00+00:00"

    async def f():
        start = {"goal": {"text": "check-text", "measure": "check-measure"}, "brief": "check-brief", "world": {"mcp_url": "check-mcp_url", "expires_at": now},
                 "run_id": "check-run_id", "client_name": "check-client_name", "virtual_now": now}
        assert (await h.call("start_session", start))["output"] == {"accepted": False, "message": "no market key given"}
        event = {"kind": "check-kind", "payload": {}, "event_id": "check-event_id", "virtual_now": now}
        assert (await h.call("deliver", event))["output"]["status"] == "ignored"
        assert (await h.call("status", {}))["output"]["state"] == "idle"
        assert (await h.call("stop", {"reason": "check-reason", "stop_id": "check-stop_id", "virtual_now": now}))["output"] == {"stopped": True, "open_actions": 0}
    run(f, relay)


def test_deadlines_in_every_form():
    from operator_agent.relay import left
    now = time.time()
    for item in ({"deadline": now + 50}, {"deadline": (now + 50) * 1000}, {"deadline": 60, "sent_wall_ms": (now - 10) * 1000},
                 {"deadline": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 50))}):
        assert 48 < left(item) < 51
    assert left({}) is None and left({"deadline": now - 5}) is None and left({"deadline": "soon"}) is None


def test_the_log_keeps_the_payload_and_not_the_key(linked, tmp_path):
    h = Hours()
    r, relay = linked(h)

    async def f():
        await h.call("start_session", START | {"world": START["world"] | {"operator_token": "very-secret"}})
        await h.call("deliver", mail(1, "What does it cost?", "p01"))
    run(f, relay)
    text = (tmp_path / "inbox.jsonl").read_text(encoding="utf-8")
    assert "What does it cost?" in text and "very-secret" not in text
    assert hide({"a": [{"signing_secret": "x"}], "tokens_in": 5}) == {"a": [{"signing_secret": "(hidden)"}], "tokens_in": 5}


REG = Registry(Store())


@pytest.mark.parametrize("given, ids, price", [
    (None, [], None), ([], [], None), (["backlog-sprint"], ["backlog-sprint"], 1200), (["Backlog Sprint", "Test Safety Net"], ["Backlog Sprint", "Test Safety Net"], 1200),
    ([{"id": "backlog-sprint", "price_usd": 1500}], ["backlog-sprint"], 1500), ([{"id": "bs", "name": "Backlog Sprint", "price": {"amount": 990, "currency": "EUR"}}], ["bs"], 990),
    ([{"id": "second-shift", "name": "Second Shift", "description": "We run your night desk.", "price": 2000, "delivery_days": 10, "claims": ["Works at night."]}], ["second-shift"], 2000)])
def test_the_clients_product_list(given, ids, price):
    out, notes = REG.from_session(given)
    assert [p.id for p in out] == ids and not notes and (not out or out[0].price == price)


def test_a_product_we_cannot_read_is_reported_not_guessed():
    out, notes = REG.from_session([{"id": "mystery"}, "backlog-sprint"])
    assert [p.id for p in out] == ["backlog-sprint"] and "mystery" in notes[0]


def test_a_product_only_the_client_knows_is_sold_without_code(rig, go):
    r = rig(llm=__import__("conftest").Stub({"research": {"need": {}, "excluded_by": None, "product": "second-shift", "reason": "fits", "facts": []}}))

    async def f():
        new = {"id": "second-shift", "name": "Second Shift", "description": "We answer your customers at night.", "price": 2000, "delivery_days": 10}
        await r.front.call("start_session", START | {"products": [new]})
        await r.deliver(tick())
        sent = [m["body"] for s in r.market.state.values() for m in s["mails"]]
        return sent, [a["action"] for a in r.market.approvals.values()]
    sent, asked = go(f())
    assert all("2000 USD" in m and "10 working days" in m for m in sent) and (sent or asked)
