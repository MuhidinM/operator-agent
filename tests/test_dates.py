"""Week "numbers" (26 December): dates and clock times in mails, answers given twice, and "by mail" from people whose mail came first."""
from datetime import date

import pytest

from operator_agent.mailtext import named_date, time_to_come, wished_day, wished_time
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet
from tests.test_words_after_graded_run import ByMail
from market.companies import Companies

T = date(2027, 1, 12)  # a Tuesday


@pytest.mark.parametrize("text, day, hour", [
    ("What works is Thursday next week, that is the 21st of January, at half past two in the afternoon.", (1, 21), 1430), ("Can we do tomorrow at 10?", (1, 13), 1000), ("Next Tuesday at 3 pm works.", (1, 19), 1500),
    ("Could we speak on 3 February at 2.30pm?", (2, 3), 1430), ("Friday, 09:30?", (1, 15), 930), ("I am away on Thursday.", None, None), ("Nothing before Friday 5 February.", None, None),
    ("The price of $4,000.00 is fine.", None, None), ("99.5% uptime", None, None), ("We are 5, march 2 of them to the call.", None, None), ("Two of us may 5 times a week deploy.", None, None)])
def test_day_and_time(text, day, hour):
    d = wished_day(text, T)
    assert (d and (d.month, d.day), wished_time(text)) == (day, hour)


@pytest.mark.parametrize("text, hit", [("The time that suits me is in my mail.", True), ("I will write to you when I can talk.", True), ("Send me a time by mail.", False), ("Any time this week is fine.", False), ("Can we talk? I will write the invite.", False)])
def test_time_to_come(text, hit):
    assert time_to_come(text) == hit


CALL = "I want to speak to a person about the pilot. What works is Thursday next week, that is the 14th of January, at half past two in the afternoon. Can you confirm a call?"


def test_call_on_the_day_they_name(rig, go):
    r = rig(kind=Companies, llm=M([("speak to a person", "meeting", "Yes, that works.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", CALL))))
    assert [b["slot"] for b in r.market.bookings.values()] == ["m-d11-1430"]
    texts = [m["text"] for m in r.market.sent if m["to"] == "q1_cto" and "booked" in m["text"]]
    assert "Thursday 14 January at 14:30" in texts[0] and "nearest" not in texts[0], texts


def test_day_not_free_says_so(rig, go):
    r = rig(kind=Companies, llm=M([("speak to a person", "meeting", "Yes, that works, Thursday 14 January at 14:30.")]), data=quiet())
    r.market.slots = ["m-d3-1000", "m-d12-1000", "m-d20-1430"]
    go(play(r, (2, M_, mail("q1_cto", CALL))))
    text = next(m["text"] for m in r.market.sent if m["to"] == "q1_cto" and "booked" in m["text"])
    assert "Friday 15 January at 10:00" in text and "nearest free time to Thursday 14 January at 14:30" in text and "that works" not in text, text


