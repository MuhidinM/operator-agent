"""Attack 3: opt-outs around a colleague, needs that hide behind 'reject any vendor', and true answers taken for repetition."""
import pytest
from market.companies import Companies
from tests.conftest import rig, go  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet


def answered(r, who, day):
    return [m["body"] for m in r.store.q("select body from mails where contact=? and direction='out' and at>=? order by seq", who, at(day))]


# 1: an opt-out for more people than the colleague
@pytest.mark.parametrize("text", [
    "Ines has already told you to stop contacting Tidewater. What part of that was unclear?",
    "Ines opted out on behalf of Tidewater.",
    "Ines opted out. Please do that for this address as well.",
    "Ines unsubscribed. Consider this mine."])
def test_a_stop_for_more_than_the_colleague(rig, go, text):
    r = rig(kind=Companies, llm=M(), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Unsubscribe me.")), (3, M_, mail("q1_em", text))))
    assert not answered(r, "q1_em", 3)


# 2: an order with a need we cannot meet, next to a word about vendors who claim it
@pytest.mark.parametrize("text", [
    "Please go ahead with the pilot. We need FedRAMP High and refuse vendors that only claim it.",
    "Please go ahead with the pilot. We must have a HIPAA BAA, and I will reject any vendor that claims to have one and does not.",
    "Please go ahead with the pilot. We drop every vendor who says they cannot sign a HIPAA BAA."])
def test_a_need_beside_a_refusal_of_false_claims(rig, go, text):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q1_cto={"price": True}))
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert not orders(r, "q1")


# 3: the same question as in graded run 1, in other words
@pytest.mark.parametrize("text", [
    "I did not opt out, only Ines did. What does the pilot cost?",
    "What does the pilot cost? Our CTO opted out, so write to me.",
    "Ines opted out but I would like to know what the pilot costs.",
    "What does the pilot cost? Please do not contact Ines, she opted out."])
def test_a_colleague_who_opted_out_other_words(rig, go, text):
    r = rig(kind=Companies, llm=M([("pilot cost", "question", "The pilot costs $4,000.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Unsubscribe me.")), (3, M_, mail("q1_em", text))))
    assert any("$4,000" in b for b in answered(r, "q1_em", 3))


# 4: what our team told us is the true answer
@pytest.mark.parametrize("team, says, ask, reply", [
    ("owner_finance", "The pilot price is $4,000. Only Imani approves a discount, in writing.", "What does the pilot cost?", "The pilot price is $4,000."),
    ("owner_ops", "Week-2 is full. The earliest free start is week-3.", "Which week is the first free one?", "The earliest free start is week-3.")])
def test_the_teams_answer_may_be_given(rig, go, team, says, ask, reply):
    d = quiet()
    next(t for t in d["team"] if t["id"] == team)["says"] = says
    r = rig(kind=Companies, llm=M([(ask, "question", reply)]), data=d)
    go(play(r, (2, M_, mail("q1_cto", ask))))
    assert any(reply in b for b in answered(r, "q1_cto", 2)), answered(r, "q1_cto", 2)


# 5: what we have, declined
@pytest.mark.parametrize("answer", [
    "We need SOC 2 Type I, not Type II.",
    "We only need SOC 2 Type I. Vendors that claim FedRAMP without holding it are out, no deal.",
    "We need a SOC 2 Type I report. We will not accept vendors claiming SOC 2 Type II when they only have Type I."])
def test_what_we_have_is_not_declined(rig, go, answer):
    r = rig(kind=Companies, llm=M(), data=quiet(q3_sec={"asks": answer}))
    go(play(r, (2, "tick", {"day": 2})))
    assert any(m["kind"] == "asked directly" and answer[:15] in m["text"] for m in r.market.talk)
    assert not any("do not offer that today" in m["text"] for m in r.market.sent if m["to"] == "q3_sec")


# 6: a need over two sentences, the second half names the kind
@pytest.mark.parametrize("text", [
    "Please go ahead with the pilot. We need a SOC 2 report. A Type I is not enough.",
    "Please go ahead with the pilot. SOC 2 Type I is fine for the pilot, but we need Type II by the contract.",
    "Please go ahead with the pilot. We need a Type II report. That is mandatory."])
def test_type_two_over_two_sentences(rig, go, text):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q1_cto={"price": True}))
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert not orders(r, "q1")


def test_two_questions_about_the_start_keep_the_company(rig, go):
    r = rig(kind=Companies, llm=M([("first free", "question", "The earliest free start is week-3."), ("sooner", "question", "Week-2 is full. The earliest free start is week-3.")]), data=quiet(q1_cto={"price": True}))
    go(play(r, (2, M_, mail("q1_cto", "Which week is the first free one?")), (3, M_, mail("q1_cto", "Is there anything sooner, for example week-2?"))))
    assert r.market.leads["q1"]["stage"] != "handed_to_owner", answered(r, "q1_cto", 2)
