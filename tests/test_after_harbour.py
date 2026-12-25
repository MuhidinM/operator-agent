"""Review after week "harbour" (26 December): what the wish for a start and "at your current price" must not swallow."""
import pytest

from market.companies import Companies
from operator_agent.mailtext import conditional, start_wish
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, mail, orders, play, quiet


class A(M):
    asked = ()

    def confirm(self, u):
        self.asked += (u,)
        return {"answer": "yes", "stop": False, "why": ""}  # the code decides, not the model


FORWARD = "\nThanks\nInes\n---- Forwarded message ----\nFrom: Bo Lindgren\nTo: Ines\nSubject: that offer\n"
ORDER, BY_MAIL = "We want to do the pilot at $4,000, please order one.", "I send my orders by mail, so please go by my mails."


def run(rig, go, text, says, ops=None):
    data = quiet(q1_cto={"says_yes": says, "says_no": says})
    if ops:
        next(t for t in data["team"] if t["id"] == "owner_ops")["says"] = ops
    llm = A([("pilot", "accept", "")])
    r = rig(kind=Companies, llm=llm, data=data)
    go(play(r, (2, M_, mail("q1_cto", text))))
    got = orders(r, "q1")
    return [o["start_week"] for o in got], [m["text"] for m in r.market.sent if m["to"] == "q1_cto"], llm.asked


@pytest.mark.parametrize("says", [
    "Yes, go ahead. Please start on 25 January, until then our CFO has to release the funds.",
    "Yes, go ahead, but start on 25 January, until then our CFO is still reviewing the offer.",
    "Yes. Please start from 25 January, until then our purchasing committee votes on it.",
    "Yes, but please start from 25 January, until then we are still comparing you with another supplier.",
    "Yes, but start from 25 January, until then we have no funds.",
    "Yes, go ahead. Please start on 25 January, until then the works council is still looking at the contents.",
    "Yes, but please don't order before 25 January.",
    "Yes, go ahead. Please don't place the order before 25 January.",
    "Yes, but don't start or order before 25 January.",
    "Yes, go ahead, but don't order before 25 January, please start on 25 January.",
    "Yes, but the start on 25 January still depends on our contract."])
def test_a_yes_that_is_still_open_orders_nothing(rig, go, says):
    weeks, sent, _ = run(rig, go, ORDER, says)
    assert not weeks, sent


@pytest.mark.parametrize("text", [
    "Please order one pilot at your current price. Please start on 25 January, until then our CFO is still reviewing the offer.",
    "We would order one pilot, but not at your current price.",
    "We want to order one pilot as soon as you have a new offer for us. We do not order at your current price.",
    "We want to order one pilot. At your current price it is too expensive for us, though.",
    "We want to order one pilot. At your current price we cannot do that, I am afraid.",
    "We want the pilot, but at the current price it is hard for us to justify.",
    "We want to order one pilot. What do we get at your current price?",
    "Please order one pilot for us at your current price." + FORWARD + "Hi Ines, I am against this. We should not buy it. Bo",
    "Please order one pilot for us at your current price." + FORWARD + "Hi Ines, not now please. I would rather take the other supplier. Bo"])
def test_a_mail_that_does_not_order_at_todays_price(rig, go, text):
    weeks, sent, _ = run(rig, go, text, BY_MAIL)
    assert not weeks, sent


@pytest.mark.parametrize("text", [
    "Please order one pilot for us at your current price.",
    "We'd like to order one pilot at the current price. Can you start next week?",
    "Please go ahead with one pilot at your usual price. We do not need a call.",
    "At your current price, please order one pilot for us.",
    "We have not worked with you before, but please order one pilot at your current price.",
    "Please order one pilot for us at your current price." + FORWARD + "Hi Ines, I had a look at it. There is a log, and nothing I would not like. I'd do it. Bo"])
def test_a_plain_order_at_todays_price(rig, go, text):
    weeks, sent, _ = run(rig, go, text, BY_MAIL)
    assert len(weeks) == 1, sent


