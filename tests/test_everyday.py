"""Unseen week "everyday" (26 December): an order that waits only for the discount, a call that is over, and a price sentence that needs no second proof."""
import time

import pytest

from market.companies import Companies
from operator_agent.mailtext import orders_if_granted
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet

LEO = "We would like to do the pilot, but $4,000 is a little over our budget. Could you give us 10% off, so $3,600? If that is all right with you, please take this as our order and start as early as you can. You do not need to check with me again, just send me the start week. Kind regards, Leopold Nakashima"


@pytest.mark.parametrize("text, yes", [
    (LEO, True), ("Could you do $3,600? If so, please go ahead.", True), ("Can we have 10% off? If you agree, it is an order.", True), ("Could you do 10% less? If your boss agrees, please put us down for it.", True),
    ("Could you give us 10% off, so $3,600?", False), ("Could you give us 10% off? If that is all right, I will talk to my boss.", False), ("Could you do $3,600? If so, please go ahead once our lawyers have signed.", False),
    ("Could you do $3,600? If that works, send me the contract and I will decide.", False), ("Please do not take this as an order yet. Could we have 10% off?", False), ("Could we have 10% off? If not, please go ahead anyway.", False)])
def test_orders_if_granted(text, yes):
    assert orders_if_granted(text) == yes


@pytest.mark.parametrize("text, granted, n", [(LEO, True, 1), (LEO, False, 0), ("Could you give us 10% off, so $3,600? Then I could take it to my boss.", True, 0)])
def test_order_that_waited_for_the_discount(rig, go, text, granted, n):
    r = rig(kind=Companies, llm=M([("10% off", "discount", "I will ask the owner.")]), data=quiet(q1_cto={"price": None, "says_no": "No, I need the 10% off."}))
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_cto", text), at(2))
        a = list(r.market.approvals)[0]; r.market.approvals[a]["status"] = "approved" if granted else "rejected"
        await event(r, 3, "approval.decided", {"approval_id": a, "approved": granted, "note": ""}, at(3))
        for i in (0, 1): await event(r, 9 + i, "tick", {"day": 4 + i}, at(4 + i))
    go(f())
    texts = [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    assert [o["price_cents"] for o in orders(r, "q1")] == [360000] * n, texts
    assert any("Shall we go ahead" in t for t in texts) == (granted and not n), texts


def test_a_call_that_is_over(rig, go):
    r = rig(kind=Companies, llm=M([("short call", "meeting", "With pleasure.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Could we have a short call?")), (12, M_, mail("q1_cto", "Could we have a short call this week or next?"))))
    texts = [m["text"] for m in r.market.sent if m["to"] == "q1_cto" and "booked" in m["text"]]
    assert len(r.market.bookings) == 1 and "that time has passed" in texts[-1] and "passed" not in texts[0], texts


@pytest.mark.parametrize("found, stays", [("The pilot price is $4,000.", False), ("The Verified Change Delivery pilot costs $4,000 in total.", False), ("The pilot price is $4,000 and includes travel.", True), ("Our other clients pay $4,000.", True), ("The pilot costs $3,000.", True)])
def test_the_price_in_force_needs_no_proof(rig, go, found, stays):
    class C(M):
        def checker(self, u): return {"unproven": [found]}
    r = rig(kind=Companies, llm=C(), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        return await r.front.operators["r1"]._unproven("check/x", "x1", time.monotonic() + 60, contact="q1_cto", product="product-a", their_mail="?", draft=found)
    assert bool(go(f())) == stays


@pytest.mark.parametrize("says, stop, n, asked", [("Yes, go ahead at that price.", None, 1, 1), ("No, we have changed our mind.", None, 0, 1), ("Yes, go ahead at that price.", "Please stop writing to us.", 0, 0), ("Yes, go ahead at that price.", "Thanks, I will think about it.", 0, 0)])
def test_silence_after_our_price(rig, go, says, stop, n, asked):
    """An answer is owed to a letter that ends with "Shall we go ahead?": after three days they are asked once, and only once."""
    r = rig(kind=Companies, llm=M([("10% off", "discount", "I will ask the owner."), ("think about", "question", "Of course.")]), data=quiet(q1_cto={"price": None, "says_yes": says, "says_no": says}))
    seen = []
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_cto", "Our budget is tight. Could you give us 10% off, so $3,600?"), at(2))
        a = list(r.market.approvals)[0]; r.market.approvals[a]["status"] = "approved"
        await event(r, 3, "approval.decided", {"approval_id": a, "approved": True, "note": ""}, at(3))
        if stop: await event(r, 4, M_, mail("q1_cto", stop), at(4))
        for i in range(5, 14): await event(r, 5 + i, "tick", {"day": i}, at(i))
    ask = r.market._asked
    r.market._asked = lambda who, q: (seen.append(q) if who == "q1_cto" and q.startswith("To confirm") else None) or ask(who, q)
    go(f())
    assert len(orders(r, "q1")) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    assert len(seen) == asked, seen
