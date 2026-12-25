"""Unseen week "market2" (26 December): "I cannot order before then" is about a date, not about who may order."""
import time

import pytest

from market.companies import Companies
from operator_agent.mailtext import plain_yes, their_signer, who_decides
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet


@pytest.mark.parametrize("text, signer, decides", [
    ("I would like to come back to it on 20 January, because our new budget opens that day and I cannot order before then.", False, "wait"), ("I can't order anything before 20 January.", False, "wait"),
    ("I cannot order anything, Bo does that.", True, "else"), ("I can't approve that before Bo has signed.", True, None), ("I cannot order until the board has approved it.", True, None)])
def test_a_date_is_no_missing_authority(text, signer, decides):
    assert their_signer(text) == signer
    assert who_decides(text) == decides if decides else who_decides(text) in ("else", "wait", "open")


@pytest.mark.parametrize("text, yes", [("We would like one pilot, please, at the price you have today.", True), ("We'd like a pilot with you.", True), ("We would like a pilot report first.", False), ("Would you say what we would like the pilot for?", False)])
def test_would_like_one_pilot(text, yes):
    assert plain_yes(text) == yes


@pytest.mark.parametrize("last, n", [("Hi, our new budget is open and I have made up my mind: we would like one pilot, please, at the price you have today. If you need a day or two to sort things out on your side, no problem, just tell me the week once it is settled.", 1),
                                     ("Hi, our new budget is not open yet, it takes one more month.", 0)])
def test_the_order_after_the_date(rig, go, last, n):
    r = rig(kind=Companies, llm=M([("before then", "question", "Yes, we work with small teams too."), ("budget", "accept", "")]), data=quiet(**({} if n else {"q1_cto": {"says_yes": "Not yet, our new budget is not open."}})))
    go(play(r, (2, M_, mail("q1_cto", "Do you take on small companies? If so, I will come back on Wednesday 13 January, because our new budget opens that day and I cannot order before then.")), (9, M_, mail("q1_cto", last))))
    assert len(orders(r, "q1")) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]


@pytest.mark.parametrize("found, mine, stays", [("Your company has nine people.", "We are only nine people, though.", False), ("Your company has ninety people.", "We are only nine people, though.", True), ("You get our FedRAMP report.", "Do we get a FedRAMP report?", True)])
def test_their_own_words_need_no_proof(rig, go, found, mine, stays):
    class C(M):
        def checker(self, u): return {"unproven": [found]}
    r = rig(kind=Companies, llm=C(), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        return await r.front.operators["r1"]._unproven("check/x", "x1", time.monotonic() + 60, contact="q1_cto", product="product-a", their_mail=mine, draft=found)
    assert bool(go(f())) == stays


def test_ask_my_colleague_is_no_wish_for_a_call(rig, go):
    r = rig(kind=Companies, llm=M([("decides", "meeting", "I will ask whether we can arrange a call.")]), data=quiet())
    name = r.market.people["q1_em"]["name"]
    go(play(r, (2, M_, mail("q1_cto", f"Hi, thanks! {name}, our founder, decides what we spend money on, so please ask her."))))
    assert not r.market.bookings and any(m["to"] == "q1_em" for m in r.market.sent)
    assert "arrange a call" not in " ".join(m["text"] for m in r.market.sent)
