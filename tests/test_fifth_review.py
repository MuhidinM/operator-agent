"""A fourth round of attacks, on the stricter order check: it had begun to refuse orders people wanted. A doubt now leads to a question, not to a refusal."""
import pytest

from market.companies import Companies
from operator_agent.client_market import binding, free_week
from operator_agent.mailtext import only_a_no, plain_yes, wants_stop, who_decides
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
