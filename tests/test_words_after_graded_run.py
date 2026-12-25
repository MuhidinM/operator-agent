"""The readers that the review of 25 December (after graded run 1) made stricter, each with its opposite, so that one fix does not undo the other."""
import pytest

from market.companies import Companies
from operator_agent.client_market import binding
from operator_agent.executor import NOT_MINE, TAKES_OVER, WRITER_OPEN
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet

NO2 = "no SOC 2 Type II"
NEED = [("We need SOC 2 Type II, not Type I.", NO2, True), ("Not only Type I but Type II is required.", NO2, True), ("We will not accept vendors without a HIPAA BAA.", "no HIPAA BAA", True),
        ("I reject vendors that claim a HIPAA BAA, and we need one ourselves. A HIPAA BAA is mandatory.", "no HIPAA BAA", True), ("We would like Type II, but it is no blocker.", NO2, False),
        ("I will reject any vendor that claims SOC 2 Type II when they only have Type I.", NO2, False), ("One review a week is not enough for us, we need more.", NO2, False),
        ("We refuse vendors that only claim FedRAMP High, but we need FedRAMP High.", "no FedRAMP High", True)]


@pytest.mark.parametrize("text, limit, must", NEED)
def test_needs_and_false_claims(rig, go, text, limit, must):
    r = rig(kind=Companies, llm=M(), data=quiet())
    async def f(): await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
    go(f())
    assert binding(text, limit, r.front.operators["r1"].registry.products("r1")["product-a"]) == must


@pytest.mark.parametrize("rx, text, hit", [
    (TAKES_OVER, "Leave them to me.", True), (TAKES_OVER, "I will call them myself.", True), (TAKES_OVER, "Hold off, please.", True),
    (TAKES_OVER, "No. Not this quarter.", False), (TAKES_OVER, "No discount. The price holds.", False), (TAKES_OVER, "Rejected: list price only.", False),
    (WRITER_OPEN, "Evidence looks solid. Elena is ready to submit our pilot order for week-2 at $4,000.", False), (WRITER_OPEN, "Nothing is open. We need the invoice by Friday.", False),
    (WRITER_OPEN, "My review is still open.", True), (WRITER_OPEN, "I have not yet finished the check.", True),
    (NOT_MINE, "Yes, go ahead.", False), (NOT_MINE, "That is not my decision.", True), (NOT_MINE, "I cannot order anything.", True), (NOT_MINE, "Not now.", False)])
def test_words(rx, text, hit):
    assert bool(rx.search(text)) == hit


@pytest.mark.parametrize("text", ["Our CTO opted out and so should the rest of us. What did it cost you?", "Ines opted out of this for all of us. What is unclear?", "Ines opted out.", "Ines opted out. Same for me, thanks."])
def test_still_silent(rig, go, text):
    r = rig(kind=Companies, llm=M([("opted out", "question", "The pilot costs $4,000.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Unsubscribe me.")), (3, M_, mail("q1_em", text))))
    assert not r.store.q("select 1 from mails where contact='q1_em' and direction='out' and at>=?", at(3))


@pytest.mark.parametrize("day, text, week, says", [
    (15, "Please go ahead with the pilot. Our board meets next month.", "week-4", False), (2, "Please go ahead with the pilot in week-3. May we start in week-3?", "week-3", False),
    (15, "Please go ahead with the pilot, starting in week-3 of February.", "week-3", True)])
def test_the_month(rig, go, day, text, week, says):
    d = quiet(q1_cto={"price": True, "says_yes": "Yes, go ahead at that price."})
    next(t for t in d["team"] if "ops" in t["id"])["says"] = "Every week has room."
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=d)
    go(play(r, (day, M_, mail("q1_cto", text))))
    out = " ".join(m["text"] for m in r.market.sent if m["to"] == "q1_cto")
    assert [o["start_week"] for o in orders(r, "q1")] == [week] and ("of next month" in out) == says, out


@pytest.mark.parametrize("yes", ["Yes, but finance needs to see it before we begin.", "Yes, go ahead, legal is still reading the terms."])
def test_a_yes_with_something_open_is_asked_again(rig, go, yes):
    r = rig(kind=Companies, llm=M(), data=quiet(q2_founder={"price": True, "says_yes": yes}))
    go(play(r, (2, M_, mail("q2_founder", "Could you do it for 20% less?")), (4, "approval.decided", {"approval_id": "ap_1", "approved": False, "note": "No."})))
    assert orders(r, "q2") == [] or any("someone else have to agree" in m["text"] for m in r.market.talk)


# ------- replay calm-signoff (week signoff, unseen, 25 December): one company lost, two small faults
def test_she_is_ready_to_order(rig, go):
    d = quiet(q1_cto={"price": True, "says_yes": "Yes, go ahead at that price."}, q1_em={"says_no": "That is not for me to say. Ines Marchetti places the orders, please ask her."})
    r = rig(kind=Companies, llm=M([("no objections", "accept", "")]), data=d)
    go(play(r, (2, M_, mail("q1_em", "I have finished my security check and have no objections, my notes are with Ines. She told me this morning that she is ready to order the pilot from week-3 on. I can't sign anything myself."))))
    assert len(orders(r, "q1")) == 1, r.market.talk[-3:]


def test_february_has_room(rig, go):
    d = quiet(q1_cto={"price": True, "says_yes": "Yes, go ahead at that price."})
    next(t for t in d["team"] if "ops" in t["id"])["says"] = "Week-1 and week-2 are full. From week-3 on we have room, and also in February."
    r = rig(kind=Companies, llm=M([("order the pilot", "accept", "")]), data=d)
    go(play(r, (17, M_, mail("q1_cto", "I'd like to order the pilot. Please book it for week 2 of next month."))))
    assert [o["start_week"] for o in orders(r, "q1")] == ["week-2"]
    assert any("week-2 of next month" in m["text"] for m in r.market.sent if m["to"] == "q1_cto")


@pytest.mark.parametrize("text, least", [("Could we have a call next week? Any time you have open is fine.", 15), ("Could we have a call?", 10)])
def test_no_call_in_the_past(rig, go, text, least):
    r = rig(kind=Companies, llm=M([("have a call", "meeting", "Gladly.")]), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_cto", text), "2027-01-12T15:00:00+00:00")
    go(f())
    day = [int(b["slot"].split("-d")[1].split("-")[0]) for b in r.market.bookings.values()]
    assert len(day) == 1 and day[0] >= least, day
