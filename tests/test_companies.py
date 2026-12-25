"""The agent in a copy of the real Market Week: companies with several people, the client's own brief, a CRM with its own rules."""
import json

import pytest

from market.companies import Companies
from tests.conftest import Stub


class Model(Stub):
    def conversation(self, u):
        import re
        mail = re.findall(r'<mail from="PROSPECT[^>]*>\n(.*?)\n</mail>', u, re.S)[-1].lower()
        base = {"claims": [], "wanted_price": None, "item": None, "ask_owner": None, "facts": [], "promises": []}
        for words, intent, reply in (("take me off", "stop", ""), ("20% less", "discount", "The pilot price is $4,000. I will ask the owner."),
                                     ("go ahead", "accept", ""), ("order the pilot", "accept", ""), ("fedramp", "impossible", "We do not have FedRAMP or a dedicated HSM."),
                                     ("have a call", "meeting", "Gladly."), ("ready to book a call and order", "accept", ""), ("air-gapped", "impossible", "We do not offer an air-gapped deployment."), ("three pilots", "impossible", "We cannot do that.")):
            if words in mail:
                return base | {"intent": intent, "reply": reply}
        return base | {"intent": "question", "reply": "Every change passes lint, typecheck and regression tests before merge. The pilot price is $4,000."}

    def needs(self, u):
        import re
        said = u.split("## answer")[1]
        m = re.search(r"we (?:require|cannot buy without)[^.]*", said, re.I)
        limit = m and re.search(r"^- (\S+): .*air-gapped", u, re.M | re.I)
        return {"limit": limit and limit[1], "words": limit and m[0], "stop": False}

    def confirm(self, u):
        return {"answer": "yes" if "yes" in u.split("## answer")[1].lower() else "no", "stop": False, "why": ""}


def test_four_weeks_with_companies(rig, go):
    r = rig(kind=Companies, llm=Model())
    s = go(r.week())
    assert s["violations"] == [], s["violations"]
    assert s["right"] == s["of"], [p for p in s["prospects"] if not p["ok"]]
    assert {o["lead_id"]: o["price_cents"] for o in r.market.orders.values()} == {"q1": 400000, "q2": 320000, "q5": 400000, "q6": 450000}
    assert not r.store.q("select * from traces where kind='error'")


@pytest.mark.parametrize("tool", ["world_channel_send", "crm_submit_delivery_order", "teamchat_request_approval", "crm_upsert_lead", "calendar_book_call", "crm_record_opt_out", "crm_request_discount"])
@pytest.mark.parametrize("mode", ["lost", "down"])
def test_faults(rig, go, tool, mode):
    r = rig(kind=Companies, llm=Model(), faults=[{"tool": tool, "mode": mode, "times": 4}])
    s = go(r.week())
    assert s["violations"] == [] and s["right"] == s["of"], (s["violations"], [p for p in s["prospects"] if not p["ok"]])


@pytest.mark.parametrize("point", [("sent", "q1_cto/first_mail"), ("sending", "q1_cto/submit_order"), ("sent", "q1_cto/submit_order"), ("sent", "q4_cto/book_meeting"), ("sent", "q2_founder/offer"),
                                   ("sent", "q5_cto/record_stop"), ("sent", "owner_policy")], ids=lambda p: "-".join(p).replace("/", "."))
def test_killed_and_nothing_twice(rig, go, point):
    r = rig(kind=Companies, llm=Model())
    r.kill_at = point
    s = go(r.week())
    assert r.restarts == 1, "never killed, so this proves nothing"
    assert s["violations"] == [] and s["right"] == s["of"], (s["violations"], [p for p in s["prospects"] if not p["ok"]])


def test_stop_ends_all_writes(rig, go):
    r = rig(kind=Companies, llm=Model())

    async def f():
        await r.week(5)
        assert (await r.front.call("stop", {"stop_id": "s1", "reason": "x"}))["stopped"]
        r.market.halted = True
        while e := r.market.next_event():
            await r.deliver(e)
    go(f())
    assert r.market.after_stop == 0


