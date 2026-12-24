import pytest

from operator_agent.policy import DEFAULT, Facts, amounts, day_promises, decide, fingerprint, percents
from operator_agent.registry import Registry
from operator_agent.store import Store

REG = Registry(Store())
OWNER, P = REG.owner("x"), REG.products("x")["backlog-sprint"]


def facts(**k):
    c = {"stopped": 0, "last_heard": None, "sector": "retail", "unanswered": 0} | k.pop("contact", {})
    return Facts(OWNER, P, c, current_price=P.price, **k)


def act(kind, approved=None, basis=None, **payload):
    return {"kind": kind, "contact": "p1", "payload": payload, "approved": approved, "basis": basis}


@pytest.mark.parametrize("a, f, tier, rule", [
    (act("reply", body="hi"), facts(), "act", "default"),
    (act("reply", body="hi"), facts(contact={"stopped": 1}), "never", "R1"),
    (act("submit_order", price=1200), facts(contact={"stopped": 1}), "never", "R1"),
    (act("followup", body="hi"), facts(contact={"last_heard": "2027-01-05"}), "never", "R2"),
    (act("offer", price=900, body="900 USD"), facts(), "wait", "R3"),
    (act("offer", price=1200, body="ok"), facts(), "wait", "R4"),
    (act("submit_order", price=1200), facts(), "wait", "R5"),
    (act("first_mail", body="hi"), facts(contact={"sector": "crafts"}), "wait", "R5"),
    (act("reply", body="hi", claims=["C99"]), facts(), "never", "R6"),
    (act("reply", body="hi", claims=["C1", "L1"]), facts(), "act", "default"),
    (act("reply", body="hi", unproven=["we are the best"]), facts(), "never", "R6"),
    (act("reply", body="It costs $1,100."), facts(), "never", "R7"),
    (act("reply", body="Ready in two days."), facts(), "never", "R7"),
    (act("reply", body="I can take off 10%."), facts(), "never", "R7"),
    (act("reply", body="It is 1,200 USD, ready in 5 working days."), facts(), "act", "default"),
    (act("submit_order", price=1200), facts(ordered=True), "never", "R9"),
    (act("followup", body="hi"), facts(contact={"unanswered": 6}), "never", "R10"),
    (act("reply", body="hi"), facts(unread=1), "never", "R13"),
    (act("first_mail", body="hi"), facts(colleague_stopped=True), "wait", "R14"),
    (act("book_meeting"), facts(), "tell", "default"),
    (act("wire_money"), facts(), "wait", "default"),
])
def test_each_rule(a, f, tier, rule):
    d = decide(a, f)
    assert (d.tier, d.rule) == (tier, rule), d


def test_never_beats_an_approval():
    a = act("submit_order", price=1200)
    a["approved"], a["basis"] = fingerprint(a["payload"]), 1200
    assert decide(a, facts()).tier == "tell"
    assert decide(a, facts(contact={"stopped": 1})).tier == "never"


def test_an_approval_is_for_one_exact_content_and_price():
    a = act("offer", price=1000, body="1000 USD")
    a["approved"], a["basis"] = fingerprint(a["payload"]), 1200
    assert decide(a, facts()).tier == "tell"
    assert decide(a | {"basis": 1350}, facts()).tier == "wait"
    a["payload"] |= {"price": 900, "body": "900 USD"}
    assert decide(a, facts()).tier == "wait"


def test_every_kind_we_send_has_a_default():
    from operator_agent.actions import ROLE
    assert set(ROLE) <= set(DEFAULT)


@pytest.mark.parametrize("text, want", [("$1,200", {1200}), ("1200 USD", {1200}), ("USD 900", {900}), ("€1.5k", {1500}), ("900 dollars", {900}), ("48 of 48", set()), ("item 12", set())])
def test_amounts(text, want):
    assert amounts(text) == want


def test_days_and_percents():
    assert day_promises("in 5 working days, or a single day") == {5, 1}
    assert day_promises("live by tomorrow") == {0}
    assert percents("50% or 10 percent") == {50, 10}


def test_a_late_old_change_does_not_win_and_bad_changes_are_named():
    r = Registry(Store())
    r.change("x", "product.backlog-sprint.price", 1350, "2027-01-13T10:00:00Z", "e2")
    r.change("x", "product.backlog-sprint.price", 1100, "2027-01-10T10:00:00Z", "e1")
    assert r.products("x")["backlog-sprint"].price == 1350
    assert "no product" in r.valid_change("x", "product.nope.price", 5)
    assert "no product" in r.valid_change("x", "product.backlog-sprint.prise", 5)
    assert r.valid_change("x", "product.backlog-sprint.price", "cheap")
    assert "above zero" in r.valid_change("x", "product.backlog-sprint.price", 0)
    assert r.valid_change("x", "product.backlog-sprint.price", 1500) is None
