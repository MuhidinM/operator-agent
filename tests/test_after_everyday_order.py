"""An order given in advance ("if that is all right with you, take this as our order"): what else in the case still has to be settled first. From the review of 26 December."""
import pytest

from market.companies import Companies
from operator_agent.mailtext import orders_if_granted
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, quiet

P, T = "Could you give us 10% off, so $3,600? ", "If that is all right with you, please take this as our order."
WORDS = [("10% off", "discount", "I will ask the owner."), ("20% off", "discount", "I will ask the owner."), ("anything is ordered", "meeting", "Gladly.")]


async def story(r, *mails, notes=("", "", ""), rule=None, yes=lambda a: True):
    """The mails in turn, a change by the owner, then the owner's answer to every question there is."""
    await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
    n = 1
    for who, text in mails:
        n += 1; await event(r, n, M_, mail(who, text), at(2, 8 + n))
    if rule:
        r.market.old_price, r.market.price = r.market.price, rule
        n += 1; await event(r, n, "owner.changed", {"new_rule": f"Effective now: Product A pilot price is ${rule // 100:,} ({rule} cents)."}, at(3))
    done = set()
    for i, note in enumerate(notes):
        for k, a in list(r.market.approvals.items()):
            if k not in done:
                done.add(k); ok = yes(a); a["status"] = "approved" if ok else "rejected"
                n += 1; await event(r, n, "approval.decided", {"approval_id": k, "approved": ok, "note": note}, at(4 + i, n % 24))
    for d in (8, 9, 10):
        n += 1; await event(r, n, "tick", {"day": d}, at(d))


