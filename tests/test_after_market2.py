"""The review of the market2 change (26 December): seven faults, and ordinary mails that must still work."""
import re
from datetime import date

import pytest

from market.companies import Companies
from operator_agent.mailtext import not_before, plain_yes, their_signer, they_said, who_decides
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet

NO = "No, that is not what I wrote."
texts = lambda r, who="q1_cto": [m["text"] for m in r.market.sent if m["to"] == who]


class Two(M):
    """The mail that holds these words orders, any other is a question."""
    def __init__(self, words): super().__init__(); self.words = words
    def conversation(self, u):
        t = re.findall(r'<mail from="PROSPECT[^>]*>\n(.*?)\n</mail>', u, re.S)[-1]
        return {"claims": [], "wanted_price": None, "ask_owner": None, "facts": [], "promises": []} | ({"intent": "accept", "reply": ""} if self.words in t else {"intent": "question", "reply": "Thank you, that is clear."})


@pytest.mark.parametrize("text, yes", [
    ("We would like one pilot in February.", False), ("We would like one pilot for free.", False), ("We would like the pilot results of another client.", False), ("Nobody here would like the pilot.", False),
    ("We want one pilot next year.", False), ("We are not sure we would like a pilot.", False), ("We would like a pilot, when it is free.", False), ("If we would like a pilot, we will write.", False), ("Do you think we would like a pilot?", False),
    ("We would like one pilot.", True), ("I'd like the pilot, please.", True), ("We want one pilot, please.", True), ("Hi, we'd really like a pilot now!", True), ("We would like one pilot at $4,000.", True), ("We would like one pilot of Verified Change Delivery, please.", True),
    ("I would like one pilot at the $4,000 in your offer.", True), ("We would like one pilot at your current price.", True), ("We would like one pilot\nplease, at the price you named.", True), ("We would like one pilot for our team, thank you.", True)])
def test_what_we_would_like(text, yes):
    assert plain_yes(text) == yes


@pytest.mark.parametrize("text, n", [("We would like one pilot in February.", 0), ("We would like one pilot for free.", 0), ("Nobody here would like the pilot.", 0), ("We would like one pilot, please.", 1)])
def test_asked_before_a_doubtful_order(rig, go, text, n):
    r = rig(kind=Companies, llm=M([("pilot", "accept", "")]), data=quiet(q1_cto={"says_yes": NO, "says_no": NO}))
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert len(orders(r, "q1")) == n, texts(r)


@pytest.mark.parametrize("first, day, last, says, n", [
    ("The pilot looks useful, but I cannot order before 25 January.", 5, "As I said, we would like one pilot on 25 January.", NO, 0), ("I cannot order before February.", 5, "Please go ahead with the pilot.", NO, 0),
    ("I cannot approve it until the next board meeting.", 5, "Please go ahead with the pilot.", NO, 0), ("I cannot order before the new budget.", 5, "Please go ahead with the pilot.", NO, 0),
    ("I cannot order before 25 January.", 5, "It went faster. Please go ahead with the pilot.", "Yes, go ahead at that price.", 1),
    ("I cannot order before 13 January.", 9, "Please go ahead with the pilot.", NO, 1), ("I cannot order before Monday.", 7, "Please go ahead with the pilot.", NO, 1), ("I cannot order before next week.", 7, "Please go ahead with the pilot.", NO, 1)])  # the day has come: not asked again
def test_a_yes_before_the_named_day_is_asked_back(rig, go, first, day, last, says, n):
    r = rig(kind=Companies, llm=Two(last), data=quiet(q1_cto={"says_yes": says, "says_no": says}))
    go(play(r, (2, M_, mail("q1_cto", first)), (day, M_, mail("q1_cto", last))))
    assert len(orders(r, "q1")) == n, texts(r)


@pytest.mark.parametrize("text, day", [("I cannot order before 25 January.", "2027-01-25"), ("I can't buy anything until February.", "2027-02-01"), ("Our budget opens on 20 January and I cannot order before then.", "2027-01-20"), ("I cannot order before Friday.", "2027-01-08"),
                                       ("I cannot order before next month.", "2027-02-01"), ("I cannot order before the next quarter.", "2027-04-01"), ("I cannot order before the new year.", "2028-01-01"), ("I cannot order before the new budget.", ""), ("I cannot order before Bo is back.", None)])
def test_the_day_they_name(text, day):
    got = not_before(text, date(2027, 1, 6))
    assert (got and got[0]) == day


