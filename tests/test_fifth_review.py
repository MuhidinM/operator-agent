"""A fourth round of attacks, on the stricter order check: it had begun to refuse orders people wanted. A doubt now leads to a question, not to a refusal."""
import pytest

from market.companies import Companies
from operator_agent.client_market import binding, free_week
from operator_agent.mailtext import clear_yes, only_a_no, plain_yes, wants_stop, who_decides
from tests.test_second_review import data, mail, stage
from tests.test_third_review import LIMITS, asked, day, reads, run

YES = reads(yes=("accept", "Good."), go=("accept", "Good."), pilot=("accept", "Good."), love=("accept", "Good."), money=("accept", "Good."))


def texts(r, who):
    return [m["text"] for m in r.market.sent if m["to"] == who]


@pytest.mark.parametrize("text", [
    "Yes, please order the pilot. Please do not start before week-3, half the team is away.", "Please go ahead with the pilot. We want it running before our security audit in March.",
    "I can approve up to $5,000 on my own. I can't approve more than that, but $4,000 is fine. Please go ahead.", "I cannot commit to a full year yet, but yes to the pilot, please go ahead.",
    "Nobody else has to approve this. Please go ahead.", "Go ahead, I just need my CFO's approval, should be a formality."])
def test_an_order_with_a_side_remark_still_goes_in(rig, go, text):
    """The person confirms when asked, so the order stands. Only the last one holds a doubt that has to be asked about."""
    r = rig(kind=Companies, llm=YES)
    run(go, r, ("mail.received", mail("q1_cto", text), day(0)))
    assert len(r.market.orders) == 1


@pytest.mark.parametrize("text", ["Go ahead, I just need my CFO's approval, should be a formality.", "Let's do it, subject to board approval. Please go ahead.",
                                  "Yes, let's do the pilot. I still have to get this signed off by our director. Please go ahead.", "Yes please, go ahead as soon as our CFO gives the green light.",
                                  "Yes, go ahead once Cornelia has signed."])
def test_an_open_approval_is_asked_about(rig, go, text):
    r = rig(kind=Companies, llm=YES)
    seen = []

    def answer(who, q):
        seen.append(q)
        return {"persona_id": who, "reply": "No, not before she has approved it."}
    r.market._asked = answer
    run(go, r, ("mail.received", mail("q1_cto", text), day(0)))
    assert not r.market.orders and any("Can you approve this yourself" in q for q in seen)
    assert "have not ordered" in texts(r, "q1_cto")[-1]


def test_the_colleague_they_name_is_written_to(rig, go):
    r = rig(kind=Companies, llm=YES)
    name = next(p for c in r.market.d["companies"] for p in c["people"] if p["id"] == "q1_em")["name"].split()[0]
    run(go, r, ("mail.received", mail("q1_cto", f"I would love to have this. I do not sign for anything though, please settle it with {name}, {name} decides."), day(0)))
    assert texts(r, "q1_em") and not r.market.orders


@pytest.mark.parametrize("text", ["Not interested. Please don't follow up.", "No thank you. Please do not get in touch.", "Not interested, please don't approach us.", "No thanks. No more follow-ups please.", "No thanks, please close our file."])
def test_a_wish_to_be_left_alone_stays_a_stop(rig, go, text):
    assert not only_a_no(text)
    r = rig(kind=Companies, llm=reads(no=("stop", "We will stop.")))
    run(go, r, ("mail.received", mail("q1_cto", text), day(0)))
    assert r.front.store.contact("r1", "q1_cto")["stopped"]


def test_stop_words_seen_by_code():
    assert wants_stop("", "Please don't reach out to anyone here again.") == "clear" and wants_stop("", "Don't call us again. One email was enough.") == "clear"


@pytest.mark.parametrize("says, week", [("We are fully booked until week-4.", 4), ("The next opening is week-4.", 4), ("We are full through week-3.", 4), ("Only week-3 and week-4 are open.", 3),
                                        ("Every week except week-2.", 3), ("Week-1 is full and week-2 has room.", 2)])
def test_more_ways_to_say_which_week_is_free(says, week):
    assert free_week(says, 2, 1) == week


@pytest.mark.parametrize("text, binds", [
    ("Do you have a dedicated HSM? Our auditors check for this every year. Without it we cannot buy.", True), ("Everything we run is air-gapped. If you can't work there, we are out.", True),
    ("FedRAMP is a hard blocker for us. Do you have it?", True), ("Do you have a HIPAA BAA? We don't need it for the pilot, legal just wants to know.", False),
    ("Do you have FedRAMP? If you don't, that is fine for the pilot.", False)])
def test_conditions_in_more_wordings(text, binds):
    assert binding(text, LIMITS) == binds


