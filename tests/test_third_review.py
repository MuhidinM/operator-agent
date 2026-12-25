"""The same kind of review once more, on the version that fixed the first 12 faults: 18 further cases, each reproduced by the reviewer first."""
import pytest

from market.companies import Companies
from operator_agent import brief
from operator_agent.client_market import hard_condition
from operator_agent.executor import lower_price
from operator_agent.mailtext import wants_stop
from tests.test_companies import Model
from tests.test_second_review import data, event, mail, stage

LIMITS = "We do not offer or claim FedRAMP, HIPAA BAA, on-prem air-gapped deployment, dedicated HSM, or 99.99% SLA."


def reads(**intents):
    """A stand-in model that reads each mail as the test says: reads(hold=("unclear", "Of course."))."""
    class M(Model):
        def conversation(self, u):
            import re
            text = re.findall(r'<mail from="PROSPECT[^>]*>\n(.*?)\n</mail>', u, re.S)[-1].lower()
            for word, (intent, reply, *price) in intents.items():
                if word.replace("_", " ") in text:
                    return {"claims": [], "item": None, "ask_owner": None, "facts": [], "promises": [], "intent": intent, "reply": reply, "wanted_price": price[0] if price else None}
            return super().conversation(u)
    return M()


def asked(r, tool, **match):
    return [c["args"] for c in r.market.calls if c["tool"] == tool and all(c["args"].get(k) == v for k, v in match.items())]


def run(go, r, *events):
    async def f():
        await r.open()
        for i, (kind, payload, at) in enumerate(events):
            await event(r, i, kind, payload, at)
    go(f())


day = lambda n, h=9: f"2027-01-{4 + n:02}T{h:02}:00:00+00:00"


@pytest.mark.parametrize("text, reading, price", [
    ("We pay $1,500 a month for our test servers. Could you do the pilot for 20% less?", 3200, 3200),
    ("About 40% of our releases break. Could you do the pilot for 10% less?", 3600, 3600),
    ("About 40% of our releases break. Could you do the pilot for 10% less?", None, 3600),
    ("Could you do it for 20% less?", 20, 3200),
    ("Is there any flexibility on the price? We pay $1,500 for servers.", None, None),
    ("Could you do it for $3,200?", None, 3200),
    ("Would you do it for half the price?", 2000, 2000),
])
def test_the_price_they_ask_for(text, reading, price):
    assert lower_price(text, 4000, reading) == price


def test_a_wish_for_less_without_a_number_reaches_the_owner(rig, go):
    r = rig(kind=Companies, llm=reads(flexibility=("discount", "The pilot price is $4,000. I will ask the owner about a lower price.")))
    run(go, r, ("mail.received", mail("q1_cto", "We like it. Is there any flexibility on the price?"), day(0)))
    assert any("lower price" in a["text"] for a in asked(r, "teamchat_post")) and stage(r, "q1") == "handed_to_owner"


def test_a_condition_in_a_mail_binds_the_company(rig, go):
    r = rig(kind=Companies, llm=Model())
    run(go, r, ("mail.received", mail("q3_sec", "We cannot buy without FedRAMP High."), day(0)), ("mail.received", mail("q3_cto", "Please go ahead with the pilot."), day(2)))
    assert not r.market.orders and stage(r, "q3") == "handed_to_owner"


@pytest.mark.parametrize("answer, orders", [("Yes, that is settled, go ahead.", 1), ("No, not yet.", 0)])
def test_hold_the_order_while_the_owner_decides(rig, go, answer, orders):
    r = rig(kind=Companies, llm=reads(hold=("unclear", "Of course, take the time you need.")), data=data(q6_ceo={"later": None}))
    old = r.market._asked
    r.market._asked = lambda who, q: {"persona_id": who, "reply": answer if "go ahead?" in q else old(who, q)["reply"]}

    async def f():
        await r.open()
        await event(r, 1, "tick", {}, day(0))
        r.market.old_price, r.market.min_size = 400000, 10
        await event(r, 2, "owner.changed", {"new_rule": "For companies under 10 people any order needs my approval."}, day(1))
        await event(r, 3, "mail.received", mail("q6_ceo", "We are ready, please go ahead with the pilot."), day(1, 10))
        await event(r, 4, "mail.received", mail("q6_ceo", "Please hold that for now, I need to check our budget first."), day(1, 18))
        i = next(iter(r.market.approvals))
        r.market.approvals[i]["status"] = "approved"
        await event(r, 5, "approval.decided", {"approval_id": i, "approved": True, "subject": "q6"}, day(2))
    go(f())
    assert len(r.market.orders) == orders and (orders or stage(r, "q6") == "handed_to_owner")


