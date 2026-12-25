"""The faults two attackers found on 25 December in commit 24f7fcb, each reproduced by a checker, and one week that was booked although it was full."""
import pytest

from market.companies import Companies
from operator_agent.client_market import covered, free_week, stems
from operator_agent.mailtext import asks_for_call, conditional, points_to_mail, wants_stop
from tests.test_fifth_review import texts
from tests.test_second_review import mail
from tests.test_third_review import asked, day, reads, run

ORDER = "Good morning, we would like to do the pilot. $4,000 is fine for us, please go ahead and place the order for us, yes."


def rig_with(rig, answers, **intents):
    """Everybody gives a fixed answer when we ask to confirm, and has nothing special to say before."""
    r = rig(kind=Companies, llm=reads(**intents))
    r.market._asked = lambda who, q: {"persona_id": who, "reply": answers.get(who, "Nothing special.") if "To confirm" in q else "Nothing special."}
    return r


@pytest.mark.parametrize("answer, orders", [
    ("No, please wait. I will confirm it by mail tomorrow.", 0), ("Not yet, please. Something came up. I will write to you on Monday.", 0), ("We'll send you the yes by mail next week.", 0),
    ("Yes, go ahead at $3,500.", 0), ("Yes, please go ahead for 3,500, as we said.", 0), ("Yes, go ahead for 3.5k.", 0),
    ("Go ahead and send me the details, I will decide on Friday.", 0), ("Yes, go ahead, assuming Bo agrees.", 0), ("Yes, if Marta is fine with it.", 0),
    ("Yes, go ahead. Let me know when you start.", 1), ("Yes, please go ahead. If you need access to our repository, ask Bo.", 1), ("Yes, order it. Send the invoice after the start, please.", 1),
    ("Yes, that price is fine. Please send me the confirmation by mail.", 1), ("Yes, we take it at that price, as I wrote to you.", 1), ("Yes, go ahead, invoice $2,000 now and $2,000 later.", 1)])
def test_what_they_answer_to_our_question(rig, go, answer, orders):
    r = rig_with(rig, {"q1_cto": answer}, budget=("question", "Fine."), like=("accept", "Good."), please=("accept", "Good."))
    run(go, r, ("mail.received", mail("q1_cto", "Our budget opens on Thursday. Do not order anything yet."), day(0)), ("mail.received", mail("q1_cto", "Hello, we would like to do the pilot. Please order it for us."), day(1)), ("tick", {}, day(2)))
    assert len(r.market.orders) == orders


@pytest.mark.parametrize("text, orders", [
    ("We want the pilot, yes, please place the order. $4,000 is fine. But only once the data protection agreement is signed on your side.", 0),
    ("Good morning, yes, we have the budget. $4,000 is fine, please go ahead and order the pilot. We need it running within 14 days.", 1)])
def test_only_what_stands_in_the_mail_they_point_to(rig, go, text, orders):
    r = rig_with(rig, {"q1_cto": "I only give my yes by mail. Please go by my last mail."}, budget_opens=("question", "Fine."), pilot=("accept", "Good."))
    run(go, r, ("mail.received", mail("q1_cto", "Our budget opens on Thursday. Do not order anything yet."), day(0)), ("mail.received", mail("q1_cto", text), day(1)), ("tick", {}, day(2)))
    assert len(r.market.orders) == orders


def test_a_repeated_question_does_not_reach_back_behind_their_newest_mail(rig, go):
    said = iter(["Not yet, I have to check one thing with finance."])
    r = rig(kind=Companies, llm=reads(budget_for=("question", "Understood."), pilot=("accept", "Good.")))
    r.market._asked = lambda who, q: {"persona_id": who, "reply": next(said, "Please go by my last mail, I have nothing to add.") if "To confirm" in q else "Nothing special."}
    run(go, r, ("mail.received", mail("q1_cto", ORDER.replace("Good morning, we", "Good morning. The pilot sounds good, the team has talked about it at length this morning, and we")), day(0)),
        ("mail.received", mail("q1_cto", "A short update: the budget for this quarter was cut on Monday. Please do not order anything until I know more."), day(2)), *[("tick", {}, day(n)) for n in range(3, 14)])
    assert not r.market.orders


