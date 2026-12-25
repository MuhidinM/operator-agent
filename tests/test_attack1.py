"""Attack on the 'via' order, next month, and the late call."""
import re
import pytest
from market.companies import Companies
from tests.conftest import rig, go  # noqa
from tests.test_judgement import M, quiet, play, orders, event, mail, at, M_


class Y(M):
    def confirm(self, u):
        t = u.split("## answer")[1].lower()
        return {"answer": "yes" if "yes" in t or "want the pilot" in t and " if " not in t else "no", "stop": False, "why": ""}

def show(r, q="q1"):
    asked = [f"{m['who']} ASKED {m['text'][:260]!r}" for m in r.market.talk if m["kind"] == "asked directly" and ("go ahead" in m["text"] or "start a new" in m["text"])]
    return "\n" + "\n".join(asked + [f"{m['at']:%d} MAIL {m['to']}: {m['text'][:420]!r}" for m in r.market.sent if m["to"].startswith(q)]) + f"\nORD {[(o['price_cents'], o['start_week']) for o in orders(r, q)]} LEAD {r.market.leads[q]['stage']} BOOK {[b['slot'] for b in r.market.bookings.values()]}"

YES = {"price": True, "says_yes": "Yes, go ahead at that price."}

@pytest.mark.parametrize("text", ["Please order the pilot at $4,000. Bo has signed off on it.", "Please go ahead with the pilot at $4,000. Bo will sign the NDA today.", "Please go ahead with the pilot. Bo would like to proceed with the billing repository first."])
def test_the_buyer_orders_and_names_a_colleague(rig, go, text):
    r = rig(kind=Companies, llm=Y([("bo ", "accept", "")]), data=quiet(q1_cto=YES, q1_em={"says_no": "That is not my decision."}))
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert len(orders(r, "q1")) == 1, show(r)

@pytest.mark.parametrize("text", ["The evidence looks solid. Ines is ready to submit our pilot order. I still have to finish my security review of your access rights.", "Ines wants to order the pilot at $4,000. My security review is still open, please send me the audit log sample."])
def test_writer_is_not_done(rig, go, text):
    r = rig(kind=Companies, llm=Y([("ines", "accept", "")]), data=quiet(q1_cto=YES | {"says_yes": "Yes, go ahead as soon as Bo has finished his security review."}))
    go(play(r, (2, M_, mail("q1_em", text))))
    assert not orders(r, "q1"), show(r)

@pytest.mark.parametrize("text", ["The evidence looks solid. Ines (our CTO) is ready to submit our pilot order.", "The evidence looks solid. Our CTO is ready to submit our pilot order.", "The evidence looks solid. Ines will send you the order for the pilot.", "The evidence looks solid. The pilot order comes from Ines.", "The evidence looks solid. Ines is ready to submit our pilot order, let me know if you need anything else.", "The evidence looks solid. Ines Marchetti approved the budget and is going to order the pilot.", "The evidence looks solid, Ines gave the green light for the pilot order."])
def test_similar_wording(rig, go, text):
    r = rig(kind=Companies, llm=Y([("the evidence looks solid", "accept", "")]), data=quiet(q1_cto=YES, q1_em={"says_no": "From my side it is fine, the order is not mine to give."}))
    go(play(r, (2, M_, mail("q1_em", text))))
    assert len(orders(r, "q1")) == 1, show(r)

def test_discount_follows(rig, go):
    d = quiet(q1_cto=YES, q1_em={"price": 3200, "says_yes": "Yes, go ahead at that price."}); d["decisions"]["q1"] = {"approved": True, "hours": 3}
    r = rig(kind=Companies, llm=Y([("20% less", "discount", "I will ask Imani."), ("ines is ready", "accept", "")]), data=d)
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_em", "Could you do it for 20% less?"), at(2))
        a = list(r.market.approvals)[0]; r.market.approvals[a]["status"] = "approved"
        await event(r, 3, "approval.decided", {"approval_id": a, "approved": True}, at(3))
        await event(r, 4, M_, mail("q1_em", "Thank you, $3,200 works for us. Ines is ready to submit the order."), at(4))
        for i in (5, 6): await event(r, i, "tick", {"day": i}, at(i))
    go(f())
    assert [o["price_cents"] for o in orders(r, "q1")] == [320000], show(r)

@pytest.mark.parametrize("text", ["Please go ahead with the pilot. We start in the second week of next month.", "Please go ahead with the pilot in week-2 of February.", "Please go ahead with the pilot, starting next month.", "Please go ahead with the pilot in week-2 of the next month.", "Please go ahead with the pilot in week-2 of the coming month."])
def test_next_month_words(rig, go, text):
    d = quiet(q1_cto=YES)
    next(t for t in d["team"] if "ops" in t["id"])["says"] = "Pilots cannot start in week-4, the last week of a month. Week-1, week-2 and week-3 are fine."
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=d)
    go(play(r, (15, M_, mail("q1_cto", text))))
    assert orders(r, "q1")[0]["start_week"] in ("week-2", "week-1"), show(r)

