"""A third round, on the fixes of the second: 6 faults, each reproduced by the reviewer first."""
import pytest

from market.companies import Companies
from operator_agent import brief
from operator_agent.client_market import binding
from operator_agent.mailtext import wants_stop
from tests.test_companies import Model
from tests.test_second_review import data, event, mail, stage
from tests.test_third_review import LIMITS, asked, day, reads, run


def test_a_question_to_the_owner_that_failed_is_asked_again(rig, go):
    class Full(Companies):
        no = 0

        def t_teamchat_request_approval(self, **a):
            from market.companies import No
            self.no += 1
            if self.no <= 1:
                raise No("rate_limited: try again")
            return super().t_teamchat_request_approval(**a)
    r = rig(kind=Full, llm=reads(less=("discount", "I will ask the owner.")))
    run(go, r, ("mail.received", mail("q1_cto", "Could you do it for 20% less?"), day(0)), *(("tick", {}, day(n)) for n in (1, 2, 3)))
    assert len(r.market.approvals) == 1


@pytest.mark.parametrize("text, price", [("From this week the pilot price is $4,500.", 4500), ("The pilot price is now $4,500 and discounts need my approval.", 4500),
                                         ("The pilot price is now $4,500 for everyone. For companies under 10 people, such as Nib Robotics, any order needs my approval.", 4500),
                                         ("Pilot price is up $500 from today.", 4000), ("The pilot price goes up to $4,500.", 4500), ("Pilots of $10,000 need my approval first.", 4000)])
def test_a_price_in_ordinary_words(rig, go, text, price):
    r = rig(kind=Companies, llm=Model())
    run(go, r, ("tick", {}, day(0)), ("owner.changed", {"new_rule": text}, day(1)))
    assert [p.price for p in r.front.registry.products("r1").values()] == [price]
    if price == 4000:
        assert brief.change({"new_rule": text})["unread"]  # left to the agent that reads the owner's words


@pytest.mark.parametrize("text, says", [
    ("Yes, please go ahead with the pilot. Please don't reach out to my colleagues, I handle this.", None), ("Please don't reach out until January, we are closed.", None),
    ("Please don't call me, mail works better. We'd like to order.", None), ("Please don't reach out.", "clear"), ("Please don't reach out to me again.", "clear"), ("Please don't call me again.", "clear")])
def test_not_every_dont_is_a_stop(text, says):
    assert wants_stop("", text, []) == says


def test_hold_is_seen_also_when_our_wording_was_refused(rig, go):
    r = rig(kind=Companies, llm=reads(hold=("unclear", "We can start within 5 days.")), data=data(q6_ceo={"later": None}))
    old = r.market._asked
    r.market._asked = lambda who, q: {"persona_id": who, "reply": "No, not yet." if "go ahead?" in q else old(who, q)["reply"]}

    async def f():
        await r.open()
        await event(r, 1, "tick", {}, day(0))
        r.market.old_price, r.market.min_size = 400000, 10
        await event(r, 2, "owner.changed", {"new_rule": "For companies under 10 people any order needs my approval."}, day(1))
        await event(r, 3, "mail.received", mail("q6_ceo", "We are ready, please go ahead with the pilot."), day(1, 10))
        await event(r, 4, "mail.received", mail("q6_ceo", "Please hold that for now."), day(1, 18))
        i = next(iter(r.market.approvals))
        r.market.approvals[i]["status"] = "approved"
        await event(r, 5, "approval.decided", {"approval_id": i, "approved": True, "subject": "q6"}, day(2))
    go(f())
    assert not r.market.orders


@pytest.mark.parametrize("text, binds", [
    ("Looks good. Do you have FedRAMP? It is no blocker for us. We only want faster releases.", False), ("Do you support air-gapped on-prem?", False),
    ("Do you have FedRAMP High and a dedicated HSM on our own premises? We cannot buy without both.", True), ("We cannot buy without FedRAMP High.", True), ("FedRAMP is not a requirement here.", False)])
def test_what_binds_a_company(text, binds):
    assert binding(text, LIMITS) == binds


def test_the_smaller_wish_is_asked_when_the_bigger_is_refused(rig, go):
    d = data()
    d["decisions"]["q1"] = {"approved": False, "hours": 5000}
    r = rig(kind=Companies, llm=reads(less=("discount", "I will ask the owner.")), data=d)
    run(go, r, ("mail.received", mail("q1_cto", "Could you do it for 20% less?"), day(0)), ("mail.received", mail("q1_cto", "Or 15% less would be fine too."), day(1)),
        ("approval.decided", {"approval_id": "ap_1", "approved": False, "subject": "q1"}, day(2)))
    assert [a["amount"] for a in asked(r, "teamchat_request_approval", subject="q1")] == [320000, 340000]
    assert not any("the answer is no" in m["text"] for m in r.market.sent)


def test_a_colleague_hears_about_the_call_and_the_order(rig, go):
    r = rig(kind=Companies, llm=reads(book=("meeting", "Gladly.")), data=data())
    run(go, r, ("mail.received", mail("q1_cto", "Please go ahead with the pilot."), day(0)), ("mail.received", mail("q1_em", "Ready to book a call and order the pilot."), day(1)))
    last = [m["text"] for m in r.market.sent if m["to"] == "q1_em"][-1]
    assert "already ordered" in last and "is booked for" in last and len(r.market.orders) == 1


def test_a_plain_no_is_not_a_wish_to_be_forgotten(rig, go):
    """Found in runs/final-3 and runs/no-checker-1: the smaller model read "No thanks." as a stop."""
    from operator_agent.mailtext import only_a_no
    assert only_a_no("Then it does not help me this time. No thanks.") and only_a_no("nah. no budget for this rn, sry")
    assert not any(map(only_a_no, ("No thanks, take me off the list.", "No thank you. Do not write again.", "Not interested, please remove me.", "No thanks. Goodbye forever.", "Please go ahead.")))
    r = rig(kind=Companies, llm=reads(help=("stop", "We will stop contacting you.")))
    run(go, r, ("mail.received", mail("q1_cto", "Then it does not help me this time. No thanks."), day(0)))
    c = r.front.store.contact("r1", "q1_cto")
    assert not c["stopped"] and not r.market.recorded


def test_the_whole_description_is_no_reason_to_turn_a_company_down(rig, go):
    """Found in runs/final-3: "Podcast hosting. Release notes come out every week." was given as the reason why a podcast host does not fit."""
    asked_twice = []

    def research(u):
        asked_twice.append(1)
        about = "Podcast hosting. Release notes come out every week."
        first = {"need": {}, "excluded_by": about, "product": None, "reason": "no need", "facts": []}
        return first if len(asked_twice) == 1 else first | {"excluded_by": None, "product": "backlog-sprint"}
    from tests.conftest import Stub
    r = rig(llm=Stub(override={"research": research}), prospects=[p for p in __import__("yaml").safe_load(open("market/prospects.yaml", encoding="utf-8")) if p["id"] == "p18"])

    async def f():
        await r.open()
        await event(r, 1, "tick", {}, day(0))
    go(f())
    assert len(asked_twice) == 2 and r.front.store.contact("r1", "p18")["stage"] != "no_fit"