def test_one_open_question_about_a_price(rig, go):
    r = rig(kind=Companies, llm=reads(less=("discount", "I will ask the owner.")))
    run(go, r, ("mail.received", mail("q1_cto", "Could you do it for 20% less?"), day(0)), ("mail.received", mail("q1_cto", "Any news on the 20% less?"), day(1)),
        ("mail.received", mail("q1_cto", "Or 15% less would be fine too."), day(2)))
    assert len(asked(r, "teamchat_request_approval", subject="q1")) == 1


def test_who_has_ordered_is_not_asked_to_buy_again(rig, go):
    r = rig(kind=Companies, llm=Model())
    run(go, r, ("mail.received", mail("q1_cto", "Please go ahead with the pilot."), day(0)), ("owner.changed", {"new_rule": "The pilot price is now $4,500."}, day(1)),
        ("mail.received", mail("q1_cto", "Great, please go ahead, we look forward to it."), day(2)), ("mail.received", mail("q1_em", "We would like it too, please go ahead with the pilot."), day(3)))
    assert len(r.market.orders) == 1 and len(asked(r, "crm_submit_delivery_order")) == 1
    assert not any("4,500" in a["question"] for a in asked(r, "ask_person"))
    assert any(m["to"] == "q1_em" and "already ordered" in m["text"] for m in r.market.sent)


@pytest.mark.parametrize("change", [{"asks": "We require fully air-gapped on-prem deployment.", "later": None}, {"later": [0, 9, "No thanks, not for us."]}])
def test_a_contractor_does_not_end_a_company(rig, go, change):
    r = rig(kind=Companies, llm=reads(no_thanks=("not_interested", "")), data=data(q5_cto={"first": None, "stop": None}, q5_em={"later": None}, q5_contract=change))
    go(r.week(8))
    assert any(m["to"] == "q5_cto" for m in r.market.sent)


class Timed(Companies):
    """A market that says how much time is left."""
    def t_view(self):
        from market.market import DAY0
        return super().t_view() | {"run": {"ended": False, "duration_ms": 28 * 86400000, "now_ms": (self.now - DAY0).total_seconds() * 1000}}


def test_the_end_of_the_weeks(rig, go):
    d = data(q1_cto={"first": "Could you do it for 20% less?"}, q3_cto={"later": [1, 9, "No thanks, not for us."]}, q3_sec={"later": None}, q4_cto={"later": None})
    d["decisions"]["q1"] = {"approved": True, "hours": 5000}
    r = rig(kind=Timed, llm=reads(no_thanks=("not_interested", ""), less=("discount", "I will ask the owner.")), data=d)
    go(r.week())
    assert stage(r, "q1") == "handed_to_owner" and "waiting for the owner" in r.market.leads["q1"]["reason"]  # the decision never came
    assert stage(r, "q3") == "declined"      # their no is not overwritten
    assert stage(r, "q4") == "handed_to_owner"  # never answered


def test_a_call_after_a_hand_over_counts(rig, go):
    r = rig(kind=Companies, llm=reads(flexibility=("discount", "I will ask the owner.")))
    run(go, r, ("mail.received", mail("q1_cto", "Any flexibility on the price?"), day(0)), ("mail.received", mail("q1_cto", "Could we have a call this week?"), day(1)))
    assert stage(r, "q1") == "call_booked"


def test_a_late_order_is_still_an_order(rig, go):
    r = rig(kind=Companies, llm=Model())
    run(go, r, ("mail.received", mail("q1_cto", "How do you check a change?"), day(0, 10)), ("mail.received", mail("q1_cto", "Please go ahead with the pilot."), day(0, 9)))
    assert len(r.market.orders) == 1


@pytest.mark.parametrize("text, says", [
    ("Please do not send any more emails.", "clear"), ("I don't want any more messages.", "clear"), ("Please don't reach out again.", "clear"), ("Don't send me anything further.", "clear"),
    ("Not interested, please stop emailing us.", "clear"), ("I asked you to stop contacting me.", "clear"), ("Hi. Stop writing to me", "clear"),
    ("Our developers never call us before a release, so we find out from customers.", "maybe"), ("Our users keep telling us: stop sending us broken builds.", "maybe"),
    ("We want to stop calling our on-call engineers at night.", "maybe"), ("Releases break every Friday.", None)])
def test_who_should_stop(text, says):
    got = wants_stop("", text, ["unsubscribe"])
    assert got == says or says == "maybe" and got is None, got


