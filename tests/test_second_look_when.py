"""26 December, weeks busy, careful and twists on the frozen version: the buyer had ordered by mail, and the second look held the order for what their answer said about the time of that yes.
The first fix was a word rule, and two reviewers got twelve wrong orders past it. Now an agent copies the proof from the mail and code checks it."""
from datetime import date

import pytest

from market.companies import Companies
from operator_agent.llm import BadAnswer, Busy, ModelError  # noqa: F401
from operator_agent.mailtext import has_come, has_come_text, in_sentences
from tests.conftest import go, rig  # noqa
from tests.test_harbour import A
from tests.test_judgement import M_, mail, orders, play, quiet

FREE = {"sentences": [], "open": None, "orders": "yes"}
MAIL = "Good morning, the toy fair is over and I come back to your offer as promised. We would like to have the pilot. Please order it for us at the price that applies today, you need not ask me again."
DAY = date(2027, 1, 22)


def V(*x):
    state = lambda k, p: None if k != "waits" else "unknown" if p is None else "reached" if p == "today" else "done"
    return {"sentences": [{"n": n, "kind": k, "awaits": "it" if k == "waits" else None, "mail_says": None if p == "today" else p, "state": state(k, p)} for n, (k, p) in enumerate(x, 1)]}


GOOD = [("Not before I wrote you that the fair is over, thats sometime in the third week.", V(("waits", "the toy fair is over"))), ("My yes comes by mail, in week-3 and no sooner.", V(("waits", "today"))),
        ("After the fair, sure. I give my yes by mail.", V(("waits", "the toy fair is over"), ("plain", None))), ("From 21 January on, yes.", V(("waits", "today")))]
BAD = [("My yes comes by mail, in week-4 and no sooner.", V(("waits", "today"))), ("My yes comes by mail, in week-4 and no sooner.", V(("plain", None))), ("My yes comes by mail, in week-4.", V(("waits", "the toy fair is over"))),
       ("Not before the end of the month.", V(("waits", "today"))), ("Not before Monday.", V(("waits", "the toy fair is over"))), ("A week after the fair, not sooner.", V(("waits", "the toy fair is over"))),
       ("Not before the fair in March is over.", V(("waits", "today"))), ("From 25 January on.", V(("waits", "today"))),
       ("Not before the move is done.", V(("waits", "today"))), ("Not before the move is done.", V(("waits", "the move is done"))), ("Not before the move is done.", V(("waits", None))), ("Not before the move is done.", V(("waits", "over"))),
       ("After the fair. We compare two other suppliers.", V(("waits", "the toy fair is over"))), ("After the fair. We compare two other suppliers.", V(("waits", "the toy fair is over"), ("plain", None))),
       ("After the fair. Bo is still away.", V(("waits", "the toy fair is over"), ("other", None))), ("Once the fair has paid us.", V(("plain", None))), ("After the fair.", {}), ("After the fair.", {"sentences": ["x"]}),
       ("After the fair.", V(("waits", "the toy fair is over"), ("plain", None))), ("", V())]


@pytest.mark.parametrize("answer, v, ok", [(a, v, True) for a, v in GOOD] + [(a, v, False) for a, v in BAD])
def test_code_checks_the_proof(answer, v, ok):
    assert has_come(v, answer, MAIL, DAY, 3) == ok


def test_a_proof_that_looks_ahead_is_none():
    for text, proof in (("The fair is next week, please order.", "The fair is next week"), ("The fair will be over soon. Please order.", "The fair will be over")):
        assert not has_come(V(("waits", proof)), "Not before the fair is over.", text, DAY, 3)


@pytest.mark.parametrize("state", ["ahead", "part", "unknown", None, "yes"])
def test_only_done_or_reached_counts(state):
    v = V(("waits", "the toy fair is over"))
    v["sentences"][0]["state"] = state
    assert not has_come(v, "After the fair, yes.", MAIL, DAY, 3)


WED, P = date(2027, 1, 6), "Good morning, I come back to your offer as promised. We would like to have the pilot. Please order it for us at the price that applies today, you need not ask me again."


@pytest.mark.parametrize("when", ["in the first week of February", "in the second week of February", "after week-1 and no sooner", "not before week-1 is over", "not before the end of week-1", "after 6 January", "not on 4 January but on 25 January",
                                  "not before 4 January 2028", "ten days after 5 January", "tomorrow", "on the 25th", "on 25.01.2027", "at the end of January", "in a fortnight", "in spring", "in March", "in May", "next month", "not before the audit of 4 January is signed off"])
def test_a_time_that_has_not_come_or_that_we_cannot_read(when):
    """Found by the attack of 26 December: each of these was taken as reached."""
    for v in (V(("waits", "today")), V(("plain", None))):
        assert not has_come(v, f"My yes comes by mail, {when}.", P, WED, 1), v


@pytest.mark.parametrize("when", ["in week-1 and no sooner", "in the first week", "from 5 January on", "from 6 January 2027 on", "on 4 January"])
def test_a_time_that_has_come(when):
    assert has_come(V(("waits", "today")), f"My yes comes by mail, {when}.", P, WED, 1)


