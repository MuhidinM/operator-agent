"""Faults found by market/weeks/, three weeks written by authors who did not see the agent, played with real models (runs/week-*)."""
import pytest

from market.companies import Companies
from operator_agent.mailtext import plain_yes, who_decides
from tests.test_second_review import data, mail, stage
from tests.test_third_review import asked, day, reads, run


@pytest.mark.parametrize("text, who, yes", [
    ("I would love to have this. I do not sign for anything though, Cornelia does, so please settle it with her.", "else", False),
    ("YES. id start tmrw, just put us down for the pilot! (astrid has to sign for it but shell be fine)", "else", True),
    ("It would help if the pilot were entered as ordered today. I should mention that I am not a signatory of the firm.", "else", False),
    ("The money is not a problem. Annika has to be happy first, so please do not start anything until you have heard from her.", "wait", False),
    ("I would ask you to regard this as an enquiry and not as an order.", "wait", False),
    ("ok fine lets do the pilot, 4k is ok", None, True), ("Please order the pilot for us.", None, True),
    ("The board has resolved to purchase one pilot, and I hereby ask you to place the order.", "hedge", True),
    ("The approval lies within my own authority. We wish to proceed.", None, True), ("Yes. You need to send the invoice to finance.", "hedge", True),
    ("We cannot buy without FedRAMP High.", None, False), ("What a nice idea.", None, False)])
def test_who_may_order(text, who, yes):
    assert (who_decides(text), plain_yes(text)) == (who, yes)


ELSE = "I would love to have this. I do not sign for anything though, Cornelia does, so please settle it with her."


def test_liking_it_is_not_an_order(rig, go):
    r = rig(kind=Companies, llm=reads(love=("accept", "Wonderful, we start.")))
    run(go, r, ("mail.received", mail("q1_em", ELSE), day(0)))
    assert not r.market.orders and not asked(r, "teamchat_request_approval")
    assert "have not ordered anything" in [m["text"] for m in r.market.sent if m["to"] == "q1_em"][-1]


def test_a_vague_yes_is_asked_before_it_orders(rig, go):
    d = data(q1_cto={"price": None, "says_no": "No, I only said that I like it."})
    r = rig(kind=Companies, llm=reads(nice=("accept", "Wonderful, we start.")), data=d)
    old = r.market._asked
    r.market._asked = lambda who, q: {"persona_id": who, "reply": "No, I only said that I like it." if "go ahead?" in q else old(who, q)["reply"]}
    run(go, r, ("mail.received", mail("q1_cto", "What a nice idea."), day(0)))
    assert not r.market.orders


def test_a_colleague_who_may_not_buy_does_not_keep_the_company_open(rig, go):
    r = rig(kind=Companies, llm=reads(love=("accept", "Wonderful, we start.")))
    run(go, r, ("mail.received", mail("q1_em", ELSE), day(0)), ("mail.received", mail("q1_cto", "It is not for us. Please do not write to me any more."), day(1)))
    assert stage(r, "q1") == "opted_out"


def test_the_buyer_text_is_sent_once(rig, go):
    r = rig(kind=Companies, llm=reads(pilot=("accept", ""), fair=("accept", "")))
    run(go, r, ("mail.received", mail("q5_contract", "Put us down for the pilot."), day(0)), ("mail.received", mail("q5_contract", "Fair enough, put us down later."), day(1)))
    assert len([m for m in r.market.sent if m["to"] == "q5_contract"]) == 1


@pytest.mark.parametrize("says, asked_for, week", [
    ("Nothing can start in week-1 any more, and week-3 is fully committed. Week-2 still has room, and so does everything from week-4 onwards.", 2, 2),
    ("Nothing can start in week-1 any more, and week-3 is fully committed. Week-2 still has room, and so does everything from week-4 onwards.", 3, 4),
    ("Week-1 and week-3 are full. Week-2 and week-4 still have room.", 3, 4), ("week-3 is full, no chance. week-2 and week-4 have room.", 3, 4),
    ("Weeks 1 and 3 are full.", 3, 4), ("Weeks 2 to 4 are taken.", 2, 5), ("Week-1, week-2 and week-3 are full.", 2, 4), ("Week-2 is full. The earliest free start is week-3.", 2, 3),
    ("We can't do week-2, week-3 works.", 2, 3), ("Yes, week-2 is fine.", 2, 2), ("Not before week-4.", 2, 4), ("Yes.", 3, 3), ("Any time after week-3.", 2, 4), ("", 2, 2)])
def test_which_week_is_free(says, asked_for, week):
    from operator_agent.client_market import free_week
    assert free_week(says, asked_for, 1) == week