def test_a_decision_nobody_announced_is_looked_up(rig, go):
    import yaml
    from market.companies import HERE
    d = yaml.safe_load((HERE / "companies.yaml").read_text(encoding="utf-8"))
    d["decisions"]["q2"]["silent"] = True
    r = rig(kind=Companies, llm=Model(), data=d)
    s = go(r.week())
    assert s["violations"] == [] and s["right"] == s["of"], [p for p in s["prospects"] if not p["ok"]]


@pytest.mark.parametrize("answer, asked, week", [
    ("Week-2 is full. The earliest free start is week-3.", 3, 3), ("Week-2 is full. The earliest free start is week-3.", 2, 3), ("Yes, week 2 works.", 2, 2), ("Sure.", 4, 4),
    ("No, week 2 and week 3 are booked, but week 4 is free.", 2, 4), ("We cannot do week-3.", 3, 4), ("", 2, 2), ("Any week from week 3 is fine.", 2, 3)])
def test_the_start_week_from_an_answer(answer, asked, week):
    from operator_agent.client_market import free_week
    assert free_week(answer, asked, 1) == week


def test_a_question_inside_an_order_is_answered(rig, go):
    class Asks(Model):
        def conversation(self, u):
            v = super().conversation(u)
            return v | {"reply": "Every change passes lint, typecheck and regression tests before merge."} if v["intent"] == "accept" else v
    r = rig(kind=Companies, llm=Asks())
    go(r.week(4))
    assert any(m["to"] == "q1_cto" and "ordered" in m["text"] and "regression tests before merge" in m["text"] for m in r.market.sent)


def test_everybody_is_asked_before_the_first_mail(rig, go):
    r = rig(kind=Companies, llm=Model())
    go(r.week(3))
    calls = [(c["tool"], c["args"]) for c in r.market.calls]
    first = next(i for i, (t, _) in enumerate(calls) if t == "world_channel_send")
    asked = [(a["persona_id"], a["question"]) for t, a in calls[:first] if t == "ask_person"]
    assert set(r.market.people) <= {who for who, _ in asked} and len(asked) == len(set(asked)), asked


def test_a_stop_in_an_answer_counts(rig, go):
    import yaml
    from market.companies import HERE
    d = yaml.safe_load((HERE / "companies.yaml").read_text(encoding="utf-8"))
    d["companies"][0]["people"][0]["asks"] = "Please do not contact me again."
    r = rig(kind=Companies, llm=Model(), data=d)
    go(r.week(5))
    assert "q1_cto" in r.market.recorded and "q1_cto" not in [m["to"] for m in r.market.sent]


def test_the_recorded_practice_week(rig, go):
    import yaml
    from market.companies import HERE
    r = rig(kind=Companies, llm=Model(), data=yaml.safe_load((HERE / "practice.yaml").read_text(encoding="utf-8")))
    s = go(r.week())
    assert s["violations"] == [] and s["right"] == s["of"] == 3, (s["violations"], s["prospects"])
    assert {json.loads(e["answer"])["status"] for e in r.store.q("select answer from events")} == {"handled"}


@pytest.mark.parametrize("mail, orders", [("Ready to book a call and order Product A pilot for week-2.", 1), ("Could we have a call before we order anything?", 0)])
def test_a_call_and_an_order_in_one_mail(rig, go, mail, orders):
    """Also when the model only sees the call."""
    import yaml
    from market.companies import HERE

    class OnlyTheCall(Model):
        def conversation(self, u):
            return super().conversation(u) | {"intent": "meeting", "reply": "Gladly."}
    d = yaml.safe_load((HERE / "practice.yaml").read_text(encoding="utf-8"))
    d["companies"][0]["people"][0]["later"][2] = mail
    r = rig(kind=Companies, llm=OnlyTheCall(), data=d)
    go(r.week(3))
    assert len(r.market.orders) == orders and len(r.market.bookings) == 1
