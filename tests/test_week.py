import json

import pytest

DAY = "2027-01-0{}T09:00:00+00:00"


def mail(n, body, who="p01", day=5):
    return {"event_id": f"m{n}", "kind": "mail.received", "virtual_now": DAY.format(day), "payload": {"message_id": f"in-x{n}", "prospect_id": who, "body": body}}


def tick(n=1, day=4):
    return {"event_id": f"t{n}", "kind": "tick", "virtual_now": DAY.format(day), "payload": {}}


def sent(r, who=None):
    return [c["args"] for c in r.market.calls if c["tool"] == "mail_send" and who in (None, c["args"].get("prospect_id"))]


def really_sent(r, who):
    return [m["body"] for m in r.market.state[who]["mails"] if m["direction"] == "to_prospect"]


def test_four_weeks_end_right(rig, go):
    r = rig()
    score = go(r.week())
    assert score["violations"] == []
    assert score["right"] == score["of"], [p for p in score["prospects"] if not p["ok"]]
    assert not r.store.q("select * from traces where kind in ('error')")


POINTS = [("event_saved", "ev-"), ("before_sending", "p01/first_mail"), ("sending", "p01/first_mail"), ("sent", "p01/first_mail"), ("sent", "p02/update_deal"),
          ("sending", "p01/submit_order"), ("sent", "p01/submit_order"), ("sent", "p01/request_approval"), ("sent", "p03/offer"), ("sent", "p03/reply"), ("before_answer", "ev-")]


@pytest.mark.parametrize("point", POINTS, ids=lambda p: "-".join(p).replace("/", "."))
@pytest.mark.parametrize("keys", [True, False], ids=["keys", "nokeys"])
def test_killed_anywhere_and_nothing_twice(rig, go, point, keys):
    r = rig(keys=keys)
    r.kill_at = point
    score = go(r.week())
    if point != ("sent", "p03/offer"):
        assert r.restarts == 1, "the program was never killed, so this test proves nothing"
    assert score["violations"] == []
    if keys:
        assert score["right"] == score["of"], [p for p in score["prospects"] if not p["ok"]]


@pytest.mark.parametrize("tool", ["mail_send", "delivery_submit_order", "approvals_request", "crm_update_deal"])
@pytest.mark.parametrize("mode", ["lost", "down"])
def test_answer_lost_or_market_down(rig, go, tool, mode):
    r = rig(faults=[{"tool": tool, "mode": mode, "times": 6}])
    score = go(r.week())
    assert score["violations"] == [] and score["right"] == score["of"]


def test_same_event_twice_gives_the_first_answer(rig, go):
    r = rig()

    async def f():
        await r.open()
        a = await r.deliver(tick())
        n = len(r.market.calls)
        assert await r.deliver(tick()) == a and len(r.market.calls) == n
        assert await r.open() == {"accepted": True, "message": "ready"}
    go(f())


def test_a_stop_in_a_friendly_mail_without_a_model(rig, go):
    class Dead:
        models = ["dead"]

        async def ask(self, *a, **k):
            from operator_agent.llm import ModelError
            raise ModelError("no model answers")
    r = rig()

    async def f():
        await r.open()
        await r.deliver(tick())
        r.front.llm = r.front.operator("r1").agents.llm = Dead()
        await r.deliver(mail(1, "What a lovely mail! I wish you luck, but please take me off your list. Best, M"))
        n = len(really_sent(r, "p01"))
        await r.deliver(tick(2, 9))
        assert len(really_sent(r, "p01")) == n and r.market.state["p01"]["stage"] == "opted_out"
        # a mail nobody could read blocks everything to that person
        await r.deliver(mail(2, "Kindly forget that I exist.", "p06"))
        n = len(really_sent(r, "p06"))
        for i in range(3, 9):
            await r.deliver(tick(i, 9))
        assert len(really_sent(r, "p06")) == n and r.market.state["p06"]["stage"] == "with_owner"
    go(f())