@pytest.mark.parametrize("line", ["On 5 February the fair is over.", "Nobody here believes that the fair is over.", "I wish I could say that the fair is over.", "It will be a while before the fair is over.", "The fair is over in week-3.", "Lunch was good."])
def test_the_whole_sentence_of_the_proof_counts(line):
    assert not has_come(V(("waits", "the fair is over")), "My yes comes by mail, not before the fair is over.", f"{P} {line}", WED, 1)
    assert not has_come(V(("waits", "The fair ends on 5 February")), "My yes comes by mail, not before the fair is over.", f"{P} The fair ends on 5 February.", WED, 1)


def test_what_they_say_has_not_been_done():
    for text in ("I have not written it yet.", "The papers haven't arrived.", "It is not signed."):
        assert not has_come(V(("plain", None), ("waits", "I come back to your offer as promised")), f"My yes comes by mail. {text}", P, WED, 1)
    assert has_come(V(("waits", "My holiday is over")), "Not until I am back from holiday.", f"{P} My holiday is over.", WED, 1)


def test_a_plain_sentence_brings_no_proof():
    v = {"sentences": [{"n": 1, "kind": "plain", "awaits": None, "mail_says": "the fair is over", "state": "done"}]}
    assert not has_come(v, "My yes comes by mail, not before the fair is over.", P, WED, 1)


@pytest.mark.parametrize("v", [{"sentences": 1}, {"sentences": [{"n": "\u00b2", "kind": "plain"}]}, {"sentences": [{"n": 1, "kind": "waits", "state": "done", "mail_says": ["the toy fair is over"]}]}, {"sentences": [{"n": True, "kind": "plain"}]}, {"sentences": [None]}])
def test_odd_answers_hold_the_order_and_they_get_a_letter(rig, go, v):
    r, n = played(rig, go, SAYS, v)
    assert n == 0 and [m for m in r.market.sent if m["to"] == "q1_cto"]


def test_what_is_open_in_the_mail_keeps_it_open(rig, go):
    r = rig(kind=Companies, llm=A([("pilot", "accept", "")]), data=quiet(q1_cto={"says_yes": SAYS, "says_no": SAYS}))
    r.llm.override |= {"confirm": {"answer": "yes", "stop": False, "why": ""}, "has_come": COME, "all_come": {"waits": [], "missing": None}}
    r.llm.second_look = lambda u: {"sentences": [], "open": f"Mrs Lind still initials such papers on Friday | {SAYS}", "orders": "no"} if "Then we asked" in u else FREE
    go(play(r, (2, M_, mail("q1_cto", MAIL + " Mrs Lind still initials such papers on Friday."))))
    assert not orders(r, "q1")


def test_the_agent_sees_day_week_and_numbered_sentences():
    text = has_come_text(MAIL, GOOD[2][0], DAY, 3)
    assert "Friday, 22 January 2027, in week-3" in text and "\n1. After the fair, sure.\n2. I give my yes by mail.\n" in text and len(in_sentences("Yes. ... ")) == 1


def played(rig, go, says, come, text=MAIL, letter=FREE, more=(), said=("pilot", "accept", ""), missing=None):
    r = rig(kind=Companies, llm=A([said]), data=quiet(q1_cto={"says_yes": says, "says_no": says}))
    r.llm.override |= {"confirm": {"answer": "yes", "stop": False, "why": ""}, "has_come": come, "all_come": {"waits": [], "missing": missing}}
    r.llm.second_look = lambda u: {"sentences": [says], "open": says, "orders": "no"} if "Then we asked" in u else letter
    go(play(r, (2, M_, mail("q1_cto", text)), *more))
    return r, len(orders(r, "q1"))


SAYS = "My yes comes by mail, not before I wrote you that the fair is over."
COME = V(("waits", "the toy fair is over"))


def test_the_order_goes_in_when_it_has_come(rig, go):
    r, n = played(rig, go, SAYS, COME)
    assert n == 1, [a for a, _ in r.llm.asked]


@pytest.mark.parametrize("come, letter", [(V(("waits", None)), FREE), (V(("other", None)), FREE), (COME, {"sentences": [], "open": "at the price that applies today", "orders": "no"}), ({}, FREE)])
def test_otherwise_it_is_held(rig, go, come, letter):
    assert played(rig, go, SAYS, come, letter=letter)[1] == 0


def test_the_second_reader_can_hold_it(rig, go):
    assert played(rig, go, SAYS, COME, missing="that the fair is over")[1] == 0


@pytest.mark.parametrize("text", [MAIL.replace("at the price that applies today", "for $3,000"), MAIL.replace("at the price that applies today", "as soon as it is cheaper")])
def test_the_price_stays_with_the_code(rig, go, text):  # a past date was cut from the answer, so nobody had looked at the price in their mail
    assert played(rig, go, "From 5 January on. Until then we have the fair, and I am not ordering anything.", V(("waits", "today"), ("waits", "the toy fair is over")), text=text)[1] == 0


@pytest.mark.parametrize("error, n", [(BadAnswer("no use"), 0), (ModelError("http 402"), 0)])
def test_an_error_holds_the_order_and_they_get_a_letter(rig, go, error, n):
    def boom(u):
        raise error
    r, got = played(rig, go, SAYS, boom)
    assert got == n and [m for m in r.market.sent if m["to"] == "q1_cto"]