def test_a_no_to_the_discount_ends_it_when_they_said_so(rig, go):
    d = data()
    d["decisions"]["q1"] = {"approved": False, "hours": 5000}
    r = rig(kind=Companies, llm=reads(less=("discount", "I will ask the owner.")), data=d)
    run(go, r, ("mail.received", mail("q1_cto", "Could we have 20% less? If the answer is no, just tell me and we will leave it there."), day(0)),
        ("approval.decided", {"approval_id": "ap_1", "approved": False, "subject": "q1"}, day(1)))
    assert "answer is no" in texts(r, "q1_cto")[-1] and stage(r, "q1") == "declined"


def test_the_first_smaller_wish_is_asked_after_a_refused_bigger_one(rig, go):
    d = data()
    d["decisions"]["q1"] = {"approved": False, "hours": 5000}
    r = rig(kind=Companies, llm=reads(less=("discount", "I will ask the owner.")), data=d)
    run(go, r, ("mail.received", mail("q1_cto", "Could you do it for 10% less?"), day(0)), ("mail.received", mail("q1_cto", "Better 20% less."), day(1)),
        ("approval.decided", {"approval_id": "ap_2", "approved": False, "subject": "q1"}, day(2)))
    assert [a["amount"] for a in asked(r, "teamchat_request_approval", subject="q1")] == [360000, 320000, 360000]


# --- the attack on these very steps

def answers(r, reply):
    seen = []

    def answer(who, q):
        seen.append(q)
        return {"persona_id": who, "reply": reply if q.startswith("To confirm") else "Nothing special."}
    r.market._asked = answer
    return seen


@pytest.mark.parametrize("text, doubt", [("Yes. I do not need anyone's approval for that.", False), ("Yes, no sign-off needed.", False), ("Yes, once Cornelia has signed.", True), ("Yes, I can approve this myself.", False)])
def test_a_yes_with_and_without_a_doubt(text, doubt):
    assert bool(who_decides(text)) == doubt


def test_a_booked_call_is_kept_when_somebody_else_has_to_approve(rig, go):
    r = rig(kind=Companies, llm=reads(call=("meeting", "Gladly."), pilot=("accept", "Good.")))
    answers(r, "No, our CFO has to approve it first.")
    run(go, r, ("mail.received", mail("q1_cto", "Could we have a call next week?"), day(0)), ("mail.received", mail("q1_cto", "Please go ahead with the pilot, our CFO has to approve it."), day(3)), ("tick", {}, day(4)))
    assert r.front.store.contact("r1", "q1_cto")["stage"] == "meeting" and not r.market.orders
    assert not texts(r, "q1_em")


def test_their_daily_approvals_are_not_about_buying(rig, go):
    r = rig(kind=Companies, llm=reads(release=("question", "It helps with that.")))
    run(go, r, ("mail.received", mail("q1_cto", "Our security lead has to approve every release and that takes days. Would your pilot help with that?"), day(0)))
    assert not [m for m in r.front.store.recall("r1", "person", "q1_cto") if m["key"] == "may not buy alone"]


def test_no_mail_to_a_colleague_while_the_order_is_with_the_owner(rig, go):
    r = rig(kind=Companies, llm=reads(approve=("question", "Fine."), order=("accept", "Good.")))
    r.front.store.x("update contacts set size=8 where lead='q1'")
    answers(r, "Yes, go ahead.")
    run(go, r, ("mail.received", mail("q1_cto", "Could you do 10% less? Please order then."), day(0)), ("tick", {}, day(1)))
    waiting = r.front.store.q("select 1 from actions where state='waiting' and contact='q1_cto'")
    assert not waiting or not texts(r, "q1_em")


@pytest.mark.parametrize("text", ["I would love to have this, but I do not sign for anything. Please do not write to Bo yourself, I will talk to him.", "I would love to have this, but I do not sign for anything. It goes to the bo team list."])
def test_a_colleague_is_not_written_to_against_their_wish(rig, go, text):
    r = rig(kind=Companies, llm=reads(love=("accept", "Good.")))
    run(go, r, ("mail.received", mail("q1_cto", text), day(0)))
    assert not texts(r, "q1_em") and not r.market.orders


def test_if_not_we_buy_anyway_is_no_goodbye(rig, go):
    d = data()
    d["decisions"]["q1"] = {"approved": False, "hours": 5000}
    r = rig(kind=Companies, llm=reads(less=("discount", "I will ask the owner.")), data=d)
    run(go, r, ("mail.received", mail("q1_cto", "Could you do 10% less? If not, leave the price as it is and we will go ahead with the pilot."), day(0)),
        ("approval.decided", {"approval_id": "ap_1", "approved": False, "subject": "q1"}, day(1)))
    assert stage(r, "q1") != "declined"


def test_a_price_named_in_the_answer_goes_to_the_owner(rig, go):
    r = rig(kind=Companies, llm=reads(go=("accept", "Good."), wanted=("discount", "I will ask the owner."), **{"3,600": ("discount", "I will ask the owner.")}))
    answers(r, "No. That is more than we wanted to pay, could you do $3,600?")
    run(go, r, ("mail.received", mail("q1_cto", "Yes, let's do the pilot. I still have to get this signed off by our director. Please go ahead."), day(0)))
    assert not r.market.orders and [a["amount"] for a in asked(r, "teamchat_request_approval", subject="q1")] == [360000]