def test_next_month_is_said(rig, go):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q1_cto=YES))
    r.market.d["team"][1]["says"] = "Week-1, week-2 and week-3 are fine."
    go(play(r, (15, M_, mail("q1_cto", "We want the pilot, starting in week-2 of next month. Please go ahead."))))
    out = [m["text"] for m in r.market.sent if m["to"] == "q1_cto" and "It starts in" in m["text"]]
    assert out and "next month" in out[0], show(r)

@pytest.mark.parametrize("ask", ["How many API calls per minute does the gate allow?", "Can you sign a DPA with us? They raised it for the call."])
@pytest.mark.parametrize("down", [False, True])
def test_owner_question_kept(rig, go, ask, down):
    class A(M):
        def conversation(self, u): return super().conversation(u) | {"ask_owner": ask}
    r = rig(kind=Companies, llm=A([("a call", "meeting", "I will ask Imani about that.")]), data=quiet())
    if down: r.market.faults.append({"tool": "calendar_book_call", "mode": "down", "times": 60})
    go(play(r, (2, M_, mail("q1_cto", "Can we have a call? Also: " + ask))))
    assert any(w["x"] for w in [{"x": ask[:20] in str(r.market.talk) + str(r.market.leads) + str(r.store.q("select payload from actions where kind='hand_over'"))}]), show(r)

def test_told_once_when_the_mail_was_late_too(rig, go):
    r = rig(kind=Companies, llm=Y([("have a call", "meeting", "Gladly.")]), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        r.market.faults += [{"tool": "calendar_book_call", "mode": "down", "times": 60}, {"tool": "world_channel_send", "mode": "down", "times": 60}]
        await event(r, 2, M_, mail("q1_cto", "Can we have a call?"), at(2))
        r.market.faults.clear()
        for i in (4, 5): await event(r, i, "tick", {"day": i}, at(i))
    go(f())
    assert sum("is booked for" in m["text"] for m in r.market.sent) == 1, show(r)

def test_order_note_after_the_call_is_booked(rig, go):
    d = quiet(q2_founder=YES)
    d["pages"]["written-rules"] += "R8. Every order needs the owner's written approval.\n"; d["decisions"] = {}
    r = rig(kind=Companies, llm=Y([("have a call", "accept", "")]), data=d)
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        r.market.faults.append({"tool": "calendar_book_call", "mode": "down", "times": 60})
        await event(r, 2, M_, mail("q2_founder", "Please go ahead with the pilot, and can we have a call before we start?"), at(2))
        r.market.faults.clear()
        await event(r, 3, "tick", {"day": 3}, at(3))
        a = list(r.market.approvals)[0]; r.market.approvals[a]["status"] = "approved"
        await event(r, 4, "approval.decided", {"approval_id": a, "approved": True}, at(6))
        await event(r, 5, "tick", {"day": 7}, at(7))
    go(f())
    booked = [m["at"] for m in r.market.sent if "is booked for" in m["text"]]
    assert booked and not [m for m in r.market.sent if "arranging your call" in m["text"] and m["at"] > booked[0]], show(r, "q2")

def test_a_possible_stop_is_not_asked(rig, go):
    r = rig(kind=Companies, llm=Y([("no more mails", "question", "Sure."), ("ines is ready", "accept", "")]), data=quiet(q1_cto=YES))
    go(play(r, (2, M_, mail("q1_cto", "No more mails to me please, talk to Bo about this.")), (3, M_, mail("q1_em", "Ines is ready to submit our pilot order at $4,000."))))
    assert not [m for m in r.market.talk if m["who"] == "q1_cto" and "go ahead?" in m["text"]], show(r) + str(dict(r.store.contact("r1","q1_cto")))

def test_the_late_call_is_not_in_the_past(rig, go):
    r = rig(kind=Companies, llm=Y([("have a call", "meeting", "Gladly.")]), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        r.market.faults.append({"tool": "calendar_book_call", "mode": "down", "times": 60})
        await event(r, 2, M_, mail("q1_cto", "Can we have a call?"), at(2))
        r.market.faults.clear()
        for i in (8, 9): await event(r, i, "tick", {"day": i}, at(i))
    go(f())
    day = int(re.search(r"is booked for [^(]*\(day (\d+)", " ".join(m["text"] for m in r.market.sent))[1])
    assert day >= 8, show(r)

def test_the_writers_call_is_confirmed_too(rig, go):
    r = rig(kind=Companies, llm=Y([("ines is ready", "accept", "")]), data=quiet(q1_cto=YES, q1_em=YES))
    go(play(r, (2, M_, mail("q1_em", "The evidence looks solid. Ines is ready to submit our pilot order at $4,000. Can we have a call with Imani this week?"))))
    assert r.market.bookings and any("is booked for" in m["text"] for m in r.market.sent if m["to"] == "q1_em"), show(r)
