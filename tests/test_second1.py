"""Second review, area 1: who orders. Each test is one realistic exchange."""
import pytest
from market.companies import Companies
from tests.conftest import go, rig  # noqa
from tests.test_attack1 import YES, Y, show
from tests.test_judgement import M_, mail, orders, play, quiet

NOBO = {"says_no": "That is not my decision."}


def run(rig, go, table, data, *evs):
    r = rig(kind=Companies, llm=Y(table), data=quiet(**data))
    last = evs[-1][0]
    go(play(r, *evs, *((d, "tick", {"day": d}) for d in range(last + 1, 24))))  # three more weeks: nothing later repairs it
    return r


@pytest.mark.parametrize("text", ["Bo and I went through the evidence and would like to order the pilot at $4,000.",
                                  "Bo and I have talked it over and want to go ahead with the pilot at $4,000.",
                                  "Bo Lindgren and I have discussed your offer and will order the pilot at $4,000."])
def test_bo_and_i_order(rig, go, text):
    r = run(rig, go, [("bo ", "accept", "")], dict(q1_cto=YES, q1_em=NOBO), (2, M_, mail("q1_cto", text)))
    assert len(orders(r, "q1")) == 1, show(r)


@pytest.mark.parametrize("text", ["No objections from my side, so we can go ahead. Ines is ready to submit the pilot order.",
                                  "I am happy with the evidence and we can go ahead. Ines wants to order the pilot for week-3."])
def test_writer_recommends_and_ines_orders(rig, go, text):
    """Bo knows the price. He is not the one who orders."""
    r = run(rig, go, [("how much", "question", "The pilot costs $4,000."), ("ines", "accept", "")],
            dict(q1_cto={"price": None, "says_no": "Not yet, I am still comparing two offers."}, q1_em=NOBO),
            (2, M_, mail("q1_em", "How much is the pilot?")), (4, M_, mail("q1_em", text)))
    assert not orders(r, "q1"), show(r)


@pytest.mark.parametrize("no", ["Someone else has to agree: Bo Lindgren. He is reading it now.", "My colleague Bo has to agree as well.", "Bo must sign too, that part is not my decision."])
def test_someone_else_has_to_agree_and_then_does(rig, go, no):
    d = quiet(q1_cto={"price": None, "says_no": no}, q1_em=NOBO)
    r = rig(kind=Companies, llm=Y([("bo lindgren", "accept", ""), ("satisfied", "question", "Thank you.")]), data=d)
    d2 = r.market.people["q1_cto"]
    orig = r.market._asked
    def asked(i, q):
        if i == "q1_cto" and any(m["who"] == "q1_em" for m in r.market.heard):
            d2.update(YES)
        return orig(i, q)
    r.market._asked, r.market.heard = asked, []
    from tests.test_judgement import at, event
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_cto", "We would like to go ahead with the pilot. Bo Lindgren is still looking at the security side."), at(2))
        r.market.heard.append({"who": "q1_em"})
        await event(r, 3, M_, mail("q1_em", "I have checked everything and I am satisfied."), at(4))
        for i in range(5, 20): await event(r, i, "tick", {"day": i}, at(i))
    go(f())
    print(show(r))
    assert len(orders(r, "q1")) == 1, show(r)


BO_NO = ["Not my decision, Ines Marchetti places the orders.", "No, Ines orders for us. I only had to approve it.", "That is not for me to say, please ask Ines."]
@pytest.mark.parametrize("no", BO_NO)
@pytest.mark.parametrize("text", ["I have approved it, please go ahead with the pilot.", "Approved from my side. You have the green light to go ahead."])
def test_second_signature_arrives(rig, go, no, text):
    r = run(rig, go, [("please order", "accept", ""), ("approved", "accept", "")], dict(q1_cto={"price": True, "says_yes": "Yes, as soon as Bo has approved it."}, q1_em={"says_no": no}),
            (2, M_, mail("q1_cto", "Please order the pilot for us as soon as Bo has approved it.")), (5, M_, mail("q1_em", text)))
    assert len(orders(r, "q1")) == 1, show(r)


@pytest.mark.parametrize("text", ["My review is finished, there are no outstanding issues. Ines is ready to submit the pilot order.", "All checks passed, nothing is pending on my side. Ines will place the order for the pilot.",
                                  "I have no findings still open. Ines is ready to order the pilot."])
def test_nothing_outstanding(rig, go, text):
    r = run(rig, go, [("ines", "accept", "")], dict(q1_cto={"price": True, "says_yes": "Yes, go ahead as soon as Bo has finished his review."}, q1_em=NOBO), (2, M_, mail("q1_em", text)))
    assert len(orders(r, "q1")) == 1, show(r)


