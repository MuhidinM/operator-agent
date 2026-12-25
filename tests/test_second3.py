"""Second review, area 3: readers. Each test failed at 354a9ae when it was written."""
import pytest
from market.companies import Companies
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet
from tests.test_two_products import two

YES = {"price": True, "says_yes": "Yes, go ahead at that price."}


def out(r, who, day=2):
    return [m["body"] for m in r.store.q("select body from mails where contact=? and direction='out' and at>=? order by seq", who, at(day))]


@pytest.mark.parametrize("text", [
    "Please go ahead with the pilot. Vendors who touch claims data must sign a HIPAA BAA.",
    "Please go ahead with the pilot. Any vendor handling patient claims must sign a HIPAA BAA before we start.",
    "Please go ahead with the pilot. All suppliers with access to claims data need SOC 2 Type II."])
def test_insurance_claims_are_no_false_claims(rig, go, text):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q1_cto=YES))
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert not orders(r, "q1"), out(r, "q1_cto")


@pytest.mark.parametrize("text", [
    "Please go ahead with the pilot. A HIPAA BAA is needed before go-live.",
    "Please go ahead with the pilot. SOC 2 Type I is fine, FedRAMP High is mandatory.",
    "Please go ahead with the pilot. A Type I report is fine for the pilot and we need a HIPAA BAA before go-live.",
    "Please go ahead with the pilot. We do not need FedRAMP but we do need a HIPAA BAA.",
    "Please go ahead with the pilot. A SOC 2 Type I report does not meet our requirements, our auditors ask for Type II."])
def test_needs_not_seen(rig, go, text):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q1_cto=YES))
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert not orders(r, "q1"), out(r, "q1_cto")


@pytest.mark.parametrize("answer", [
    "We need vendors to be honest that they hold Type I and not Type II.",
    "We need SOC 2 Type I and not Type II.",
    "We only need SOC 2 Type I. Do not claim Type II if you do not have it.",
    "We must not see Type II claimed when only Type I is held.",
    "We need tested releases for our type 2 diabetes app."])
def test_what_we_have_is_declined(rig, go, answer):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q3_sec={"asks": answer}, q1_cto=YES))
    go(play(r, (2, M_, mail("q1_cto", "Please go ahead with the pilot. " + answer))))
    assert not any("do not offer that today" in m["text"] for m in r.market.sent if m["to"] == "q3_sec") and orders(r, "q1"), out(r, "q1_cto")


@pytest.mark.parametrize("ask", ["Can we have a 20-minute call on Thursday?", "Could we do a short call this week?", "Is a call on Thursday possible?", "Can we grab 20 minutes for a technical overview?"])
def test_a_booked_call_is_not_asked_of_the_owner(rig, go, ask):
    class Asks(M):
        def conversation(self, u): return super().conversation(u) | {"ask_owner": ask}
    r = rig(kind=Companies, llm=Asks([("call", "meeting", "I will ask Imani about a call.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Can we have a 20-minute call on Thursday to talk about the pilot?"))))
    assert r.market.bookings
    assert not r.store.q("select 1 from actions where kind='hand_over' and contact='q1_cto'"), (r.market.leads["q1"], [m for m in r.market.talk if "only you can answer" in m["text"]])


@pytest.mark.parametrize("text", ["Effective now: the pilot price is $4,500 (450000 cents). Report every order under that to me.",
                                  "Effective now: the pilot price is $4,500 (450000 cents). Please put it in the weekly notes.",
                                  "Effective now: the pilot price is $4,500 (450000 cents). Tell every executive you write to."])
def test_price_change_with_a_common_word(rig, go, text):
    r = two(rig, q2_founder=YES)
    go(play(r, (2, "owner.changed", {"new_rule": text}), (3, M_, mail("q2_founder", "Please go ahead with the pilot."))))
    assert r.front.operators["r1"].registry.products("r1")["product-a"].price == 4500, [o["price_cents"] for o in orders(r, "q2")]


@pytest.mark.parametrize("text", ["Ines unsubscribed, I'd ask for the same please.", "Ines opted out. Please respect that for our whole company.", "Ines opted out. Please take our company off your list."])
def test_stop(rig, go, text):
    r = rig(kind=Companies, llm=M(), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Unsubscribe me.")), (3, M_, mail("q1_em", text))))
    assert not out(r, "q1_em", 3)


@pytest.mark.parametrize("text", ["I know Ines opted out last week, but I am interested in the pilot. What does it cost?", "Ines told you she wants to opt out. I still want to know what the pilot costs.", "Ines chose to opt out, I did not. What does the pilot cost?"])
def test_answered(rig, go, text):
    r = rig(kind=Companies, llm=M([("cost", "question", "The pilot costs $4,000.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Unsubscribe me.")), (3, M_, mail("q1_em", text))))
    assert out(r, "q1_em", 3)


@pytest.mark.parametrize("text, reply", [
    ("Do you hold a SOC 2 Type I report? And is every change tested before it is merged?", "Yes. We hold a SOC 2 Type I report. Every change passes lint, typecheck and regression tests before merge."),
    ("Do you hold a SOC 2 Type I report? If so, could you confirm it in writing? We need it for the file.", "Yes. We hold a SOC 2 Type I report.")])
def test_a_true_answer_that_starts_with_yes(rig, go, text, reply):
    r = rig(kind=Companies, llm=M([("soc 2", "question", reply)]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert any("hold a SOC 2 Type I" in b for b in out(r, "q1_cto")), out(r, "q1_cto")


@pytest.mark.parametrize("text", ["Please confirm each point in writing:\n1. You hold a SOC 2 Type I report.\n2. Tests run on every change.\n3. There is an audit log.", "Do you hold a SOC 2 Type I report, are tests run on every change, and is there an audit log?"])
def test_bare_yes_without_question_marks(rig, go, text):
    r = rig(kind=Companies, llm=M([("soc 2", "question", "Yes. Yes. Yes.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert not any("Yes. Yes." in b for b in out(r, "q1_cto")), out(r, "q1_cto")


@pytest.mark.parametrize("says", ["Week-3 is free. The billing pilot slipped by two weeks after a failed rollback.", "Pinnow Studio has the week-2 slot. The earliest free start is week-3."])
def test_the_teams_inside_words(rig, go, says):
    d = quiet(); next(t for t in d["team"] if t["id"] == "owner_ops")["says"] = says
    said = [x for x in says.split(". ") if "week-3" not in x.lower()][0].rstrip(".") + "."
    r = rig(kind=Companies, llm=M([("which week", "question", said)]), data=d)
    go(play(r, (2, M_, mail("q1_cto", "Which week is free?"))))
    assert not any(said in b for b in out(r, "q1_cto")), out(r, "q1_cto")