def run(rig, go, *mails, price=None, **k):
    r = rig(kind=Companies, llm=M(WORDS), data=quiet(q1_cto={"price": price, "says_no": "Not yet."}))
    r.market.d["decisions"] = {}
    go(story(r, *mails, **k))
    assert not r.store.q("select data from traces where kind='error'")
    asked = [m["text"] for m in r.market.talk if m["kind"] == "asked directly" and "Shall I go ahead" in m["text"]]
    return r, [o["price_cents"] // 100 for o in orders(r, "q1")], asked, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]


@pytest.mark.parametrize("price", [None, 3600])
@pytest.mark.parametrize("mails", [
    [("q1_cto", "How do you check a change? By the way, Bo Lindgren has to approve any purchase here."), ("q1_cto", P + T)],
    [("q1_em", "How do you check a change? Nothing is bought here without my signature."), ("q1_cto", P + T)],
    [("q1_cto", P + T), ("q1_em", "Please do not order anything yet, I have not signed.")],
    [("q1_cto", P + T), ("q1_em", "Every purchase needs to be approved by me first.")],
    [("q1_cto", P + T), ("q1_cto", "Could we have a call before anything is ordered? I still have some open questions.")],
    [("q1_cto", P + "We also need 90 days to pay."), ("q1_cto", P + T)]])
def test_what_is_open_is_asked_first(rig, go, mails, price):
    _, got, asked, texts = run(rig, go, *mails, price=price)
    assert asked and got == ([price] if price else []), texts


def test_a_colleague_with_a_plain_question_holds_nothing_back(rig, go):
    _, got, asked, _ = run(rig, go, ("q1_em", "How do you check a change?"), ("q1_cto", P + T))
    assert got == [3600] and not asked


NO = ["If that works, you do not need to come back to me, I will compare it with the other two quotes and write to you.", "If that is not possible, you do not need to come back to me. If it is possible, I will think about it.",
      "If that works, please go ahead and send me the written offer, I would like to read it with my team.", "If so, please go ahead and draw up the contract so that we can look at it.", "If so, please go ahead and set up a call with Imani.",
      "If you agree, I would still not want you to take this as our order, I only need the figure for my budget plan.", "I cannot yet take it as our order, I only collect prices.",
      "We also need 90 days to pay. " + T, "If so, please go ahead. Bo wants to see the contract before we start."]


@pytest.mark.parametrize("text", [P + NO[0], P + NO[4], P + NO[6], P + NO[7]])
def test_no_order_and_the_usual_question(rig, go, text):
    _, got, _, texts = run(rig, go, ("q1_cto", text))
    assert not got and any("Shall we go ahead?" in t for t in texts), texts


@pytest.mark.parametrize("text", [*(P + x for x in NO), "Could you do it for $3,600 including two days of training for my team? If so, please go ahead.", "Could you do the pilot for $3,600 with the weekly report included? " + T, "Could you do $3,600 a month? " + T,
    *(P + x for x in ("If that is ok and Bo agrees, please go ahead.", "If that is ok for us, go ahead.", "If so, please go ahead with the offer.", "If so, please place the order after the 18th.", "If that works, we would go ahead.", "If so, please go ahead. We pay in week 9.",
                      "If that works, consider it.", "If that is ok, then I will order.", "Please take this as our order unless we write by Friday.", "If so, put us down as interested.", T + "\nNot Before Bo Signs", "If so, please go ahead\nbut only after legal signed", "If so, please go ahead. What about support?"))])
def test_not_an_order_in_advance(text):
    assert not orders_if_granted(text)


YES = ["If that is ok, go ahead.", "If you can do that, go ahead and order it.", "If so, consider it ordered.", "If yes, we have a deal, no need to ask me again.", "If you can do that, we are in. No need to write back first.",
       "If that works for you, please start with the pilot right away.", "If your owner says yes, you can book the pilot straight away.", "In that case please go ahead with the pilot.", T + "\n\nInes Marchetti\nCTO, Tidewater Apps, Finance and Tools",
       T + " If anything is unclear, call me.", T + " Any week after the 18th is fine."]


@pytest.mark.parametrize("text", [*(P + x for x in YES), "Hello Imani,\n\nWe want to order the pilot, but $4,000 is a bit over our budget. " + P + T + "\n\nBest regards,\nInes", "Our limit is $3,600 for this pilot. If that is possible, please book it. We could start in week-4.",
                                  "Our budget is $3,600. Could you do it for that? If you can, please go ahead.", P + "If that is not a problem, please take this as our order."])
def test_an_order_in_advance(text):
    assert orders_if_granted(text)


@pytest.mark.parametrize("mails, yes", [
    ([P + YES[0]], lambda a: True), ([P + YES[8]], lambda a: True), ([P + YES[10]], lambda a: True),
    ([P, "One more thing: if the 10% off is all right with you, please take this as our order. You do not need to check with me again."], lambda a: True),
    (["Could you give us 20% off?", "10% off would do as well. " + T], lambda a: a["amount"] != 320000)])
def test_ordered_once_the_owner_agrees(rig, go, mails, yes):
    _, got, asked, texts = run(rig, go, *(("q1_cto", x) for x in mails), yes=yes)
    assert got == [3600] and not asked, texts


@pytest.mark.parametrize("note, held", [("Approved. But do not place the order yet, I want to talk to Ines first.", True), ("Approved, if they also sign for the quarterly plan.", True), ("Approved. Please hold the order.", True),
                                        ("Approved.", False), ("Approved, 10% for this pilot at $3,600 instead of $4,000.", False), ("Yes, if they order now.", False), ("Approved, my final word. Valid until Friday, no need to wait.", False), ("Fine, but never sell below $3,600.", False)])
def test_the_owners_note(rig, go, note, held):
    r, got, _, texts = run(rig, go, ("q1_cto", P + T), notes=[note])
    assert got == ([] if held else [3600]), texts
    assert any(note in str(a.get("reason")) for a in r.market.approvals.values()) == held  # the owner is asked about the order itself, with their own words


def test_the_owner_lets_a_held_order_go(rig, go):
    _, got, _, texts = run(rig, go, ("q1_cto", P + T), notes=["Approved. But do not place the order yet.", "Now it is fine."])
    assert got == [3600], texts


def test_the_price_went_up_meanwhile(rig, go):
    _, got, asked, texts = run(rig, go, ("q1_cto", P + T), rule=450000)
    assert got == [3600] and not asked, texts


@pytest.mark.parametrize("text, price, n", [(P + T, 3500, 1), (P + T, None, 0), (P, None, 0)])
def test_the_price_fell_meanwhile(rig, go, text, price, n):
    _, got, asked, texts = run(rig, go, ("q1_cto", text), rule=350000, price=price)
    assert got == [3500] * n and not any("agreed in writing" in t for t in texts), texts
    assert "costs $3,500" in asked[0] if T in text else "$3,500" in texts[-1]
