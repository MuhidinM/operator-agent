"""What a reviewer found after the change for the week "partners" (26 December): okays that are no okay, refusals that name a colleague, and dates we do not keep."""
from datetime import date

import pytest

from market.companies import Companies
from operator_agent.executor import WRITES_THEN
from operator_agent.mailtext import conditional, without_past_dates
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet
from tests.test_partners import MONEY


def stage(r): return r.market.leads["q1"]["stage"]
def to(r, who): return [m["text"] for m in r.market.sent if m["to"] == who]


@pytest.mark.parametrize("text, plain", [
    ("Yes, go ahead at that price, but only from 19 January on, when our new budget is open and Bo is happy with it.", False),
    ("Yes, go ahead at that price, from 19 January on, when our budget is open and our lawyer has cleared your contract.", False),
    ("Yes, go ahead at that price, but only from 19 January on, when our budget has been released by the board.", False),
    ("Yes, from 19 January on, when our budget is open, and Bo is happy with it.", False),
    ("Yes, from 19 January on, when our budget is open, if Bo agrees.", False),
    ("Yes, from 19 January on, when our budget is open once the board has met.", False),
    ("Yes, go ahead, but only from 19 January on, when our new budget opens.", True), ("Yes, from 19 January on, because our new financial year starts then.", True),
    ("Yes, from 19 January, when the new quarter begins for us. Go ahead at that price.", True), ("From 19 January on, when my budget is open, yes, go ahead.", True),
    ("Yes, from 19 January on, when our budget is available again.", True), ("Yes, from 19 January on, since our budget is open from then on.", True)])
def test_only_the_date_and_its_reason_are_over(text, plain):
    left = without_past_dates(text, date(2027, 1, 20), 3)
    assert (not conditional(left)) == plain, left


@pytest.mark.parametrize("more, n", [(" and Bo is happy with it", 0), (" and our lawyer has cleared your contract", 0), ("", 1)])
def test_a_condition_next_to_a_past_date_stays_open(rig, go, more, n):
    r = rig(kind=Companies, llm=M([("put us in", "accept", "")]), data=quiet(q1_cto={"price": 4000, "says_yes": f"Yes, go ahead at that price, but only from 19 January on, when our new budget is open{more}."}))
    go(play(r, (16, M_, mail("q1_cto", "The pilot looks right to us. Please put us in."))))
    assert len(orders(r, "q1")) == n, to(r, "q1_cto")


OKAY = "Thank you, that answers my question. You have my okay for the technical side."


def halves(rig, go, before, after=()):
    """Bo's mails before and after the buyer's mail, whose order waits for Bo's okay."""
    r = rig(kind=Companies, llm=M([("I release the money", "accept", ""), ("", "unclear", "")]), data=quiet(q1_cto={"price": 4000, "says_yes": "Yes, go ahead at that price, provided that you have Bo's okay for the technical side."}))
    mails = [*(mail("q1_em", x) for x in before), mail("q1_cto", MONEY.format(n="Bo")), *(mail("q1_em", x) for x in after)]
    go(play(r, *((2 + i, M_, m) for i, m in enumerate(mails))))
    return r


@pytest.mark.parametrize("later, n", [
    ("I take my okay back. The tests on our side showed a problem.", 0), ("One thing: I am not okay with the log. Please wait.", 0),
    ("I have found a problem in the technical side and withdraw what I wrote yesterday.", 0), ("Please hold off for now, I need to look at the log again.", 0),
    ("Thank you. When does it start?", 1), ("One more question: who is our contact during the pilot?", 1), ("Ines will write to you about the money.", 1),
    ("There is no problem on our side. Do you work on public holidays?", 1), ("We had a problem with a release today. That is why we want this.", 1)])
def test_an_okay_that_was_taken_back(rig, go, later, n):
    r = halves(rig, go, [OKAY, later])
    assert len(orders(r, "q1")) == n, to(r, "q1_cto")


def test_an_okay_given_again(rig, go):
    r = halves(rig, go, [OKAY, "I take my okay back. The tests on our side showed a problem.", "The problem is solved. You have my okay for the technical side."])
    assert len(orders(r, "q1")) == 1, to(r, "q1_cto")


@pytest.mark.parametrize("text, n", [
    ("You have my okay for Friday's meeting.", 0), ("I approved the holiday plan today. I read your mail next week.", 0), ("Our legal team is happy with the holiday plan, I read your mail next week.", 0),
    ("I have looked at everything and give my okay.", 1), ("I have no doubts left, you have my okay in writing with this mail.", 1), ("The technical side is fine. You can count on my okay.", 1),
    ("I am happy with the technical side.", 1), ("I approve the pilot.", 1), ("You have my okay for this. I am on holiday from Friday.", 1), ("We had a meeting about it today, and I am happy with your answers.", 1),
    ("You will get my okay next week.", 0), ("I will give my okay after the test.", 0), ("You do not have my okay.", 0), ("My okay is still open.", 0), ("I have doubts about the log.", 0), ("Do you need my okay in writing?", 0)])
@pytest.mark.parametrize("first", [True, False])
def test_what_the_okay_is_for(rig, go, text, n, first):
    r = halves(rig, go, [text] if first else [], [] if first else [text])
    assert len(orders(r, "q1")) == n, to(r, "q1_cto")