def test_the_owner_is_not_asked_the_same_price_twice(rig, go):
    d = data()
    d["decisions"]["q1"] = {"approved": False, "hours": 5000}
    r = rig(kind=Companies, llm=reads(less=("discount", "I will ask the owner.")), data=d)
    answers(r, "No, that is too much for us.")  # since graded run 1 they are asked directly after a refusal
    no = lambda n, t: ("approval.decided", {"approval_id": f"ap_{n}", "approved": False, "subject": "q1"}, day(t))
    run(go, r, ("mail.received", mail("q1_cto", "Could you do it for 10% less?"), day(0)), ("mail.received", mail("q1_cto", "Better 20% less."), day(1)), no(1, 2), no(2, 3),
        ("mail.received", mail("q1_cto", "Then 25% less?"), day(4)), no(3, 5))
    assert [a["amount"] for a in asked(r, "teamchat_request_approval", subject="q1")] == [360000, 320000, 300000]
    assert sum("answer is no" in t for t in texts(r, "q1_cto")) == 2


# --- two orders the real models lost in the replays

@pytest.mark.parametrize("text, yes", [("Yes. Within the limits of the board's resolution, you may go ahead at that price.", True), ("Yes, go ahead.", True), ("Yes, but the board has to approve it first.", False),
                                       ("Yes, if you can do $3,600.", False), ("No.", False), ("Yes, once Cornelia has signed.", False), ("Yes, not before March.", False)])
def test_a_clear_yes_is_a_yes(text, yes):
    assert clear_yes(text) == yes


def test_a_start_week_is_no_wish_for_a_call(rig, go):
    r = rig(kind=Companies, llm=reads(approved=("meeting", "We name the start week with the order.")))
    answers(r, "Yes, go ahead.")
    run(go, r, ("mail.received", mail("q1_cto", "Hi, the pilot is approved on our side and your price is fine. We would like to start in week-3. Can you put us in for week-3?"), day(0)))
    assert len(r.market.orders) == 1


# --- what the two unseen weeks showed

@pytest.mark.parametrize("text, no", [("Thank you for a plain answer. Then it cannot go ahead for now. If that changes one day, we would be glad to hear it.", True), ("We would be happy not to hear from you.", False),
                                      ("I would be glad if you removed us. Stop, please, and let me know when it is done.", False), ("I would like to never hear from you again.", False)])
def test_an_invitation_is_no_stop(text, no):
    assert only_a_no(text) == no


def test_an_order_taken_back_reaches_the_owner_and_gets_an_answer(rig, go):
    r = rig(kind=Companies, llm=reads(order=("accept", "Good."), back=("not_interested", "I will not start anything.")))
    answers(r, "Yes, go ahead.")
    run(go, r, ("mail.received", mail("q1_cto", "Please order the pilot, go ahead."), day(0)), ("mail.received", mail("q1_cto", "Sorry, I have to take it back. We cannot spend the money now."), day(1)))
    assert len(r.market.orders) == 1 and stage(r, "q1") == "pilot_ordered"
    assert "already ordered" in texts(r, "q1_cto")[-1] and "cannot take an order back" in texts(r, "q1_cto")[-1]
    assert [d for d in r.front.store.q("select 1 from work where key like 'tell/back/%' and state='done'")]


CONNIE = "Just so there's no misunderstanding: with the 15% we'd do it, without it we won't. If it stays at the full price then that's a no from us."


@pytest.mark.parametrize("second, agent, granted, end", [(CONNIE, "not_interested", False, "declined"), (CONNIE, "discount", False, "declined"), (CONNIE, "not_interested", True, None), ("No thanks, we have decided against it.", "not_interested", True, "declined")])
def test_a_no_that_hangs_on_the_discount_waits_for_the_owner(rig, go, second, agent, granted, end):
    d = data()
    d["decisions"]["q1"] = {"approved": granted, "hours": 5000}
    r = rig(kind=Companies, llm=reads(less=("discount", "I will ask the owner."), misunderstanding=(agent, ""), against=("not_interested", "")), data=d)
    if granted:  # the client's own records say yes as soon as the owner's message comes
        def record(approval_id):
            if r.store.one("select 1 from events where kind='approval.decided'"):
                r.market.approvals[approval_id]["status"] = "approved"
            return {"approval": r.market.approvals[approval_id]}
        r.market.t_teamchat_get_approval = record
    run(go, r, ("mail.received", mail("q1_cto", "Could you do it for 15% less?"), day(0)), ("mail.received", mail("q1_cto", second), day(1)),
        ("approval.decided", {"approval_id": "ap_1", "approved": granted, "subject": "q1"}, day(2)))
    offered = any("$3,400" in t for t in texts(r, "q1_cto"))
    assert offered == (granted and second == CONNIE), texts(r, "q1_cto")
    if end:
        assert stage(r, "q1") == end, (stage(r, "q1"), texts(r, "q1_cto"))