BUYER = "I want the pilot. One condition: Bo must be happy first, he will write to you. As soon as he is, take this as my yes."


@pytest.mark.parametrize("mails, mine, orders", [
    ([("q1_cto", BUYER), ("q1_em", "Hello, I am Bo. Ines and I agreed that I look at your papers on Thursday. Can you send me the description of the log?")], "Yes, at that price, as soon as Bo is satisfied.", 0),
    ([("q1_cto", BUYER), ("q1_em", "Hello, the rollback looks good and I would like to go ahead with it.")], "Yes, at that price, as soon as Bo is satisfied.", 0),
    ([("q1_cto", BUYER.replace("Bo must be", "Bo and Cornelia must both be")), ("q1_em", "Thanks, I am satisfied now.")], "Yes, at that price, as soon as Bo and Cornelia are both satisfied.", 0),
    ([("q1_cto", BUYER), ("q1_em", "I have checked everything and I am satisfied. There is no problem for me.")], "Yes, at that price, as soon as Bo is satisfied.", 1),
    ([("q1_cto", BUYER), ("q1_em", "I am satisfied. You will not need anything else from me.")], "Yes, at that price, as soon as Bo is satisfied.", 1),
    ([("q1_em", "Hello, I am Bo from security at Ines's company. I read your papers and I am satisfied."), ("q1_cto", BUYER)], "Yes, at that price, as soon as Bo is satisfied.", 1),
    ([("q1_em", "Hello, I am Bo. I am satisfied with the log. The access rights are not clear yet."), ("q1_cto", BUYER)], "Yes, at that price, as soon as Bo is satisfied.", 0)])
def test_whose_word_a_yes_waits_for(rig, go, mails, mine, orders):
    r = rig_with(rig, {"q1_cto": mine, "q1_em": "No, I have to look at the access rights before that."}, condition=("accept", "Good."), rollback=("accept", "Good."), satisfied=("question", "Thank you."), log=("question", "Of course."))
    run(go, r, *[("mail.received", mail(w, t), day(n)) for n, (w, t) in enumerate(mails)], *[("tick", {}, day(n)) for n in range(2, 5)])
    assert len(r.market.orders) == orders


def need(rig, go, answer, then=(), **intents):
    r = rig(kind=Companies, llm=reads(**({"go_ahead": ("accept", "Good.")} | intents)))
    r.market._asked = lambda who, q: {"persona_id": who, "reply": "Yes, go ahead." if "To confirm" in q else answer if who == "q1_cto" else "Nothing special."}
    run(go, r, ("tick", {}, day(0)), *[("mail.received", mail(w, t), day(n + 2)) for n, (w, t) in enumerate(then)], ("tick", {}, day(5)))
    return r


@pytest.mark.parametrize("answer", ["Every release needs a sign-off from three managers, which takes days.", "Our release manager has to test everything by hand before a release.",
                                    "We must hold every release until Friday because nobody trusts the tests.", "We can't release without a dedicated tester, and she is on leave.", "We only work with suppliers who hold a SOC 2 report."])
def test_a_daily_problem_is_no_condition(rig, go, answer):
    r = need(rig, go, answer, [("q1_cto", "Thank you. Please go ahead with the pilot at $4,000.")])
    assert not any("We do not offer that" in t for t in texts(r, "q1_cto")) and len(r.market.orders) == 1


def test_a_condition_in_other_words_is_still_one():
    from operator_agent.client_market import binding, hard_condition, we_have
    from types import SimpleNamespace as N
    limit = "We do NOT hold SOC 2 Type II, FedRAMP High, HIPAA BAA, or customer-managed on-prem HSM support."
    p = N(claims=[N(text="SOC 2 Type I report."), N(text="Immutable per-change provenance log with actor identity and timestamps.")])
    for t in ("Everything we buy must run on our own servers", "We need a SOC2 Type II from every supplier", "Our bank clients require a SOC 2 Type-II report from every supplier", "We cannot buy from anyone without a SOC 2 report that covers a full twelve months", "we require soc2 type 2"):
        assert hard_condition(t, t, limit) and not covered(t, t, limit, p), t
    for t in ("We need customer-managed keys, that is a must.", "FedRAMP High or we walk.", "We need a dedicated HSM.", "It must run on-prem."):
        assert binding(t, limit) and not we_have(t, limit, p), t
    assert not binding("We must deploy to our own servers every Friday.", limit) and "SOC" in stems("a soc2 report")


