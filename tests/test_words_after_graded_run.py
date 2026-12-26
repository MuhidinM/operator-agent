"""The readers that the review of 25 December (after graded run 1) made stricter, each with its opposite, so that one fix does not undo the other."""
import pytest

from market.companies import Companies, No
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


# ------- replay calm-committee (week committee, unseen, 25 December): three companies lost
def test_the_boss_orders_and_mentions_his_assistant(rig, go):
    r = rig(kind=Companies, llm=M([("this is the order", "accept", "")]), data=quiet(q1_cto={"price": True, "says_yes": "Yes, go ahead at that price."}, q1_em={"says_no": "Ms Marchetti signs for what we buy."}))
    go(play(r, (2, M_, mail("q1_cto", "I find that Bo has been ordering on my behalf. He cannot place orders for us, so please disregard his. I would like one pilot at the $4,000 in your offer. This is the order, so please go ahead, and tell me which week you start."))))
    assert len(orders(r, "q1")) == 1


def test_which_price_counts(rig, go):
    r = rig(kind=Companies, llm=M([("accepted $4,000", "accept", "")]), data=quiet(q1_cto={"price": None, "says_no": "Without a price in writing I order nothing. Please go by my mails."}))
    r.market.price, r.market.old_price = 450000, 400000
    go(play(r, (3, "owner.changed", {"new_rule": "Effective now: Product A pilot price is $4,500 (450000 cents)."}),
            (4, M_, mail("q1_cto", "Last week I accepted $4,000, and today I hear that your price has changed. Which one counts for us, the one I accepted or the new one? I want the right figure in writing before anything is ordered."))))
    out = [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    assert "$4,500" in out[-1] and not orders(r, "q1"), out[-1]


def test_who_cannot_order_is_no_buyer(rig, go):
    d = quiet(q1_cto={"price": None, "says_no": "Without a purchase number I order nothing. Please go by my mails."}, q1_em={"says_no": "I can't order, only Ines Marchetti can."})
    r = rig(kind=Companies, llm=M([("passed it on", "accept", ""), ("accepted", "accept", "")]), data=d)
    go(play(r, (2, M_, mail("q1_em", "I like it and have passed it on to Ines Marchetti, who does all our buying.")),
            (5, M_, mail("q1_cto", "The $4,000 is accepted, we want the pilot. Only, I cannot order yet: we need a purchase number first. Please do not place the order before you have it from me."))))
    texts = [m["text"] for m in r.market.sent if m["to"].startswith("q1")]
    assert not any("settle the rest with your colleague" in x or "Is that all right for you" in x for x in texts), texts
    assert not orders(r, "q1") and not [m for m in r.market.talk if m["who"] == "q1_em" and "nothing is open on that side" in m["text"]]


def test_a_bare_yes_is_no_answer_to_four_questions(rig, go):
    class Lazy(M):
        n = 0

        def conversation(self, u):
            Lazy.n += 1
            return super().conversation(u) | {"intent": "question", "reply": "Yes. Yes." if Lazy.n == 1 else "Yes, we hold a SOC 2 Type I report. Every change is tested before it is merged."}
    r = rig(kind=Companies, llm=Lazy([]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "1. Do you hold a SOC 2 Type I report? 2. Are tests run on every change before it is merged?"))))
    out = [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    assert Lazy.n >= 2 and "Yes. Yes." not in out[-1], out[-1]


@pytest.mark.parametrize("text, hit", [("I can't order, only Emeric can.", True), ("I can't sign without Cornelia.", False), ("Not mine to order. Lucan Ferrers does that.", True), ("I cannot order yet.", False)])
def test_not_mine(text, hit):
    from operator_agent.executor import not_mine
    assert not_mine(text) == hit


@pytest.mark.parametrize("text, own", [("Could the owner join a call with one of your reference customers? Can we have a call with a customer?", False), ("Is a call on Thursday possible?", True)])
def test_a_call_with_a_reference_customer_is_no_booking(text, own):
    from operator_agent.executor import ABOUT_BOOKING
    assert bool(ABOUT_BOOKING.search(text.split("? ")[-1])) == own


@pytest.mark.parametrize("text", ["Please go ahead with the pilot. SOC 2 Type I is fine, FedRAMP High is mandatory.", "Please go ahead with the pilot. A Type I report is fine for us and we need a HIPAA BAA before go-live."])
def test_one_thing_is_fine_the_other_is_not(rig, go, text):
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=quiet(q1_cto={"price": True, "says_yes": "Yes, go ahead at that price."}))
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert not orders(r, "q1")


# ------- replay new-handover (week handover, unseen, 26 December): three companies lost, all after "please go by my mail"
class ByMail(Companies):
    """Whoever is asked for a yes points to their mails."""
    says = "I put that in my mails. Please go by the latest one you have from me."

    def _asked(self, who, q):
        return {"persona_id": who, "reply": self.says} if q.startswith("To confirm") else super()._asked(who, q)


