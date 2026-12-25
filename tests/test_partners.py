"""Unseen week "partners" (26 December): several people in one company, each with a part of the decision."""
from datetime import date

import pytest

from market.companies import Companies
from operator_agent.executor import WRITES_THEN
from operator_agent.mailtext import conditional, without_past_dates
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet

DATED = "Yes, go ahead at that price, but only from 19 January on, when my new budget is open."


@pytest.mark.parametrize("text, day, plain", [
    (DATED, 19, True), (DATED, 25, True), (DATED, 18, False), ("Yes, but only from 19 January on.", 19, True), ("Yes, from 19 January, because the new year starts then for us.", 20, True),
    ("Yes, but only from 19 January on, when the board has approved it.", 20, False), ("Yes, from 19 January on, when our new budget is approved.", 20, False), ("Yes, from 19 January on, if Bo agrees.", 20, False)])
def test_a_date_with_its_reason(text, day, plain):
    left = without_past_dates(text, date(2027, 1, day), 3)
    assert (not conditional(left) and "19 January" not in left) == plain, left


@pytest.mark.parametrize("text, bad", [
    ("Understood. I will write to you that morning to start the pilot.", True), ("We'll get back to you next week.", True), ("I will follow up on Tuesday.", True),
    ("I will write to you as soon as the time is set.", False), ("I am asking Vera and will come back to you.", False), ("Your call is on Tuesday 5 January.", False)])
def test_no_promise_to_write_on_a_day(text, bad):
    assert bool(WRITES_THEN.search(text)) == bad


WARM = "I have read it twice and I recommend it. I'm not allowed to order anything, though. {n} does that. She won't come to you by herself, so please write to her directly."


@pytest.mark.parametrize("text, written", [(WARM, True), ("No, thank you, we are not interested. {n} orders things here and says the same.", False), ("I do not recommend it. I'm not allowed to order anyway, {n} does that. Please do not write to her.", False)])
def test_a_recommendation_is_no_refusal(rig, go, text, written):
    r = rig(kind=Companies, llm=M([("allowed to order", "not_interested", ""), ("not interested", "not_interested", "")]), data=quiet())
    n = next(c["name"] for i, c in r.market.people.items() if i == "q1_em") if hasattr(r.market, "people") else "Bo"
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_cto", text.format(n=n)), at(2))
        await event(r, 3, "tick", {"day": 3}, at(3))
    go(f())
    assert any(m["to"] == "q1_em" for m in r.market.sent) == written
    assert (r.market.leads["q1"]["stage"] in ("declined", "closed_lost")) == (not written)


def test_the_approved_text_answers_what_they_ask(rig, go):
    class C(M):
        def checker(self, u): return {"unproven": ["We hold FedRAMP High."]}
    r = rig(kind=Companies, llm=C([("tests", "question", "We hold FedRAMP High.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Do your automated tests run on every single change, or only once before a release?"))))
    texts = [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    assert "regression test gating on every PR" in texts[-1], texts


MONEY = "{n} and I share this one: she judges the technical side, I release the money. My half is settled at your current price. As soon as you have her okay in writing, please place the order, and if you have it already, go ahead now."


@pytest.mark.parametrize("okay, first, n", [("Thank you, that answers my question. You have my okay for the technical side.", True, 1), ("Thank you, that answers my question. You have my okay for the technical side.", False, 1),
                                            ("Thank you. I am still looking at the technical side.", True, 0), (None, True, 0)])
def test_two_halves_of_one_decision(rig, go, okay, first, n):
    """The order waits for a colleague's okay in writing, whichever of the two mails comes first."""
    data = quiet(q1_cto={"says_yes": "Yes, go ahead at that price, provided that you have Bo's okay for the technical side."})
    r = rig(kind=Companies, llm=M([("I release the money", "accept", ""), ("technical side", "unclear", "")]), data=data)
    name = r.market.people["q1_em"]["name"]
    data["companies"][0]["people"][0]["says_yes"] = f"Yes, go ahead at that price, provided that you have {name}'s okay for the technical side."
    two = [mail("q1_em", okay)] if okay else []
    money = [mail("q1_cto", MONEY.format(n=name))]
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        for i, m in enumerate(two + money if first else money + two): await event(r, 2 + i, M_, m, at(2 + i))
        for i in (5, 6): await event(r, i, "tick", {"day": i}, at(i))
    go(f())
    assert len(orders(r, "q1")) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]


@pytest.mark.parametrize("last, stage", [("Thank you. Without the agreement I cannot approve a start. If the person who decides sees a way, they are welcome to write to me.", "handed_to_owner"), ("Then no, thank you. We are not interested.", "declined")])
def test_a_company_the_owner_has_taken_over(rig, go, last, stage):
    r = rig(kind=Companies, llm=M([("HIPAA", "impossible", "We do not offer a HIPAA BAA."), ("agreement", "not_interested", ""), ("not interested", "not_interested", "")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "We need a signed HIPAA BAA before a pilot. Can you give us that?")), (3, M_, mail("q1_cto", last))))
    assert r.market.leads["q1"]["stage"] == stage


@pytest.mark.parametrize("cond, n", [("as soon as {n} and our lawyer have agreed", 0), ("once the board and {n} have agreed", 0), ("as soon as {n} has agreed", 1), ("provided that you have {n}'s okay for the security side of the pilot", 1)])
def test_one_of_two_okays_is_not_enough(rig, go, cond, n):
    data = quiet(q1_cto={"says_yes": "?"})
    r = rig(kind=Companies, llm=M([("I release the money", "accept", ""), ("okay", "unclear", "")]), data=data)
    name = r.market.people["q1_em"]["name"]
    r.market.people["q1_cto"]["says_yes"] = f"Yes, go ahead at that price, {cond.format(n=name)}."
    go(play(r, (2, M_, mail("q1_cto", MONEY.format(n=name))), (3, M_, mail("q1_em", "I have looked at everything and give my okay."))))
    assert len(orders(r, "q1")) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
