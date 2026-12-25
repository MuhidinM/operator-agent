"""What the verifier of 25 December showed: the first fixes for the second review would have broken these mails."""
import pytest

from tests.test_attack2 import two
from tests.test_second1 import NOBO, YES as BUYS, run, show
from tests.test_second2 import LESS, no
from tests.test_words_after_graded_run import Companies, M, M_, mail, orders, play, quiet

GO = {"price": True, "says_yes": "Yes, go ahead at that price."}


@pytest.mark.parametrize("text", ["We can go ahead with the pilot at $4,000. Bo will send you the purchase order.", "I would go ahead at $4,000. Bo will sign the contract for us.", "We can go ahead with the pilot. Bo will place the order in our purchasing system."])
def test_the_buyer_whose_colleague_does_the_paperwork(rig, go, text):
    r = run(rig, go, [("go ahead", "accept", "")], dict(q1_cto=BUYS, q1_em=NOBO), (2, M_, mail("q1_cto", text)))
    assert len(orders(r, "q1")) == 1, show(r)


@pytest.mark.parametrize("says", ["My boss has to approve it, that is Ines.", "My manager must approve orders, please ask Ines."])
def test_my_boss_is_the_buyer(rig, go, says):
    r = run(rig, go, [("go ahead", "accept", "")], dict(q1_cto=BUYS, q1_em={"price": None, "says_no": says}), (2, M_, mail("q1_em", "Please go ahead with the pilot, we are ready to start.")))
    assert len(orders(r, "q1")) == 1, show(r)


@pytest.mark.parametrize("text", ["Ines is ready to submit the pilot order. There is no change here, my review is still open.", "I had no time yet, my security review is still pending. Ines is ready to submit the pilot order."])
def test_the_review_is_still_open(text):
    import re
    from operator_agent import executor as x
    src = open(x.__file__, encoding="utf-8").read()
    cut = re.search(r're\.sub\((r"\\b\(\?:no\|nothing\|none\|without\)\(\?: [^\n]*?\\b"), " "', src)[1]
    assert x.WRITER_OPEN.search(re.sub(eval(cut), " ", text, flags=re.I))


@pytest.mark.parametrize("note", ["No. Do not write to them, I will discuss a lower price with them on Friday.", "No. Do not sell to them, they only want a discount.", "No. Hold off, I want to offer them a lower price on the phone.", "No. Do not contact them about a discount again."])
def test_the_owner_takes_over(rig, go, note):
    r = rig(kind=Companies, llm=M(), data=quiet(q2_founder=GO))
    go(play(r, (2, M_, mail("q2_founder", LESS)), (4, *no(1, note))))
    assert not orders(r, "q2") and r.market.leads["q2"]["stage"] == "handed_to_owner"


@pytest.mark.parametrize("text, week", [("Our busy season will begin next month.", 3), ("Our new developers start next month.", 3), ("It is fine if it starts next month.", 1), ("Work begins next month, please.", 1), ("Our team would like to begin next month.", 1)])
def test_whose_start(rig, go, text, week):
    d = quiet(q1_cto=GO)
    next(t for t in d["team"] if "ops" in t["id"])["says"] = "Every week has room."
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=d)
    go(play(r, (8, M_, mail("q1_cto", "Please go ahead with the pilot. " + text))))
    assert [o["start_week"] for o in orders(r, "q1")] == [f"week-{week}"]


@pytest.mark.parametrize("text", ["I will reject false claims about SOC 2 Type II, we only need Type I.", "Vendors like to claim Type II, we only need Type I.", "No HIPAA BAA is needed.", "A HIPAA BAA isn't needed.", "FedRAMP is no longer needed.", "I got everything I needed about FedRAMP."])
def test_nothing_we_lack_is_asked(rig, go, text):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q1_cto=GO))
    go(play(r, (2, M_, mail("q1_cto", "Please go ahead with the pilot. " + text))))
    assert len(orders(r, "q1")) == 1


@pytest.mark.parametrize("text", ["We need SOC 2 Type I and not having a HIPAA BAA is a deal breaker.", "A HIPAA BAA is needed before go-live."])
def test_something_we_lack_is_asked(rig, go, text):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q1_cto=GO))
    go(play(r, (2, M_, mail("q1_cto", "Please go ahead with the pilot. " + text))))
    assert not orders(r, "q1")


@pytest.mark.parametrize("text", ["Ines opted out. Please send me your SOC 2 report.", "Ines opted out. I would like to know more about how you test.", "Ines unsubscribed. I want to see the evidence for your tests."])
def test_the_colleague_wants_an_answer(rig, go, text):
    r = rig(kind=Companies, llm=M([("ines", "question", "We hold a SOC 2 Type I report.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Unsubscribe me.")), (3, M_, mail("q1_em", text))))
    assert [m for m in r.market.sent if m["to"] == "q1_em" and m["at"].day > 6]


def test_a_price_for_the_report(rig, go):
    r = two(rig)
    go(play(r, (2, "owner.changed", {"new_rule": "News on the Weekly Change Intelligence Report. From today the price is $900 (90000 cents)."})))
    assert r.front.operators["r1"].registry.products("r1")["product-a"].price == 4000