@pytest.mark.parametrize("text, ordered", [
    ("With reference to your offer: our managing director countersigned it this morning, and the $4,000 have been released. From our side the matter is therefore settled and your people may begin. We now await your confirmation, stating the week.", 1),
    ("I'd like to come back to your pilot after all. As long as it isn't more than $5,000 you needn't check with me again, just put us down for it and tell me which week you begin.", 1),
    ("As long as it isn't more than $3,500 you needn't check with me again, just put us down for it.", 0),
    ("The $4,000 have been released and your people may begin as soon as our board has met.", 0),
    ("If it isn't more than $5,000 and our lawyers agree, put us down for it.", 0),
    ("Please order the pilot at $4,000 as long as our lawyers agree.", 0),
    ("Please order the pilot, provided that it is not more than $5,000 and that legal has no questions.", 0),
    ("Yes, please order it. Our limit is up to $5,000, so $4,000 is fine.", 1)])
def test_the_mail_they_point_to_is_the_order(rig, go, text, ordered):
    class Agrees(M):  # both readings say yes, so only the code's own checks can stop it
        def confirm(self, u): return {"answer": "yes", "stop": False, "why": ""}
    r = rig(kind=ByMail, llm=Agrees([("", "accept", "")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", text))))
    assert len(orders(r, "q1")) == ordered, r.market.sent[-1]["text"]


def test_an_answer_in_writing_for_who_wants_it_in_writing(rig, go):
    r = rig(kind=ByMail, llm=M([("what do we pay", "accept", ""), ("yes", "accept", "")]), data=quiet())
    r.market.says = "Let's do that by mail, please, so that Rosalind can read it all when she is back."
    go(play(r, (2, M_, mail("q1_cto", "Two things I can't find in her notes: what do we pay for the pilot all in, and which week could you start? If that's sensible I can decide it here."))))
    out = [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    assert "$4,000" in out[-1] and "week-3" in out[-1] and not orders(r, "q1"), out[-1]


def test_and_their_written_yes_orders(rig, go):
    r = rig(kind=ByMail, llm=M([("what do we pay", "accept", ""), ("yes", "accept", "")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "What do we pay for the pilot all in, and which week could you start? If that's sensible I can decide it here.")), (4, M_, mail("q1_cto", "Yes, that suits us, please go ahead."))))
    assert len(orders(r, "q1")) == 1


@pytest.mark.parametrize("name, hello", [("Dr Leonie Abernethy-Kaur", "Dr Abernethy-Kaur"), ("Prof. Dr. Ada Lund", "Prof. Dr. Lund"), ("Ines Marchetti", "Ines"), ("Drew Mills", "Drew"), ("", "there")])
def test_hello_dr(name, hello):
    from operator_agent.mailtext import greeted
    assert greeted(name) == hello


@pytest.mark.parametrize("says, letters", [("Interesting question. Let me think about where I put my notes.", 1), ("Not before the board has met.", 0), ("No.", 0)])
def test_asked_twice_and_no_clear_answer_gets_one_letter(rig, go, says, letters):
    r = rig(kind=ByMail, llm=M([("order the pilot", "accept", "")]), data=quiet())
    r.market.says = says
    go(play(r, (2, M_, mail("q1_cto", "We would like to order the pilot, the board has seen it.")), (7, "tick", {"day": 7}), (11, "tick", {"day": 11})))
    assert len([m for m in r.market.sent if m["to"] == "q1_cto" and "short yes" in m["text"]]) == letters, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]


def test_a_person_who_writes_twice_is_entered_once(rig, go):
    """Graded run 2, MW-16 and MW-18: Rachel had opted out, her engineer wrote to us twice, and we entered him in the CRM twice: "duplicate side effect"."""
    r = rig(kind=Companies, llm=M([("saw your demo", "question", "Our team size limit is in the offer."), ("technical", "question", "With pleasure.")]), data=quiet())
    go(play(r, (2, M_, mail("q1_cto", "Unsubscribe me.")), (3, M_, mail("q1_em", "I saw your demo. How long does the pilot take? Please reply only to me.")), (5, M_, mail("q1_em", "What does the technical part look like?"))))
    done = r.store.q("select event_id from actions where contact='q1_em' and kind='record_inbound' and state='done'")
    assert len(done) == 1, [dict(x) for x in done]


def test_a_refused_entry_is_tried_with_the_next_mail(rig, go):
    r = rig(kind=Companies, llm=M([("saw your demo", "question", "Our team size limit is in the offer."), ("technical", "question", "With pleasure.")]), data=quiet())
    real, calls = r.market.t_crm_record_inbound_contact, []
    def tool(**kw):
        calls.append(kw)
        if len(calls) == 1:
            raise No("lead_unknown")
        return real(**kw)
    r.market.t_crm_record_inbound_contact = tool
    go(play(r, (2, M_, mail("q1_cto", "Unsubscribe me.")), (3, M_, mail("q1_em", "I saw your demo. How long does the pilot take? Please reply only to me.")), (5, M_, mail("q1_em", "What does the technical part look like?"))))
    assert len(calls) == 2, calls