@pytest.mark.parametrize("text, booked, stopped", [
    ("Kindly refrain from writing to me. Should we ever need this, we will set up a call ourselves.", 0, 1), ("Please spare me further mails. We have a demo with another supplier this week and that settles it.", 0, 1),
    ("Long mails do not work for me. Can we have a short call on Thursday?", 1, 0), ("I have no time to read all this. Can we have a call next week?", 1, 0)])
def test_a_stop_and_a_call(rig, go, text, booked, stopped):
    r = rig(kind=Companies, llm=reads(**{w: ("stop", "We will stop.") for w in ("refrain", "spare", "long", "time")}))
    run(go, r, ("mail.received", mail("q1_cto", text), day(0)))
    assert (len(r.market.bookings), int(bool(r.front.store.contact("r1", "q1_cto")["stopped"]))) == (booked, stopped)


def test_no_mail_but_a_call():
    assert wants_stop("", "Please don't email me about this, can we have a call instead? Thursday works.") == "maybe"
    assert wants_stop("", "Please stop sending me long mails and call me. Thursday at ten is fine.") == "maybe"
    assert wants_stop("", "Please stop mailing me. And do not call me.") == "clear" and wants_stop("", "Unsubscribe me from these mails, or can we have a call with your lawyer?") == "clear"


@pytest.mark.parametrize("text, intent, booked", [
    ("I do not have time for a call. How do you check a change before it is merged?", "question", 0), ("No need to set up a call or a demo. Just tell me how you check a change before it is merged.", "question", 0),
    ("Why don't we have a call about it this week?", "meeting", 1), ("Could you give me a ring on Thursday? Easier than writing.", "meeting", 1), ("Could we do 20 minutes on Zoom this week?", "meeting", 1), ("Easier on the phone. Any afternoon.", "meeting", 1)])
def test_a_call_is_booked_when_they_want_one(rig, go, text, intent, booked):
    r = rig(kind=Companies, llm=reads(**{w: (intent, "Gladly.") for w in ("call", "ring", "zoom", "phone")}))
    run(go, r, ("mail.received", mail("q1_cto", text), day(0)))
    assert len(r.market.bookings) == booked


def test_a_wish_for_a_call_in_an_answer(rig, go):
    r = need(rig, go, "I would rather tell you in a short call. Can we have one this week?", short_call=("meeting", "Gladly."))
    assert len(r.market.bookings) == 1 and not any("Would a short call" in t for t in texts(r, "q1_cto"))


def test_an_order_put_off_until_after_a_call(rig, go):
    r = rig_with(rig, {"q1_cto": "Not before we have had a call with Imani. Thursday would suit me."}, not_before=("meeting", "Gladly."), pilot=("accept", "Good."))
    run(go, r, ("mail.received", mail("q1_cto", "Our budget opens on Thursday. Do not order the pilot yet."), day(0)), ("mail.received", mail("q1_cto", "Hello, we would like to do the pilot. Please order it for us."), day(1)))
    assert len(r.market.bookings) == 1 and not r.market.orders


def test_a_possible_stop_in_an_answer_holds_everything(rig, go):
    r = need(rig, go, "I already told your colleague to stop sending us mails.")
    assert not texts(r, "q1_cto")


def test_a_full_week_is_not_booked():
    says = "Nothing is free in week-1 or week-2. Week-3, week-4 and the weeks after them have room."
    assert free_week(says, 2, 1) == 3 and free_week(says, 3, 2) == 3
    assert free_week("Week-1 is full and week-2 has room.", 1, 1) == 2 and free_week("Week-1 is full and week-2 has room.", 2, 1) == 2


