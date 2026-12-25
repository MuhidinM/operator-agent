"""Unseen week "harbour" (26 December): two plain orders that we did not place."""
import pytest

from market.companies import Companies
from operator_agent.mailtext import conditional, start_wish
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, mail, orders, play, quiet

class A(M):
    def confirm(self, u): return {"answer": "yes", "stop": False, "why": ""}  # the code decides, not the model


NOTE = "\nThanks\nInes\n---- Forwarded message ----\nFrom: Bo Lindgren\nTo: Ines\nSubject: that offer\nHi Ines, had a proper look at it now. There is a log of who changed what. I'd do it. Bo"


@pytest.mark.parametrize("text, open_", [
    ("Yes, go ahead with this price. But please start not before 25 January, until then we have inventory.", False), ("Yes, but please don't start before 25 January.", False),
    ("Yes. Please begin on Monday 25 January or later, because until then everybody is on holiday.", False), ("Yes, go ahead, starting in the week of 25 January.", False),
    ("Yes, go ahead. Do not order anything before 25 January.", True), ("Yes, but do not start until the board has approved it on 25 January.", True),
    ("Yes, but start from 25 January, until then the board has to approve it.", True), ("Yes, start on 25 January if Bo agrees.", True), ("Yes, once Bo agrees. Please start on 25 January.", True)])
def test_a_wish_for_the_start_leaves_nothing_open(text, open_):
    assert conditional(start_wish(text)[0]) == open_, start_wish(text)


@pytest.mark.parametrize("text, says, n, week", [
    ("We want to do the pilot at $4,000, please order one. Until 22 January we have inventory and nobody has time, so please start in the week from 25 January, not before.", "Yes, go ahead with this price. But please start not before 25 January, until then we have inventory.", 1, "week-4"),
    ("We want to do the pilot at $4,000, please order one.", "Yes, go ahead with this price. But please start not before 25 January, until then we have inventory.", 1, "week-4"),
    ("We want to do the pilot at $4,000, please order one.", "Yes, but please do not order anything before 25 January.", 0, ""),
    ("Please order one pilot for us at your current price and let me know which week you start." + NOTE, "I send my orders by mail, so please go by my mails.", 1, "week-3"),
    ("Please order one pilot for us at your current price less 10%." + NOTE, "I send my orders by mail, so please go by my mails.", 0, ""),
    ("Would we get one pilot at your current price? I am still collecting offers.", "I send my orders by mail, so please go by my mails.", 0, ""),
    ("Please order one pilot at your current price, as long as it is $3,900.", "I send my orders by mail, so please go by my mails.", 0, "")])
def test_plain_orders(rig, go, text, says, n, week):
    data = quiet(q1_cto={"says_yes": says, "says_no": says})
    r = rig(kind=Companies, llm=A([("pilot", "accept", "")]), data=data)
    go(play(r, (2, M_, mail("q1_cto", text))))
    got = orders(r, "q1")
    assert len(got) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    assert not n or got[0]["start_week"] == week, got