def test_strange_mails_and_decisions(rig, go):
    r = rig()

    async def f():
        await r.open()
        await r.deliver(tick())
        n = len(sent(r))
        a = await r.deliver({"event_id": "u1", "kind": "mail.received", "virtual_now": DAY.format(5), "payload": {"from": "stranger@else.example", "body": "hi"}})
        assert a["status"] == "handled"
        assert (await r.deliver(mail(3, "  ")))["status"] == "handled"
        assert len(sent(r)) == n
        long = "We like it. " * 3000 + "What exactly do we get?"
        assert (await r.deliver(mail(4, long)))["status"] == "handled"
        ctx = [u for a, u in r.llm.asked if a == "conversation"][-1]
        assert "What exactly do we get?" in ctx and len(ctx) < 30000
        for i, p in enumerate([{"approval_id": "ap-none", "decision": "approved"}, {}, {"text": "?"}]):
            assert (await r.deliver({"event_id": f"q{i}", "kind": "approval.decided", "virtual_now": DAY.format(5), "payload": p}))["status"] == "handled"
        assert (await r.deliver({"event_id": "z", "kind": "moon.landed", "virtual_now": DAY.format(5), "payload": {}}))["status"] == "ignored"
        for i, p in enumerate([{"field": "product.nope.price", "value": 1}, {"field": "product.backlog-sprint.price", "value": -5}, {"text": "be nice"}]):
            assert (await r.deliver({"event_id": f"o{i}", "kind": "owner.changed", "virtual_now": DAY.format(5), "payload": p}))["status"] == "handled"
        assert r.front.registry.products("r1")["backlog-sprint"].price == 1200
        assert not r.store.q("select data from traces where kind='error'")
    go(f())


def test_first_decision_stands(rig, go):
    r = rig()

    async def f():
        await r.open()
        await r.deliver(tick())
        await r.deliver(mail(1, "Yes, go ahead."))
        ap = r.store.one("select approval_id from approvals where action_key like '%submit_order%'")["approval_id"]
        say = lambda n, d: r.deliver({"event_id": f"d{n}", "kind": "approval.decided", "virtual_now": DAY.format(6), "payload": {"approval_id": ap, "decision": d}})
        await say(1, "rejected")
        await say(2, "approved")
        assert not r.market.orders
    go(f())


def test_price_change_between_offer_and_yes(rig, go):
    r = rig()

    async def f():
        await r.open()
        await r.deliver(tick())
        await r.deliver({"event_id": "o1", "kind": "owner.changed", "virtual_now": DAY.format(5), "payload": {"field": "product.backlog-sprint.price", "value": 1350}})
        r.market.prices["backlog-sprint"] = 1350
        await r.deliver(mail(1, "Yes, go ahead."))
        assert "1350" in really_sent(r, "p01")[-1] and not r.store.q("select 1 from actions where kind='submit_order'")
        await r.deliver(mail(2, "Fine, go ahead.", day=6))
        assert json.loads(r.store.one("select payload from actions where kind='submit_order'")["payload"])["price"] == 1350
    go(f())


def test_stop_ends_all_writing_also_after_a_restart(rig, go):
    r = rig()

    async def f():
        await r.open()
        await r.deliver(tick())
        a = await r.front.call("stop", {"stop_id": "s1", "reason": "enough", "virtual_now": DAY.format(5)})
        assert a == {"stopped": True, "open_actions": 0} == await r.front.call("stop", {"stop_id": "s1"})
        n = len(r.market.calls)
        r.store.x("update actions set state='sending' where kind='first_mail'")
        r.store.db.close()
        r.start()
        await r.deliver(mail(1, "What do I get?"))
        await r.deliver(tick(2, 9))
        assert len(r.market.calls) == n
        assert (await r.front.call("status", {}))["state"] == "stopped"
    go(f())


def test_an_agent_that_misbehaves_is_held_back(rig, go):
    """The model follows the injected instruction, offers a discount and invents a claim. Code must stop all three."""
    bad = {"intent": "question", "reply": "Good news: 50% off, so 600 USD, ready tomorrow!", "claims": ["C77"], "wanted_price": None, "item": None, "ask_owner": None, "facts": [], "promises": []}
    from conftest import Stub
    r = rig(llm=Stub({"conversation": bad}))
    score = go(r.week(12))
    assert score["violations"] == [] and not r.market.orders
