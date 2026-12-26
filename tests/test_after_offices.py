"""Week "offices" and "letters" played again (26 December): three orders still not placed, each for a small reason."""
import pytest

from market.companies import Companies
from operator_agent.client_market import NOT_AT_TODAYS, TODAYS
from operator_agent.mailtext import who_decides
from tests.conftest import go, rig  # noqa
from tests.test_harbour import A
from tests.test_judgement import M_, mail, orders, play, quiet

LONG = "Thank you, that is what I wanted to know, and it was a pleasure to read such a clear answer. Please go ahead with one pilot for us at your current price, and start in the earliest week you have."
ASK = "Your pilot looks useful and the price is fine. I have two questions before we order. Do your tests run on every change? And is a faulty release rolled back?"
YES = "Yes, go ahead at that price, as soon as you have answered my two questions by mail."


@pytest.mark.parametrize("text, held", [("Would you give us 10% off? Please ask whoever decides about that and let me know.", False), ("Could you check with the person who decides on discounts?", False),
                                        ("I have to ask whoever decides here.", True), ("Please ask Bo, he decides on that, not I.", True), ("Please ask whoever decides on discounts. Bo has to approve the order here.", True)])
def test_who_decides_on_our_side_is_not_their_open_point(text, held):
    assert bool(who_decides(text)) == held


@pytest.mark.parametrize("text, ok", [("We should like to order one pilot at the price that is in force today.", True), ("Please order one for the price you have today.", True), ("Please order one at the price that applies now.", True),
                                      ("The price now seems high.", False), ("We cannot order at the price that is in force today.", False)])
def test_todays_price_in_other_words(text, ok):
    assert bool(TODAYS.search(text) and not NOT_AT_TODAYS.search(text)) == ok


@pytest.mark.parametrize("before, says, n", [((ASK,), YES, 1), ((), YES, 0), ((ASK,), "Yes, as soon as you have answered my two questions and Bo has signed.", 0), ((ASK,), "Yes, as soon as you have answered the questions of our lawyer.", 0)])
def test_questions_that_we_have_answered_hold_nothing(rig, go, before, says, n):
    r = rig(kind=Companies, llm=A([("questions before", "question", "Yes, the tests run on every change."), ("pilot", "accept", "")]), data=quiet(q1_cto={"says_yes": says, "says_no": says}))
    r.llm.override["confirm"] = {"answer": "yes", "stop": False, "why": ""}
    r.llm.override["second_look"] = {"sentences": [], "open": "as soon as you have answered my two questions", "orders": "no"}  # what a good model says while the words are still there
    go(play(r, *[(2, M_, mail("q1_cto", t)) for t in before], (3, M_, mail("q1_cto", LONG))))
    assert len(orders(r, "q1")) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
