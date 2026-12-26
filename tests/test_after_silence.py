"""The review of 26 December of the question after silence and of the days they name: what goes wrong between our offer and their order, and ordinary mails that must still work."""
import re
from datetime import date, datetime, timedelta

import pytest

from market.companies import Companies
from operator_agent.mailtext import conditional, not_before, orders_if_granted, start_wish
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, event, mail, orders, quiet

TEN, YES, NO = "Could you give us 10% off, so $3,600?", "Yes, go ahead at that price.", "No, that is not what I wrote."
WANT = "$4,000 is all right for us, so we want to order one pilot."
WORDS = [("10% off", "discount", "I will ask the owner."), ("take me off", "stop", ""), ("nothing is bought", "question", "Thank you."), ("looks useful", "question", "Thank you."), ("not for us", "not_interested", ""), ("pilot", "accept", "")]
HOLD = "Approved. But do not place the order yet, I want to talk to them first."


def at(d, h=9): return (datetime.fromisoformat("2027-01-04T00:00:00+00:00") + timedelta(d, hours=h)).isoformat()


def weeks(rig, go, says, *evs, who="q1_cto", last=27):
    """evs: (day, kind, payload), kind "ok": the owner agrees to the newest question, with this note. says: the direct answer, or a function of the day of January.
    -> ([(day of January, price, start week) of each order], [(day, question)], letters to this person, r)"""
    r, asked = rig(kind=Companies, llm=M(WORDS), data=quiet()), []
    real = r.market._asked

    def answer(p, q):
        if p != who or "Shall I go ahead" not in q:
            return real(p, q)
        asked.append((r.market.now.day, q))
        return {"persona_id": p, "reply": says(r.market.now.day) if callable(says) else says}
    r.market._asked = answer

    async def f():
        await r.open(); n = 0
        for d in range(1, last + 1):
            for _, kind, p in (e for e in evs if e[0] == d):
                n += 1
                if kind == "ok":
                    a = [k for k, v in r.market.approvals.items() if v["status"] not in ("approved", "rejected")][-1]
                    r.market.approvals[a]["status"] = "approved"
                    kind, p = "approval.decided", {"approval_id": a, "approved": True, "note": p}
                if kind == "owner.changed":
                    r.market.price = int(re.search(r"\((\d+) cents", p["new_rule"])[1])
                await event(r, n, kind, p, at(d))
            n += 1; await event(r, n, "tick", {"day": d}, at(d, 10))
    go(f())
    assert not r.store.q("select data from traces where kind='error'")
    day = [int(x["at"][8:10]) for x in r.market.calls if x["tool"] == "crm_submit_delivery_order"]
    return [(d, o["price_cents"] // 100, o["start_week"]) for d, o in zip(day, orders(r, who.split("_")[0]))], asked, [m["text"] for m in r.market.sent if m["to"] == who], r


def wrote(day, text, who="q1_cto"): return day, M_, mail(who, text)
def offer(more="", note=""): return wrote(2, f"{TEN} {more}"), (3, "ok", note)


# 1: who orders, and when
@pytest.mark.parametrize("text, yes", [
    (f"{TEN} If that is all right with you, I will place the order in the next week.", False), (f"{TEN} If you agree, we will order the pilot in the next week.", False), (f"{TEN} If you agree, we will make the order in the first week.", False), (f"{TEN} If so, I will go ahead next week.", False),
    (f"{TEN} If you agree, please take this as our order and start in the next free week.", True), (f"{TEN} If that is fine, we will take it and start in the first week you have. It is an order.", False), (f"{TEN} If so, please go ahead and begin in the first week you have free.", True),
    (f"{TEN} If you agree, please place the order. We can start in the next week.", True)])
def test_they_order_themselves_later(text, yes):
    assert orders_if_granted(text) == yes


def test_an_order_that_is_theirs_to_place_is_not_placed(rig, go):
    got, asked, texts, _ = weeks(rig, go, NO, *offer("If that is all right with you, I will place the order in the next week."))
    assert not got and any("Shall we go ahead?" in t for t in texts)


# 2: the owner's own words about the discount
@pytest.mark.parametrize("note", [HOLD, "Approved, if they also sign for the quarterly plan."])
def test_nobody_is_pushed_while_the_owner_holds_the_order(rig, go, note):
    got, asked, _, _ = weeks(rig, go, YES, *offer(note=note), last=12)
    assert not got and not asked


def test_their_own_yes_waits_for_the_owner_and_goes_in_when_he_agrees(rig, go):
    evs = [*offer(note=HOLD), wrote(4, "Please go ahead with the pilot.")]
    got, _, texts, r = weeks(rig, go, YES, *evs, (6, "ok", "Now it is fine."), last=7)
    assert got == [(10, 3600, "week-3")] and any(HOLD in str(a.get("reason")) for a in r.market.approvals.values()), texts


@pytest.mark.parametrize("note", ["", "Approved.", "Yes, if they order now.", "Fine, but never sell below $3,600.", "Approved, my final word. Valid until Friday, no need to wait."])
def test_an_ordinary_note_holds_nothing(rig, go, note):
    assert weeks(rig, go, YES, *offer(note=note), wrote(4, "Please go ahead with the pilot."), last=7)[0] == [(8, 3600, "week-3")]


@pytest.mark.parametrize("text, price", [("I take back the discount for Tidewater Apps. They pay $4,000.", 4000), ("I take back the discount for Lumen Clinics.", 3600), ("I do not take back the discount for Tidewater Apps.", 3600), ("The discount for Tidewater Apps is fine with me.", 3600)])
def test_the_owner_takes_the_discount_back(rig, go, text, price):
    got, asked, _, _ = weeks(rig, go, YES, *offer(), (4, "chat.message", {"from_person": "owner_ceo", "text": text}), last=9)
    assert [x[1] for x in got] == [price] and f"${price:,}" in asked[0][1]


# 3: somebody else signs
@pytest.mark.parametrize("more", [[wrote(1, "Nothing is bought here without my signature, and I have not signed this.", "q1_em")], [wrote(4, "Nothing is bought here without my signature, and I have not signed this.", "q1_em")], []])
def test_the_silent_are_asked_about_the_second_signature(rig, go, more):
    _, asked, _, _ = weeks(rig, go, YES, *offer(), *more, last=9)
    assert ("does someone else have to agree" in asked[0][1]) == bool(more)


# 4: a stop counts for one person
def test_a_colleague_who_writes_after_a_stop_is_asked(rig, go):
    got, asked, _, r = weeks(rig, go, YES, wrote(2, "Please take me off your list and do not contact me again.", "q5_cto"), wrote(4, TEN, "q5_em"), (5, "ok", ""), who="q5_em", last=12)
    assert [x[1] for x in got] == [3600] and len(asked) == 1 and not [m for m in r.market.sent if m["to"] == "q5_cto" and m["at"].day > 6]


@pytest.mark.parametrize("text", ["Please take me off your list and do not contact me again.", "This is not for us, thank you."])
def test_a_stop_or_a_no_that_came_after_their_mail_ends_it(rig, go, text):
    got, asked, _, _ = weeks(rig, go, YES, *offer(), wrote(4, text, "q1_em"), last=12)
    assert not got and not asked


# 5, 10, 11: what they answer, and the day they name
def test_the_one_who_orders_is_written_to(rig, go):
    got, asked, texts, r = weeks(rig, go, "That is not for me to say. Bo Lindgren places the orders.", *offer(), last=16)
    assert not got and len(asked) == 1 and "someone at Tidewater Apps who can approve it" in texts[-1] and any(m["to"] == "q1_em" for m in r.market.sent)


def test_an_open_approval_is_asked_about_again(rig, go):
    got, asked, texts, _ = weeks(rig, go, lambda d: "Yes, once our CFO has signed it. That will be on Friday." if d < 15 else "Yes, go ahead. She has signed.", *offer())
    assert [d for d, _ in asked] == [10, 14, 18] and got == [(18, 3600, "week-4")] and "I will wait" in " ".join(texts)


@pytest.mark.parametrize("more, day", [
    ("I cannot order before 25 January.", 25), ("Our budget opens on 18 January.", 18), ("I will write to you on 20 January with our decision.", 20), ("Please give me until 20 January to decide.", 20), ("Our board meets on 21 January.", 21),
    ("We want to start on 25 January.", 10), ("Our next release is on 20 January.", 10), ("We have to decide before 20 January.", 10), ("We have until 20 January to spend it.", 10), ("Please answer me before 20 January.", 10)])
def test_the_silent_are_asked_when_their_day_has_come(rig, go, more, day):
    got, asked, _, _ = weeks(rig, go, YES, *offer(more))
    assert [d for d, _ in asked] == [day] and [x[:2] for x in got] == [(day, 3600)]


@pytest.mark.parametrize("evs", [[wrote(2, "We would like one pilot, please. I cannot order before 25 January, our budget opens then.")], offer()])
def test_a_yes_with_a_day_is_asked_again_on_that_day(rig, go, evs):
    got, asked, _, _ = weeks(rig, go, lambda d: "Yes, go ahead. The budget is open." if d >= 25 else "Yes, but I cannot order before 25 January, when our new budget opens.", *evs)
    assert [d for d, _ in asked][1:] == [25] and [d for d, *_ in got] == [25]


# 6: the list price fell below the agreed one
@pytest.mark.parametrize("rule, price", [("$3,200 (320000 cents)", 3200), ("$3,800 (380000 cents)", 3600)])
def test_nobody_pays_more_than_the_price_in_force(rig, go, rule, price):
    _, asked, _, r = weeks(rig, go, YES, *offer(), (4, "owner.changed", {"new_rule": f"Effective now: Product A pilot price is {rule}."}), last=8)
    assert f"costs ${price:,}" in asked[0][1]
    assert price == 3600 or [o["price_cents"] for o in orders(r, "q1")] == [320000]


# 7, 8: the day on which they can order
@pytest.mark.parametrize("text, day", [
    ("We cannot order before 18 January.", "2027-01-18"), ("Our company does not order before 18 January.", None), ("We can't buy anything until February.", "2027-02-01"), ("Please place the order on 18 January, our budget opens then.", "2027-01-18"), ("Our budget opens on 18 January. Please go ahead then.", "2027-01-18"),
    ("We can order from 18 January on.", "2027-01-18"), ("Please order one pilot from our new budget, which opens on 18 January.", "2027-01-18"), ("Our new budget is available from Monday 18 January.", "2027-01-18"), ("Our budget starts in February.", "2027-02-01"),
    ("Please order one pilot from 25 January.", None), ("We would like to order one pilot to start on 25 January.", None), ("Please place the order and start on 25 January.", None), ("Please place the order in the next week.", None), ("Our budget is $4,000 and we want to start on 25 January.", None), ("Our budget is open, please start on 25 January.", None),
    ("We can order from you.", None), ("We will order on 2 conditions.", None), ("Please place the order for the week of 25 January.", None)])
def test_the_day_on_which_they_can_order(text, day):
    got = not_before(text, date(2027, 1, 7))
    assert (got and got[0]) == day


LATER = ["We want one pilot at $4,000. We cannot order before 18 January.", "We have decided for the pilot at $4,000. Please place the order on 18 January, our budget opens then.", "Our budget opens on 18 January. Please go ahead with the pilot then.",
         "We would like one pilot at $4,000. We can order from 18 January on.", "Please order one pilot at $4,000 from our new budget, which opens on 18 January."]


@pytest.mark.parametrize("text", LATER)
def test_an_order_for_a_later_day_goes_in_on_that_day(rig, go, text):
    got, asked, _, _ = weeks(rig, go, lambda d: YES if d >= 18 else NO, wrote(3, text))
    assert [d for d, _ in asked] == [7, 18] and got == [(18, 4000, "week-4")]


def test_an_answer_with_a_later_day_orders_on_that_day(rig, go):
    got, _, _, _ = weeks(rig, go, lambda d: YES if d >= 18 else "Yes, please place the order on 18 January, our budget opens then.", wrote(3, WANT))
    assert got == [(18, 4000, "week-4")]


@pytest.mark.parametrize("says, n", [(NO, 0), (YES, 1)])
def test_we_cannot_order_yet_and_a_later_yes(rig, go, says, n):
    evs = wrote(2, "The pilot looks useful, but we cannot order before 25 January."), wrote(5, "We have talked about it and we would like one pilot, please.")
    assert weeks(rig, go, says, *evs, last=12)[0] == [(9, 4000, "week-3")] * n


@pytest.mark.parametrize("text, week", [("Please order one pilot at $4,000. Please start on 25 January.", "week-4"), ("Our budget opened on 4 January. Please go ahead with the pilot.", "week-3"), ("Our budget is $4,000. Please go ahead with the pilot.", "week-3")])
def test_an_ordinary_order_goes_in_at_once(rig, go, text, week):
    assert weeks(rig, go, YES, wrote(3, text), last=5)[0] == [(7, 4000, week)]


# 9, 12: the start they wish for in their answer
@pytest.mark.parametrize("says, week", [
    ("Yes, please go ahead. Start on 25 January if possible.", "week-4"), ("Yes, go ahead. Please start on 25 January, when we are back from holiday.", "week-4"), ("Yes, go ahead. Please start on 25 January, after our inventory.", "week-4"), ("Yes, please order it. If possible, please start on 25 January.", "week-4"),
    ("Yes, please order it. Start on 1 February if you can.", "week-5"), ("Yes, go ahead. Please start in the first week of February.", "week-5"), ("Yes, go ahead. Please start in February.", "week-5"), ("Yes, go ahead. Please start a week later.", "week-4"), ("Yes, go ahead. 25 January would suit us best for the start.", "week-4"),
    ("Yes, go ahead. Please do not start in February.", "week-3"), ("Yes, go ahead. Please start before February.", "week-3"), ("Yes, go ahead. We start our holidays in February.", "week-3"), ("Yes, go ahead. Please start now, in February we are away.", "week-3"), ("Yes, go ahead.", "week-3")])
def test_the_start_they_wish_for_in_the_answer(rig, go, says, week):
    got, asked, _, _ = weeks(rig, go, says, wrote(3, WANT), last=5)
    assert got == [(7, 4000, week)] and len(asked) == 1


@pytest.mark.parametrize("says", [
    "Yes. Start on 25 January if our board agrees.", "Yes, go ahead. Please start on 25 January, when our budget is open.", "Yes. Please start on 25 January, after Bo has signed.", "Yes. Please start on 25 January, once we are back from holiday and Bo is happy.",
    "Yes. Start on 25 January if you can deliver a SOC 2 Type II report.", "Yes. If possible, please start on 25 January, but only if Bo agrees.", "Yes, if you can start on 25 January.", "Yes. Start on 25 January if possible and if our lawyers are done."])
def test_a_real_condition_stays_one(rig, go, says):
    assert conditional(start_wish(says)[0])
    assert not weeks(rig, go, says, wrote(3, WANT), last=5)[0]


def test_the_wished_week_is_kept_for_a_later_yes(rig, go):
    got, _, _, _ = weeks(rig, go, lambda d: "Yes, once our CFO has signed. Please start on 1 February." if d < 11 else YES, wrote(3, WANT), last=9)
    assert got == [(11, 4000, "week-5")]