@pytest.mark.parametrize("text, signer", [("I cannot order before the new CTO has signed.", True), ("I cannot approve it before the next board meeting.", True), ("I cannot order until 2 directors have signed.", True), ("I cannot order before the next budget meeting.", True),
                                          ("I cannot order before the next quarter.", False), ("I cannot order until the new budget opens.", False), ("I cannot order before next Monday.", False), ("I cannot order before the 20th.", False), ("I cannot order before next February.", False)])
def test_a_person_is_no_date(text, signer):
    assert their_signer(text) == signer and (signer or who_decides(text) == "wait")


@pytest.mark.parametrize("text, writes", [("I would love to have this. I cannot order before the new CTO has signed.", True), ("I would love to have this. I cannot order before 25 January.", False)])
def test_the_colleague_who_can_buy_is_written_to(rig, go, text, writes):
    r = rig(kind=Companies, llm=M([("love", "accept", "")]), data=quiet())
    async def f():
        await play(r, (2, M_, mail("q1_em", text)))
        for d in range(6, 12):
            await event(r, 100 + d, "tick", {"day": d}, at(d))
    go(f())
    assert any(m["to"] == "q1_cto" and str(m["at"])[:10] > "2027-01-06" for m in r.market.sent) == writes and not orders(r, "q1")


@pytest.mark.parametrize("ours, theirs, told", [
    ("You get a SOC 2 Type II report.", "Do we get a SOC 2 Type II report?", False), ("You have a SOC 2 Type II report.", "We need a SOC 2 Type II report.", False), ("Your price for the second pilot is lower.", "Is the price for the second pilot lower?", False),
    ("You are 90 people.", "We are 9 people.", False), ("Your customers find bugs that your testers never see.", "Our testers find bugs that our customers never see.", False), ("You have tests.", "We have no tests.", False),
    ("You have 90 people.", "Our customer has 90 people.", False), ("You are 9 people.", "We are more than 9 people.", False), ("You are 9 people.", "If all goes well we are 9 people.", False), ("You have 9 people.", "You have 9 people.", False), ("You hold a SOC 2 report.", "Thanks.\n> We hold a SOC 2 report.", False),
    ("You are 9 people. You get a night line.", "We are 9 people.", False), ("You will have 9 people.", "We'll have 9 people.", False),
    ("Your company has nine people.", "We are only nine people, though.", True), ("You are 9 people.", "Hello, we're nine people.", True), ("Your releases break on Fridays.", "Our releases break on Fridays. What do you do?", True),
    ("Your testers never see the bugs.", "Our testers never see the bugs.", True), ("You have no tests.", "Subject\nWe have no tests.\n---\nHi\nBye", True)])
def test_only_what_they_said_needs_no_proof(ours, theirs, told):
    assert they_said(ours, theirs) == told


def test_a_false_promise_does_not_go_out(rig, go):
    class C(M):
        def checker(self, u): return {"unproven": ["You get a SOC 2 Type II report."]}
    r = rig(kind=Companies, llm=C([("", "question", "You get a SOC 2 Type II report.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Do we get a SOC 2 Type II report?"))))
    assert not any("Type II report" in t for t in texts(r)) and len(texts(r)) == 2


@pytest.mark.parametrize("text, booked, to_bo", [
    ("Please book Thursday at 10 with me, and ask Bo to come too.", True, False), ("Bo decides on this, not me. Please ask him to join us, and send me an invite for Thursday at 10.", True, False),
    ("I would like to see you on Thursday at 10 by video. Bo decides on the money, please write to him about that.", True, True),
    ("Bo decides on the money, please write to him. He is back on Thursday.", False, True), ("Bo decides about this, so please ask him. Come back to me on Thursday if he is silent.", False, True)])
def test_a_wish_to_meet_without_the_word_call(rig, go, text, booked, to_bo):
    r = rig(kind=Companies, llm=M([("bo", "meeting", "Gladly.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert bool(r.market.bookings) == booked and bool(texts(r, "q1_em")) == to_bo and not orders(r, "q1")
    assert not booked or "Thursday 7 January at 10:00" in texts(r)[-1] and not any("has to be ordered by" in t for t in texts(r))


def test_a_request_without_a_question_mark_is_answered(rig, go):
    r = rig(kind=Companies, llm=M([("check a change", "unclear", "Every change passes lint, typecheck and regression tests before merge.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Please tell me how you check a change. Bo decides about the money, please write to him about the price."))))
    assert "Every change passes lint" in texts(r)[-1] and texts(r, "q1_em")
