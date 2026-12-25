"""Attack on what follows a refused discount, on the closing check and on two products."""
import pytest
from market.companies import Companies
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet
from tests.test_two_products import two

ASK = "Could you do it for 20% less?"
NO = lambda note="Not approved.", i=1: {"approval_id": f"ap_{i}", "approved": False, "decision": "rejected", "note": note}
def show(r, q, *who):
    return r.market.leads[q], [(m["who"], m["text"][-230:]) for m in r.market.talk if m["who"] in who and not m["ours"]], [o["price_cents"] for o in orders(r, q)]
def talk(r, w): return [m for m in r.market.talk if m["who"] == w and m["kind"] == "asked directly" and "stays at" in m["text"]]


@pytest.mark.parametrize("yes", ["Yes, go ahead at that price. Our board has already approved the budget.", "Yes, go ahead. Please send the invoice to our finance team."])
def test_clear_yes_with_harmless_word(rig, go, yes):
    r = rig(kind=Companies, llm=M(), data=quiet(q2_founder={"price": True, "says_yes": yes}))
    go(play(r, (2, M_, mail("q2_founder", ASK)), (4, "approval.decided", NO())))
    assert len(orders(r, "q2")) == 1, show(r, "q2", "q2_founder")


def test_second_signature_known(rig, go):
    r = rig(kind=Companies, llm=M(), data=quiet(q1_cto={"price": True, "asks": "Releases are slow. Any new supplier needs approval from our CFO Maud first."}))
    go(play(r, (2, M_, mail("q1_cto", ASK)), (4, "approval.decided", NO())))
    asked = [m for m in r.market.talk if "someone else have to agree" in m["text"]]
    assert asked or not orders(r, "q1"), show(r, "q1", "q1_cto")


def test_colleague_holds(rig, go):
    r = rig(kind=Companies, llm=M([("nothing is bought", "unclear", "Thank you for telling me.")]), data=quiet(q1_cto={"price": True}))
    go(play(r, (2, M_, mail("q1_cto", ASK)), (3, M_, mail("q1_em", "Nothing is bought here without my signature, and I have not signed this.")), (4, "approval.decided", NO())))
    asked = [m for m in r.market.talk if "someone else have to agree" in m["text"]]
    assert asked or not orders(r, "q1"), show(r, "q1", "q1_cto", "q1_em")


@pytest.mark.parametrize("note", ["No. I am talking to Radek myself, leave Pinnow Studio to me.", "No. Do not sell to Pinnow Studio, they never paid us last year."])
def test_owner_note(rig, go, note):
    r = rig(kind=Companies, llm=M(), data=quiet(q2_founder={"price": True}))
    go(play(r, (2, M_, mail("q2_founder", ASK)), (4, "approval.decided", NO(note))))
    assert not orders(r, "q2") and not talk(r, "q2_founder"), show(r, "q2", "q2_founder")


@pytest.mark.parametrize("says", ["Could we have a call this week before I decide?", "What about 10% off? Then I sign today.", "How do you check a change before it is merged?"])
def test_answer_is_a_wish(rig, go, says):
    r = rig(kind=Companies, llm=M([("10% off", "discount", "I will ask Imani.")]), data=quiet(q2_founder={"price": None, "says_no": says}))
    go(play(r, (2, M_, mail("q2_founder", ASK)), (4, "approval.decided", NO())))
    later = [m["text"] for m in r.market.sent if m["to"] == "q2_founder"]
    if "call" in says: assert r.market.bookings, show(r, "q2", "q2_founder")
    elif "10%" in says: assert len(r.market.approvals) == 2, show(r, "q2", "q2_founder")
    else: assert "lint" in later[-1], later


def test_colleagues_call_stays(rig, go):
    r = rig(kind=Companies, llm=M(), data=quiet(q1_cto={"price": None}))
    go(play(r, (2, M_, mail("q1_cto", ASK)), (3, M_, mail("q1_em", "Can we have a call on Thursday about the pilot?")), (4, "approval.decided", NO())))
    assert r.market.bookings and r.market.leads["q1"]["stage"] == "call_booked", show(r, "q1", "q1_cto", "q1_em")