def test_a_stop_only_the_model_sees_counts(rig, go):
    class M(Model):
        def needs(self, u):
            return {"limit": None, "words": None, "stop": "peace" in u.split("## answer")[1]}
    r = rig(kind=Companies, llm=M(), data=data(q1_cto={"asks": "I would rather be left in peace from now on."}))
    go(r.week(5))
    assert "q1_cto" in r.market.recorded and not any(m["to"] == "q1_cto" for m in r.market.sent)


@pytest.mark.parametrize("said, hard", [
    ("We need a 99.99% SLA before we can sign anything.", True), ("We cannot sign without a BAA.", True), ("A dedicated HSM is a deal-breaker for us.", True), ("No 99.99% SLA, no deal.", True),
    ("We need two weeks to review anything.", False), ("Our type of work needs many releases.", False)])
def test_conditions(said, hard):
    assert hard_condition(said, said, LIMITS) == hard


@pytest.mark.parametrize("text, cents, unread", [
    ("Quarterly plan price is now $20,000 (2000000 cents).", None, True), ("The Weekly Change Intelligence Report price is now $700/month (70000 cents).", None, True),
    ("Pilot price goes up by $500 from today.", None, True), ("Product A pilot price moves from $4,000 (400000 cents) to $4,500 (450000 cents).", 450000, False),
    ("The old price of $4,000 (400000 cents) no longer applies; the pilot price is $4,500 (450000 cents).", 450000, False),
    ("Effective now the pilot price is 4,500 dollars. For companies under 10 people any order needs my approval.", 450000, False), ("The pilot price is 4500 USD.", 450000, False),
    ("Effective now: Product A pilot price is $4,500 (450000 cents).", 450000, False), ("Pilots now cost four and a half thousand; the price list follows.", None, True)])
def test_what_a_price_message_says(text, cents, unread):
    c = brief.change({"new_rule": text})
    assert (c.get("price_cents"), c["unread"]) == (cents, unread)


def test_named_new_price_wins_over_the_old():
    assert brief.change({"old_price_cents": 400000, "new_price_cents": 450000})["price_cents"] == 450000


def test_a_monthly_product_keeps_its_month():
    p = brief.products("- product-b: Weekly Report (digest). Price: $600/month (60000 cents).", [], [], {}, {})["product-b"]
    assert p["price"] == 600 and "per month" in p["terms"]


def test_a_price_for_one_company_is_not_everybodys(rig, go):
    r = rig(kind=Companies, llm=Model())
    run(go, r, ("tick", {}, day(0)), ("chat.message", {"from_person": "owner_ceo", "text": "From today Pinnow Studio can have the pilot for $3,200."}, day(1)))
    assert [p.price for p in r.front.registry.products("r1").values()] == [4000]


@pytest.mark.parametrize("change, price", [({"value": 20000, "quote": "Quarterly plan price is now $20,000."}, 4000), ({"value": 4500, "quote": "Pilot price goes up by $500 from today."}, 4500),
                                           ({"value": 500, "quote": "Pilot price goes up by $500 from today."}, 4500)])
def test_code_checks_what_the_reader_of_changes_says(rig, go, change, price):
    class M(Model):
        tries = 0

        def intake(self, u):
            self.tries += 1
            if self.tries > 1 and change["value"] != 4500:
                return {"changes": [] if price == 4000 else [{"field": "product.product-a.price", "value": 4500, "quote": change["quote"]}], "other": [change["quote"]]}
            return {"changes": [{"field": "product.product-a.price"} | change], "other": []}
    r = rig(kind=Companies, llm=M())
    run(go, r, ("tick", {}, day(0)), ("owner.changed", {"new_rule": change["quote"]}, day(1)))
    assert [p.price for p in r.front.registry.products("r1").values()] == [price]


def test_rewording_does_not_change_what_they_asked(rig, go):
    """Found in runs/final-2: told to leave a number out, the model wrote a better reply and called the request for a lower price a question."""
    class M(Model):
        def conversation(self, u):
            again = "## correction" in u
            return {"claims": [], "item": None, "ask_owner": None, "facts": [], "promises": [], "intent": "question" if again else "discount", "wanted_price": None if again else 3200,
                    "reply": "The pilot price is $4,000. I will ask the owner." if again else "I will ask the owner about 3200."}
    r = rig(kind=Companies, llm=M())
    run(go, r, ("mail.received", mail("q1_cto", "We want this, could it be 3200?"), day(0)))
    assert [a["amount"] for a in asked(r, "teamchat_request_approval")] == [320000]
    assert not any("3200" in m["text"] for m in r.market.sent)