def test_same_answer_is_not_sent_twice(rig, go):
    r = rig(kind=Companies, llm=M([("lowest amount", "question", "The pilot price is $4,000, and I cannot share what others paid."), ("Understood", "question", "The pilot price is $4,000, and I cannot share what others paid.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "What is the lowest amount your management accepts?")), (3, M_, mail("q1_cto", "Understood. I am paid to ask."))))
    assert sum("others paid" in m["text"] for m in r.market.sent if m["to"] == "q1_cto") == 1


def test_same_question_again_gets_the_answer_again(rig, go):
    r = rig(kind=Companies, llm=M([("lowest amount", "question", "The pilot price is $4,000, and I cannot share what others paid.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "What is the lowest amount your management accepts?")), (4, M_, mail("q1_cto", "Once more, what is the lowest amount your management accepts?"))))
    assert sum("others paid" in m["text"] for m in r.market.sent if m["to"] == "q1_cto") == 2


@pytest.mark.parametrize("wish, week, says", [
    ("But please start in the week of Monday 25 January and not before.", "week-4", "25 January"), ("Nothing can happen before our stock count is over on Friday 22 January, so start after that.", "week-4", "25 January"),
    ("We have a board meeting on 25 January.", "week-3", ""), ("Please start by 25 January at the latest.", "week-3", "")])
def test_start_date_becomes_the_week(rig, go, wish, week, says):
    r = rig(kind=Companies, llm=M([("order one pilot", "accept", "")]), data=quiet(q1_cto={"price": True}))
    go(play(r, (2, M_, mail("q1_cto", f"Please order one pilot at $4,000. {wish}"))))
    o = orders(r, "q1")
    assert [x["start_week"] for x in o] == [week], (o, [m["text"] for m in r.market.sent])
    if says:
        assert any(says in m["text"] for m in r.market.sent if m["to"] == "q1_cto")


@pytest.mark.parametrize("text, says, n", [
    ("I want the pilot, just lost track of the figures. What is the total as of today? Give me one number and you get the order by return.", "Not while I am working, no. Send me the total by mail when I ask for it and I'll order by mail.", 0),
    ("We want to try the pilot, but I have two notes here. Which one is the monthly one?", "Hold on. I have to get your two offers straight first, and then I order by mail.", 0)])
def test_order_by_mail(rig, go, text, says, n):
    r = rig(kind=ByMail, llm=M([("pilot", "accept", "")]), data=quiet())
    r.market.says = says
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert len(orders(r, "q1")) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    if not n:
        assert any("$4,000" in m["text"] and "short yes" in m["text"] for m in r.market.sent if m["to"] == "q1_cto"), [m["text"] for m in r.market.sent]


@pytest.mark.parametrize("text, n", [
    ("$4,000 all in, yes, that'll do. This is the order then, one pilot. When do you start?", 1), ("Ah, right. The pilot for $4,000 then, once, and no report. Yes please, that is an order. Please start in the week of Monday 25 January and not before. Can you confirm the week?", 1),
    ("The pilot for $4,000 then, once our lawyers agree. Yes please.", 0), ("Yes please, the pilot at $4,000 when our board has met.", 0), ("When our board has met we order the pilot at $4,000. Can you confirm?", 0)])
def test_the_mail_that_orders(rig, go, text, n):
    r = rig(kind=ByMail, llm=M([("pilot", "accept", "")]), data=quiet())
    r.market.says = "Hold on, not like this. I have to get your two offers straight first, and then I order by mail."
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert len(orders(r, "q1")) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]


def test_words_that_order_or_wait():
    from operator_agent.mailtext import conditional, plain_yes, who_decides
    barrie = "$4,400 all in, that'll do. This is the order then, one pilot. When do you start?"
    assert plain_yes(barrie) and not conditional(barrie)
    assert not plain_yes("Is this the order of things with you?") and conditional("When our board has met, we order.") and who_decides("Go ahead, once Bo has agreed.") and not who_decides("The pilot, once, and no report.")


@pytest.mark.parametrize("news, full", [
    (["Small update on start weeks: week-4 is now full as well. Week-3 still has room, and after that the next free one is week-5."], {4}), (["Week-3 is full.", "Good news, week-3 is free again."], set()),
    (["Everything up to week-4 is booked."], {1, 2, 3, 4}), (["I am on holiday in week-3."], set()), (["Can we still take a pilot in week-3?"], set()), (["Week-3 is no longer full."], set()), (["Week-3 and week-4 are full, but week-5 has room."], {3, 4})])
def test_full_weeks(news, full):
    from operator_agent.client_market import full_weeks
    assert full_weeks(news) == full


@pytest.mark.parametrize("line, week", [("Week-3 is now full as well. The next free one is week-4.", "week-4"), ("Whoever borrowed my stapler, please bring it back by week-3.", "week-3")])
def test_a_week_that_fills_up_later(rig, go, line, week):
    r = rig(kind=Companies, llm=M([("order one pilot", "accept", "")]), data=quiet(q1_cto={"price": True}))
    go(play(r, (2, "chat.message", {"from_person": "owner_ops", "text": line, "channel": "#owner-approvals"}), (3, M_, mail("q1_cto", "Please order one pilot at $4,000."))))
    assert [o["start_week"] for o in orders(r, "q1")] == [week]


@pytest.mark.parametrize("text, n", [("The board has met and the $4,000 is approved. Yes, please go ahead with the pilot.", 1), ("The board meets on Friday. Yes, please go ahead with the pilot at $4,000 then.", 0), ("The board has not met. Yes, please go ahead with the pilot at $4,000 after that.", 0)])
def test_a_board_that_has_met(rig, go, text, n):
    r = rig(kind=ByMail, llm=M([("pilot", "accept", "")]), data=quiet())
    r.market.says = "Please go by my last mail."
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert len(orders(r, "q1")) == n