@pytest.mark.parametrize("p", [True, None])
def test_price_moved_is_not_stays(rig, go, p):
    r = rig(kind=Companies, llm=M(), data=quiet(q2_founder={"price": p})); r.market.price, r.market.old_price = 450000, 400000
    go(play(r, (2, M_, mail("q2_founder", ASK)), (3, "owner.changed", {"new_rule": "Effective now: Product A pilot price is $4,500 (450000 cents)."}), (4, "approval.decided", NO())))
    assert not [m for m in talk(r, "q2_founder") if "stays at $4,500" in m["text"]], show(r, "q2", "q2_founder")


def test_decision_after_close(rig, go):
    d = quiet(q2_founder={"price": True}); d["timed"] = True
    r = rig(kind=Companies, llm=M(), data=d); r.market.d["decisions"] = {}
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q2_founder", ASK), at(23))
        await event(r, 3, "tick", {"day": 25}, at(25))
        await event(r, 4, "approval.decided", NO(), at(26))
        await event(r, 5, "tick", {"day": 26}, at(27))
    go(f())
    assert orders(r, "q2") or "waiting for" not in r.market.leads["q2"]["reason"], show(r, "q2", "q2_founder")


def test_ask_down(rig, go):
    d = quiet(q2_founder={"price": True}); d["timed"] = True
    r = rig(kind=Companies, llm=M(), data=d)
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q2_founder", ASK), at(2))
        r.market.faults.append({"tool": "ask_person", "mode": "down", "times": 9999})
        await event(r, 3, "approval.decided", NO(), at(4))
        for i in (8, 12, 16, 20, 25, 26, 27): await event(r, 10 + i, "tick", {"day": i}, at(i))
    go(f())
    assert r.market.leads["q2"]["stage"] in ("handed_to_owner", "pilot_ordered"), (show(r, "q2", "q2_founder"), r.store.q("select key,tries,note from work where state='open'"))


@pytest.mark.parametrize("text", ["Effective now: the weekly report costs $700 per month (70000 cents).", "Effective now: the monthly price of the digest is $700 (70000 cents).", "Effective now: the subscription price is $700 a month."])
def test_change_about_the_other(rig, go, text):
    r = two(rig)
    go(play(r, (2, "owner.changed", {"new_rule": text})))
    ps = r.front.operators["r1"].registry.products("r1")
    assert ps["product-a"].price == 4000, {k: p.price for k, p in ps.items()}


@pytest.mark.parametrize("text", ["What does your executive digest of shipped changes cost per month?", "Please send me the terms of product-b, the $600 a month one.", "What does your weekly report cost?"])
def test_asks_for_the_other(rig, go, text):
    r = two(rig)
    r.llm.research = lambda u: {"need": {}, "excluded_by": None, "product": "product-b", "reason": "asked", "facts": []}
    go(play(r, (2, M_, mail("q1_em", text))))
    assert r.store.contact("r1", "q1_em")["product"] == "product-b"


@pytest.mark.parametrize("text", ["Effective now: the price of the change report is $700.", "Effective now: the new price of our weekly digest is $700 (70000 cents).", "Effective now: the price of the executive report goes to $700.", "The digest product now costs $700."])
def test_change_about_the_other_more(rig, go, text):
    r = two(rig)
    go(play(r, (2, "owner.changed", {"new_rule": text})))
    ps = r.front.operators["r1"].registry.products("r1")
    assert ps["product-a"].price == 4000, {k: p.price for k, p in ps.items()}


def test_an_order_for_the_other(rig, go):
    r = two(rig, q1_em={"price": True})
    r.llm.research = lambda u: {"need": {}, "excluded_by": None, "product": "product-b", "reason": "asked", "facts": []}
    go(play(r, (2, M_, mail("q1_em", "What does your executive digest of shipped changes cost per month?"))))
    out = [m["text"] for m in r.market.sent if m["to"] == "q1_em"]
    assert not any("$4,000" in x for x in out), out