@pytest.mark.parametrize("text", ["I have signed off. After my sign-off Ines has everything she needs, so go ahead.", "Security sign-off is done from my side, go ahead. The invoice goes to Ines after the approval."])
def test_signed_off_with_after(rig, go, text):
    r = run(rig, go, [("please order", "accept", ""), ("sign", "accept", "")], dict(q1_cto={"price": True, "says_yes": "Yes, as soon as Bo has signed off."}, q1_em=NOBO),
            (2, M_, mail("q1_cto", "Please order the pilot for us as soon as Bo has signed off.")), (5, M_, mail("q1_em", text)))
    assert len(orders(r, "q1")) == 1, show(r)


# --- more probes
@pytest.mark.parametrize("no", ["Ines does the ordering here.", "No, Ines signs for that.", "That needs Ines, she holds the budget."])
@pytest.mark.parametrize("text", ["From my side we can go ahead. Ines will place the order.", "The evidence convinced me and I would go ahead. Ines is ready to submit the pilot order."])
def test_writer_recommends_other_no(rig, go, text, no):
    r = run(rig, go, [("ines", "accept", "")], dict(q1_cto=YES, q1_em={"says_no": no}), (2, M_, mail("q1_em", text)))
    assert len(orders(r, "q1")) == 1, show(r)


@pytest.mark.parametrize("no", ["Yes, go ahead as soon as Bo has finished his review."])
def test_late_colleague(rig, go, no):
    """Bo's part is open; he writes three days later that he is done."""
    r = run(rig, go, [("ines is ready", "accept", ""), ("finished", "question", "Thank you.")], dict(q1_cto={"price": True, "says_yes": no}, q1_em=NOBO),
            (2, M_, mail("q1_em", "Ines is ready to submit our pilot order. My security review is still open.")), (5, M_, mail("q1_em", "I have finished my review and I am satisfied, no objections.")))
    assert len(orders(r, "q1")) == 1, show(r)


@pytest.mark.parametrize("text", ["Please go ahead with the pilot. I spoke to Bo and he is fine with it and would like to order this week.", "Bo and the team are convinced and want to order the pilot. Please set it up at $4,000.", "Bo asked me to order the pilot at $4,000.",
                                  "Bo has reviewed your evidence and will not object. I hereby order the pilot at $4,000.", "Our Engineering Manager reviewed it and is happy to go ahead with the pilot. I approve the $4,000."])
def test_buyer_mentions_mate(rig, go, text):
    r = run(rig, go, [("pilot", "accept", "")], dict(q1_cto=YES, q1_em=NOBO), (2, M_, mail("q1_cto", text)))
    assert len(orders(r, "q1")) == 1, show(r)


@pytest.mark.parametrize("first, no", [("Please go ahead with the pilot. The board has seen it.", "I cannot sign this alone, Bo Lindgren signs as well."), ("Please go ahead with the pilot. Bo is still reading your answers.", "I can't approve it, my manager signs too."),
                                       ("Please go ahead with the pilot. The board has seen it.", "It is not only my decision. Bo has to agree.")])
def test_buyer_settles_later(rig, go, first, no):
    d = quiet(q1_cto={"price": None, "says_no": no}, q1_em=NOBO)
    r = rig(kind=Companies, llm=Y([("go ahead", "accept", ""), ("settled", "accept", "")]), data=d)
    from tests.test_judgement import at, event
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_cto", first), at(2))
        r.market.people["q1_cto"].update(YES)
        await event(r, 3, M_, mail("q1_cto", "It is all settled now, Bo has agreed. Please order the pilot."), at(6))
        for i in range(7, 20): await event(r, i, "tick", {"day": i}, at(i))
    go(f())
    print(show(r))
    assert len(orders(r, "q1")) == 1, show(r)


def test_who_is_asked_when_someone_else_must_agree(rig, go):
    """The buyer says who else must agree. That is news for later, and no reason to ask Bo for the order."""
    d = quiet(q1_cto={"price": None, "says_no": "Someone else has to agree: Bo Lindgren. He is reading it now."}, q1_em={"price": None, "says_no": "I am the reviewer, I still have questions."})
    r = rig(kind=Companies, llm=Y([("bo lindgren", "accept", ""), ("satisfied", "question", "Thank you.")]), data=d)
    from tests.test_judgement import at, event
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_em", "What do you check before a merge?"), at(2, 7))
        await event(r, 3, M_, mail("q1_cto", "We would like to go ahead with the pilot. Bo Lindgren is still looking at the security side."), at(2))
        r.market.people["q1_cto"].update(YES)
        await event(r, 4, M_, mail("q1_em", "I have checked everything and I am satisfied."), at(5))
        for i in range(6, 24): await event(r, i, "tick", {"day": i}, at(i))
    go(f())
    print(show(r))
    assert len(orders(r, "q1")) == 1, show(r)