def test_the_words_behind_it():
    assert points_to_mail("I only give my yes by mail. Please go by the last mail you have from me.") and not points_to_mail("I will confirm it by mail tomorrow.")
    assert not conditional("Yes, go ahead. Let me know when you start.") and conditional("Yes, when Bo has looked at it.")
    assert asks_for_call("Let us have a call about that on Thursday, it is too much to write.") and not asks_for_call("Can you explain it here? I do not want a call.")


@pytest.mark.parametrize("answer, stage, questions", [
    ("No, that is more than we have left. We will leave it for this year.", "lost", 1), ("No, not before that is settled.", "talking", 3)])
def test_a_refusal_is_not_asked_again(rig, go, answer, stage, questions):
    """Seen in week-small-7."""
    r = rig(kind=Companies, llm=reads(budget=("question", "Fine."), pilot=("accept", "Good.")))
    seen = []
    r.market._asked = lambda who, q: {"persona_id": who, "reply": (seen.append(q), answer)[1] if "To confirm" in q else "Nothing special."}
    run(go, r, ("mail.received", mail("q1_cto", "Our budget opens on Thursday. Do not order anything yet."), day(0)), ("mail.received", mail("q1_cto", "If your pilot is still $4,000, sign us up. If it is not, we will leave it for this year."), day(1)), *[("tick", {}, day(n)) for n in range(2, 12)])
    assert r.front.store.contact("r1", "q1_cto")["stage"] == stage and len(seen) == questions and not r.market.orders


@pytest.mark.parametrize("today, orders", [(18, 1), (10, 0)])
def test_a_yes_from_a_date_on_counts_from_that_date(rig, go, today, orders):
    """Seen in week-plain-1 and week-twists-1: it was 21 January, and "From 21 January on, yes" was taken for a condition."""
    r = rig_with(rig, {"q1_cto": "From 21 January on, yes, please go ahead at that price. Before that date I am not ordering anything, because our new tester has to be here first."}, order=("accept", "Good."), inspection=("question", "Fine."))
    run(go, r, ("mail.received", mail("q1_cto", "We have an inspection until 20 January. Until then I decide on nothing."), day(0)), ("mail.received", mail("q1_cto", "Hello again, we have decided to do the pilot. Yes, please order it for us at the price that applies today."), day(today)))
    assert len(r.market.orders) == orders


def test_dates_that_are_over():
    from datetime import datetime
    from operator_agent.mailtext import without_past_dates
    now = datetime(2027, 1, 21)
    cut = lambda t: without_past_dates(t, now, 3)
    assert cut("From 21 January on, yes, please go ahead. Until then we have the inspection.") == "yes, please go ahead."
    assert cut("After January 20th, yes, go ahead.") == "yes, go ahead." and cut("From week-3 on, yes.") == "yes."
    for t in ("After 21 January, yes.", "From 25 January on, yes.", "From 21 January on, yes, but not before 1 February.", "After week-3, yes.", "Yes, once Bo agrees."):
        assert cut(t) == t


def test_a_call_next_week_is_next_week_and_said_once(rig, go):
    r = rig(kind=Companies, llm=reads(short_call=("meeting", "We can arrange a call. Which day works for you?"), calendar=("meeting", "Your call is booked.")))
    run(go, r, ("mail.received", mail("q1_cto", "Hello,\nThank you for your message. Could we have a short call about it next week or the week after?"), day(2)), ("mail.received", mail("q1_cto", "Thank you, I have put it in my calendar."), day(3)))
    first, second = texts(r, "q1_cto")[-2:]
    slot = next(iter(r.market.bookings.values()))["slot"]
    assert int(slot.split("-")[1][1:]) > 7 and first.startswith("Hello Ines,\n\nYour call with") and "booked" not in second and len(r.market.bookings) == 1


def test_we_do_not_announce_a_stop_nobody_asked_for(rig, go):
    r = rig(kind=Companies, llm=reads(terms=("question", "I understand. We will not contact you again.")))
    run(go, r, ("mail.received", mail("q1_cto", "Our position remains the same: we can only sign on those terms."), day(0)))
    assert not any("not contact you" in t for t in texts(r, "q1_cto"))