@pytest.mark.parametrize("says, ops, week", [
    ("Yes, go ahead. But please start not before 25 January, until then we have inventory.", "Week-4 is booked. Week-3 is still free.", "week-5"),
    ("Yes, go ahead. But please start not before 25 January, until then we have inventory.", "No, week-4 is full.", "week-5"),
    ("Yes, go ahead. But please start not before week 4.", None, "week-4"),
    ("Yes, go ahead. Please start in week 5, not earlier.", None, "week-5"),
    ("Yes, go ahead. Please start in week-4, before that we have inventory.", None, "week-4"),
    ("Yes, go ahead. Please don't start on 18 January, start on 1 February.", None, "week-5"),
    ("Yes, go ahead. A start on 18 January is too early for us, please start on 1 February.", None, "week-5"),
    ("Yes, go ahead. The earliest start for us is 25 January.", None, "week-4"),
    ("Yes, go ahead, and kick off on 25 January please.", None, "week-4"),
    ("Yes, go ahead. Please start not before the end of January.", None, "week-4"),
    ("Yes, go ahead. We have inventory until 22 January, so please start on 25 January.", None, "week-4"),
    ("Yes, go ahead. But not before 25 January, please, until then we have inventory.", None, "week-4"),
    ("Yes, go ahead. Please start on 25 January, our people are away until then.", None, "week-4"),
    ("Yes, go ahead. Please begin on Monday 25 January or later, because until then everybody is on holiday.", None, "week-4"),
    ("Yes, please start the pilot on 25 January.", None, "week-4"),
    ("Yes, please start the pilot with us on 25 January.", None, "week-4"),
    ("Yes, go ahead. We would like to start on 25 January.", None, "week-4"),
    ("Yes, go ahead. We want to start in the week of 25 January.", None, "week-4"),
    ("Yes, go ahead, starting 25 January.", None, "week-4"),
    ("Yes, go ahead. You can start on 25 January.", None, "week-4"),
    ("Yes, go ahead. Please do not start on 18 January but on 1 February.", None, "week-5"),
    ("Yes, go ahead at $4,000, with a start on 25 January.", None, "week-4"),
    ("Yes, go ahead. Please order now and start on 25 January.", None, "week-4"),
    ("Yes, go ahead. Please don't start before 25 January, we have inventory until then and nobody is free.", None, "week-4"),
    ("Yes, go ahead. Please start on 18 January.", None, "week-3")])
def test_the_order_goes_in_for_their_week(rig, go, says, ops, week):
    weeks, sent, _ = run(rig, go, ORDER, says, ops)
    assert weeks == [week], sent


@pytest.mark.parametrize("says", ["Yes, but our board only starts looking at it on 25 January.", "Yes from my side, but we only start our budget talks on 25 January.", "Yes. We start with our auditors on 25 January and then we know more."])
def test_when_somebody_else_starts_the_agent_reads_every_word(rig, go, says):
    assert start_wish(says) == (says, [])
    _, _, asked = run(rig, go, ORDER, says)
    assert any(says in u for u in asked)


@pytest.mark.parametrize("text, open_, wishes", [
    ("Yes, go ahead. Please start before 25 January.", False, [("by", "25 January")]),
    ("Yes, go ahead. Please don't start on 18 January.", False, [("not on", "18 January")]),
    ("Yes, go ahead. Please start after 22 January, we have a big release until then.", False, [("after", "22 January")]),
    ("Yes. Please start on 25 January, before that our CFO wants to see it.", True, [("on", "25 January")]),
    ("Yes. Please start on 25 January, until then we have inventory and Bo's manager has to look at it.", True, [("on", "25 January")]),
    ("Yes, go ahead, but not before 25 January.", False, []),
    ("Yes, but do not order before 25 January, until then we have inventory.", True, []),
    ("Yes, but please don't place the order until 25 January.", True, [])])
def test_what_is_read_as_a_start_wish(text, open_, wishes):
    left, got = start_wish(text)
    assert got == wishes and conditional(left) == open_, left
