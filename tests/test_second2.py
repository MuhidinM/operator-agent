"""Second review: after a refusal, prices, weeks and calls."""
import pytest
from market.companies import Companies
from tests.conftest import rig, go  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet

YES = "Yes, go ahead at that price."
LESS = "Could you do it for 20% less?"


def no(n, note): return "approval.decided", {"approval_id": f"ap_{n}", "approved": False, "note": note}


@pytest.mark.parametrize("note", ["No. We do not sell below list price.", "No, we never sell at a discount.", "No. Do not write them a lower price, $4,000 is the price.", "No. We don't deal in discounts.", "No. Hold off on discounts this quarter."])
def test_owner_gives_the_reason_for_no(rig, go, note):
    r = rig(kind=Companies, llm=M(), data=quiet(q2_founder={"price": True, "says_yes": YES}))
    go(play(r, (2, M_, mail("q2_founder", LESS)), (4, *no(1, note))))
    print(r.market.leads["q2"], [m["text"] for m in r.market.sent if m["to"] == "q2_founder"][-1])
    assert len(orders(r, "q2")) == 1


@pytest.mark.parametrize("said", ["That is more than we have. Could you ask again whether $3,200 is possible?", "Not at that price. Can't you do it for $3,200?", "Not at $4,000. We need the 20% off, can you make that work?"])
def test_the_same_refused_price_is_not_asked_again(rig, go, said):
    r = rig(kind=Companies, llm=M(), data=quiet(q2_founder={"price": None, "says_no": said}))
    go(play(r, (2, M_, mail("q2_founder", LESS)), (4, *no(1, "No.")), (6, *no(2, "No.")), (8, *no(3, "No.")), (10, *no(4, "No."))))
    print(r.market.leads["q2"], r.market.approvals, [m["text"] for m in r.market.sent if m["to"] == "q2_founder"])
    assert len(r.market.approvals) == 1


@pytest.mark.parametrize("text", ["Please go ahead with the pilot. Our busy season starts next month, so the sooner the better.", "Please go ahead with the pilot. Our new release cycle begins next month and we want this in place before then."])
def test_something_of_theirs_starts_next_month(rig, go, text):
    d = quiet(q1_cto={"price": True, "says_yes": YES})
    next(t for t in d["team"] if "ops" in t["id"])["says"] = "Every week has room."
    r = rig(kind=Companies, llm=M([("go ahead", "accept", "")]), data=d)
    go(play(r, (8, M_, mail("q1_cto", text))))
    print([m["text"] for m in r.market.sent if m["to"] == "q1_cto"])
    assert [o["start_week"] for o in orders(r, "q1")] == ["week-3"]


@pytest.mark.parametrize("said", ["Yes, go ahead at that price. The board has approved it.", "Yes, please go ahead. Our board approved the full price as well."])
def test_yes_after_no_when_the_board_had_to_agree(rig, go, said):
    r = rig(kind=Companies, llm=M([("20% less", "discount", "")]), data=quiet(q2_founder={"price": True, "says_yes": said}))
    go(play(r, (2, M_, mail("q2_founder", "I can't approve this myself, our board has to. Could you do it for 20% less?")), (4, *no(1, "No."))))
    print(r.market.leads["q2"], [m["text"] for m in r.market.sent if m["to"] == "q2_founder"][-2:], [m["text"] for m in r.market.talk if m["who"] == "q2_founder"][-3:])
    assert orders(r, "q2") or r.market.leads["q2"]["stage"] == "handed_to_owner"


@pytest.mark.parametrize("text", ["I am travelling this week. Could we have a call next week?", "This week is full for me. Can we have a call next week?"])
def test_call_next_week_not_this(rig, go, text):
    r = rig(kind=Companies, llm=M([("have a call", "meeting", "Gladly.")]), data=quiet())
    go(play(r, (1, M_, mail("q1_cto", text))))
    print(r.market.bookings)
    assert [int(b["slot"].split("-d")[1].split("-")[0]) > 7 for b in r.market.bookings.values()] == [True]


def test_call_asked_when_calendar_is_over(rig, go):
    r = rig(kind=Companies, llm=M([("have a call", "meeting", "Gladly.")]), data=quiet())
    r.market.slots = ["m-d3-1000"]
    go(play(r, (10, M_, mail("q1_cto", "Could we have a call?"))))
    print(r.market.leads["q1"], r.market.bookings, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"][-1])
    assert r.market.leads["q1"]["stage"] == "handed_to_owner"


@pytest.mark.parametrize("said", ["Not at that price. Can't you do it for $3,200?", "Not at $4,000. We need the 20% off, can you make that work?"])
def test_the_same_refused_price_is_not_asked_again_2(rig, go, said):
    r = rig(kind=Companies, llm=M([("20% less", "discount", ""), ("$3,200", "discount", ""), ("20% off", "discount", "")]), data=quiet(q2_founder={"price": None, "says_no": said}))
    go(play(r, (2, M_, mail("q2_founder", LESS)), (4, *no(1, "No.")), (6, *no(2, "No.")), (8, *no(3, "No.")), (10, *no(4, "No."))))
    print(r.market.leads["q2"], list(r.market.approvals), [m["text"] for m in r.market.sent if m["to"] == "q2_founder"][2:])
    assert len(r.market.approvals) == 1


def test_restart_then_call(rig, go):
    r = rig(kind=Companies, llm=M([("have a call", "meeting", "Gladly.")]), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        r.store.db.close(); r.start()
        await event(r, 2, M_, mail("q1_cto", "Could we have a call?"), "2027-01-14T15:00:00+00:00")
    go(f())
    print(r.market.bookings)
    assert [int(b["slot"].split("-d")[1].split("-")[0]) >= 11 for b in r.market.bookings.values()] == [True]


@pytest.mark.parametrize("last", [27, None])
def test_call_asked_on_the_last_day(rig, go, last):
    d = quiet(); d["timed"] = True
    r = rig(kind=Companies, llm=M([("have a call", "meeting", "Gladly.")]), data=d)
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_cto", "This looks good. Could we have a call with your boss?"), at(26, 16))
        if last: await event(r, 3, "tick", {"day": 27}, at(27, 9))
    go(f())
    print(r.market.leads["q1"], r.market.bookings, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"][-1])
    assert r.market.bookings or r.market.leads["q1"]["stage"] == "handed_to_owner"
