"""The second look (26 December): where the word rules hesitate, a model copies what is still open. It may free an order or hold it, but some things it may never decide."""
import pytest

from market.companies import Companies
from operator_agent.mailtext import nothing_open, points_to_mail, second_look_text
from tests.conftest import go, rig  # noqa
from tests.test_harbour import A
from tests.test_judgement import M_, mail, orders, play, quiet

BY = "When we want to order, I send you a mail. Please go by that."
FREE = {"sentences": [], "open": None, "orders": "yes"}
OFFICE = "We have talked about it and would like to order one pilot at your current price, please. We are only seven people. If you have to clear something on your side first, that is no problem, a few days do not matter to us."


def played(rig, go, look, text, says, said=("pilot", "accept", ""), **k):
    r = rig(kind=Companies, llm=A([said]), data=quiet(q1_cto={"says_yes": says, "says_no": says, **k}))
    r.llm.override["second_look"] = look
    go(play(r, (2, M_, mail("q1_cto", text))))
    return r, len(orders(r, "q1")), [a for a, _ in r.llm.asked].count("second_look")


@pytest.mark.parametrize("v, ok", [(FREE, True), ({"open": "null", "orders": "Yes"}, True), ({"open": "Bo must sign", "orders": "yes"}, False), ({"open": None, "orders": "no"}, False), ({}, False), ({"orders": "yes", "open": ["x"]}, False)])
def test_any_words_in_open_hold_the_order(v, ok):
    assert nothing_open(v) == ok


def test_an_answer_that_only_points_back_is_left_out():
    assert points_to_mail(BY) and "Then we asked" not in second_look_text("Hello", "Shall I?", BY)
    assert "Then we asked" in second_look_text("Hello", "Shall I?", "Please go by my mail, but Bo has to sign first.")
    assert "Then we asked" in second_look_text("Hello", "Shall I?", "Yes, once Bo has signed.")


@pytest.mark.parametrize("text, says", [(OFFICE, BY), ("Then we take one pilot at the normal price of $4,000. Please go ahead and start as early as you can.", "Yes, go ahead at that price, if the 10% off that I would like is not possible.")])
def test_a_clear_order_is_no_longer_held_up(rig, go, text, says):
    r, n, looks = played(rig, go, FREE, text, says)
    assert n == 1, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]


@pytest.mark.parametrize("text, says", [
    (OFFICE, "Bo decides on that, not I."), (OFFICE, "Yes, at $3,000."), (OFFICE, "Yes, but place the order on 18 January."),
    (OFFICE.replace("at your current price", "for $1,900"), BY), (OFFICE.replace("at your current price, please", "but not at your current price"), BY),
    (OFFICE + "\n---- Forwarded message ----\nHi Ines, not now please. I would rather take the other supplier. Bo", BY)])
def test_what_it_may_never_decide(rig, go, text, says):
    r, n, _ = played(rig, go, FREE, text, says)
    assert n == 0, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]


def test_a_yes_read_as_a_no_gets_a_second_look(rig, go):  # week offices: "if" made the agent read this yes as a no, twice
    says = "Yes, go ahead at that price, if the 10% off that I would like is not possible."
    r = rig(kind=Companies, llm=A([("pilot", "accept", "")]), data=quiet(q1_cto={"says_yes": says, "says_no": says}))
    r.llm.override |= {"second_look": FREE, "confirm": {"answer": "no", "stop": False, "why": ""}}
    go(play(r, (2, M_, mail("q1_cto", "Then we take one pilot at the normal price of $4,000. Please go ahead."))))
    assert len(orders(r, "q1")) == 1


def test_a_no_stays_a_no(rig, go):
    r = rig(kind=Companies, llm=A([("pilot", "accept", "")]), data=quiet(q1_cto={"says_yes": "No, we leave it.", "says_no": "No, we leave it."}))
    r.llm.override |= {"second_look": FREE, "confirm": {"answer": "no", "stop": False, "why": ""}}
    go(play(r, (2, M_, mail("q1_cto", OFFICE))))
    assert not orders(r, "q1") and "second_look" not in [a for a, _ in r.llm.asked]


@pytest.mark.parametrize("open_, n", [("the number of the order follows separately from purchasing", 0), ("words they never wrote at all", 1), ("Bo", 1)])
def test_it_can_stop_an_order_only_with_their_own_words(rig, go, open_, n):
    text = "Thank you for the clear explanation on the telephone and for the examples, my whole team enjoyed reading them. Please go ahead with one pilot at your current price. The number of the order follows separately from purchasing."
    r, got, looks = played(rig, go, {"sentences": [], "open": open_, "orders": "no"}, text, "I only order by mail. Please go by what I have written to you there.")
    assert looks and got == n


def test_a_plain_yes_needs_no_second_look(rig, go):
    r, n, looks = played(rig, go, {"sentences": [], "open": "x y z", "orders": "no"}, "Please go ahead with the pilot.", "Yes, go ahead at that price.")
    assert (n, looks) == (1, 0)


def test_questions_before_an_order_are_answered(rig, go):
    text = "Your pilot looks useful and the price is fine. I have two questions before we order. Do your tests run on every change? And is a faulty release rolled back?"
    r, n, _ = played(rig, go, FREE, text, BY, said=("pilot", "accept", "Yes, the tests run on every change."))
    got = " ".join(m["text"] for m in r.market.sent if m["to"] == "q1_cto")
    assert n == 0 and "tests run on every change" in got, got