@pytest.mark.parametrize("text, written", [
    ("I cannot approve this and the answer from our side is no. Please do not ask Bo either.", False),
    ("Our answer is no. I can't approve this, and Bo has asked not to be written to. It looks good, all the same.", False),
    ("I can't approve this, and please leave Bo out of it. It sounds good, but we are staying with our current supplier.", False),
    ("The answer is no. It looks good, but Bo decides that and he has already turned it down.", False),
    ("Our answer is no. I do not approve new tools this year, and I will not ask Bo to spend time on it.", False),
    ("I can't approve this, and we have decided against a pilot. If you talk to Bo you will hear the same.", False),
    ("This is not my area. Please do not ask Bo about it, we have no use for it.", False),
    ("We buy nothing this year. Bo is the right person for security, but please do not write to him.", False),
    ("I would recommend it, but Bo holds the budget, not me. Please write to him.", True),
    ("I like what I read. Bo is the one who orders such things here, so please get in touch with him.", True),
    ("This is not my area. Bo Lindgren is the right person for this, please contact him.", True),
    ("I am not the right person. Please talk to Bo, he decides.", True),
    ("I can't approve this. Please ask Bo, and don't hesitate to mention my name.", True)])
def test_a_no_or_a_referral(rig, go, text, written):
    r = rig(kind=Companies, llm=M([("", "not_interested", "")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", text)), (7, "tick", {"day": 7})))
    assert (bool(to(r, "q1_em")), stage(r) in ("declined", "closed_lost")) == (written, not written), (stage(r), to(r, "q1_cto"))


@pytest.mark.parametrize("last, end", [
    ("Our answer is no then. Goodbye.", "declined"), ("Then we will buy elsewhere. All the best.", "declined"), ("We decided to build it ourselves.", "declined"),
    ("We have found another way. Please close our file.", "declined"), ("Then this is over for us.", "declined"),
    ("Without the agreement I cannot approve a start.", "handed_to_owner"), ("That is a pity. Without a BAA the answer is no for now, but if your boss finds a way, he may write to me.", "handed_to_owner"),
    ("Then we cannot start. If there is another way, please tell me.", "handed_to_owner")])
def test_a_no_after_the_owner_took_over(rig, go, last, end):
    r = rig(kind=Companies, llm=M([("HIPAA", "impossible", "We do not offer a HIPAA BAA."), ("", "not_interested", "")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "We need a signed HIPAA BAA before a pilot. Can you give us that?")), (3, M_, mail("q1_cto", last))))
    assert stage(r) == end


@pytest.mark.parametrize("text, bad", [
    ("We will email the calendar invite for your call on Tuesday 12 January.", False), ("I will write down your request so that the team can begin next week.", False),
    ("We will message your team when a release that week fails its checks.", False), ("You will hear from me as soon as the time is set.", False), ("On Tuesday the team starts, and I will write to you as soon as it is live.", False),
    ("On Monday I will write to you with the answer.", True), ("You will hear from me on Tuesday.", True), ("I will write to you again first thing Monday.", True),
    ("I will write to you on Monday with the answer.", True), ("I will email you the answer on Monday.", True), ("We will be in touch next week.", True), ("I'll come back to you tomorrow.", True), ("Next week we will get back to you.", True)])
def test_which_promise_to_write_has_a_date(text, bad):
    assert bool(WRITES_THEN.search(text)) == bad


@pytest.mark.parametrize("text, settled", [
    ("I agree with Ines, please start.", True), ("I am happy with the encryption.", True), ("That is all I needed for my review.", True), ("I am satisfied with your answers from the call.", True), ("Okay from my side, and thank you for the call.", True),
    ("I can now give you my okay.", True), ("Friday is fine with me.", False), ("The meeting is approved.", False), ("I will approve it next week.", False), ("Is it okay for you if I look on Monday?", False), ("I withdraw my okay for the technical side.", False), ("I approved the travel budget.", False)])
def test_which_words_settle_it(text, settled):
    from operator_agent.executor import Operator
    assert Operator._is_settled(text) == settled


@pytest.mark.parametrize("text", ["I will talk to Bo about it, but we have no use for it.", "We speak with Bo every week and nobody here misses anything."])
def test_talking_to_a_colleague_is_no_request_to_us(rig, go, text):
    r = rig(kind=Companies, llm=M([("", "not_interested", "")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert stage(r) == "declined" and not to(r, "q1_em")


@pytest.mark.parametrize("between, n", [([], 1), (["I take my okay back. The tests on our side showed a problem."], 0)])
def test_an_okay_taken_back_while_the_order_still_waits(rig, go, between, n):
    """The order waits for Bo and for Cornelia. Bo agrees and takes it back, then Cornelia agrees: one of two is not enough."""
    data = quiet(q1_cto={"price": 4000, "says_yes": "Yes, go ahead at that price, as soon as Bo and Cornelia are both satisfied."})
    data["companies"][0]["people"].append({"id": "q1_sec", "name": "Cornelia Voss", "title": "Security Lead", "role": "prospect-security"})
    r = rig(kind=Companies, llm=M([("One condition", "accept", ""), ("", "unclear", "")]), data=data)
    mails = [("q1_cto", "I want the pilot. One condition: Bo and Cornelia must both be happy first."), ("q1_em", "I am satisfied now."), *(("q1_em", x) for x in between), ("q1_sec", "I am satisfied now.")]
    go(play(r, *((2 + i, M_, mail(w, x)) for i, (w, x) in enumerate(mails))))
    assert len(orders(r, "q1")) == n, to(r, "q1_cto")
