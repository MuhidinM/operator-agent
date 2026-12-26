"""Eight faults from the attack on the second look (26 December). The stub answers what an honest model would say about the text it is given."""
import pytest

from market.companies import Companies
from operator_agent.llm import ModelError
from operator_agent.mailtext import may_hang, only_points
from tests.conftest import go, rig  # noqa
from tests.test_harbour import A
from tests.test_judgement import M_, mail, orders, play, quiet

ORDER = "We would like to go ahead. Please take this letter as our order for one pilot at your current price, and start in the earliest week you have free."
BY = "I only order by letter. What I have written to you there is what counts."
CHAT = "The ceiling still looks like a map of Norway. There are two large church instruments coming in after Easter. "
SHORT = "Please go ahead with one pilot at your current price. The whole team enjoyed the examples, and the ceiling still looks like a map of Norway."


def honest(*open_, how=lambda x: x[0]):
    """reports the open sentences that are really in the text it was given"""
    def look(u):
        there = [x for x in open_ if x in u]
        return {"sentences": there, "open": how(there) if there else None, "orders": "no" if there else "yes"}
    return look


def played(rig, go, text, says, look, confirm="yes", say=("pilot", "accept", "")):
    r = rig(kind=Companies, llm=A([say]), data=quiet(q1_cto={"says_yes": says, "says_no": says}))
    r.llm.override |= {"second_look": look, "confirm": {"answer": confirm, "stop": False, "why": ""}}
    go(play(r, (2, M_, mail("q1_cto", text))))
    return len(orders(r, "q1")), [a for a, _ in r.llm.asked].count("second_look"), " ".join(m["text"] for m in r.market.sent if m["to"] == "q1_cto")


def busy(u):
    raise ModelError("timeout")


@pytest.mark.parametrize("look", [busy, {"x": 1}])
def test_a_look_that_fails_leaves_a_clear_order_alone(rig, go, look):
    assert played(rig, go, f"{ORDER} The dog sleeps when it rains.", BY, look)[0] == 1


@pytest.mark.parametrize("text, n", [(f"{ORDER}\n{CHAT * 15}\nOne more thing: this order only counts once our bank has released the loan.", 0), (f"{CHAT * 15}\n{ORDER}", 1)])
def test_a_long_letter_is_read_to_its_end(rig, go, text, n):
    assert played(rig, go, text, BY, honest("this order only counts once our bank has released the loan"))[0] == n


@pytest.mark.parametrize("says, new", [("Please go by my letter, but the bank turned us down yesterday.", "the bank turned us down yesterday"), ("My letter was a draft, sorry.", "My letter was a draft"), ("I wrote to you by mail. Bo said no this morning.", "Bo said no this morning")])
def test_news_next_to_the_pointer_is_read(rig, go, says, new):
    assert not only_points(says) and played(rig, go, f"{ORDER} The dog sleeps when it rains.", says, honest(new), confirm="unclear")[0] == 0


def test_a_yes_that_points_to_the_letter_is_read_with_it(rig, go):
    n, looks, _ = played(rig, go, f"{ORDER}\nOne more thing: this order only counts once our bank has released the loan.", "Yes, go ahead as written in my letter.", honest("once our bank has released the loan"))
    assert (n, looks) == (0, 1)


@pytest.mark.parametrize("text, hangs", [("Please go ahead with one pilot. The loan must be granted.", True), ("Please go ahead. This is subject to a grant from the ministry.", True), ("Please go ahead with one pilot at your current price.", False), ("Please go ahead. Nobody else has to agree.", False)])
def test_conditions_without_a_person(text, hangs):
    assert may_hang(text) == hangs


@pytest.mark.parametrize("extra, n", [("apart from our bank", 0), (", just our bank", 0), ("than Bo", 0), ("", 1)])
def test_nobody_else_except(rig, go, extra, n):
    says = f"Yes, go ahead at that price. Nobody else has to approve it {extra}".strip().replace(" ,", ",") + "."
    assert played(rig, go, SHORT, says, honest("our bank", "than Bo"), confirm="yes")[0] == n


@pytest.mark.parametrize("how", ["; ".join, list, " ... ".join])
def test_two_open_points_count(rig, go, how):
    a, b = "The papers must come back from the notary", "My sister gives her blessing at the weekend"
    assert played(rig, go, f"Please go ahead with one pilot at your current price. {a}. The whole team enjoyed the examples, and the ceiling still looks like a map of Norway. {b}.", BY, honest(a, b, how=how))[0] == 0


def test_an_answer_does_not_hide_that_nothing_is_ordered(rig, go):
    n, _, text = played(rig, go, "I like it. Bo Lindgren has to approve it, so please do not order anything until he has. Do your tests run on every change?", BY, honest("Bo Lindgren has to approve it"), say=("tests", "accept", "Yes, the tests run on every change."))
    assert n == 0 and "tests run on every change" in text and "not ordered" in text
