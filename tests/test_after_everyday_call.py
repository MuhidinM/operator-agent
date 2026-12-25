"""After week "everyday" (26 December): what counts as the plain price sentence, and what we say once a booked call is over."""
import json

import pytest

from market.companies import Companies
from operator_agent.mailtext import wants_new_call
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, quiet

ASK = "Could we have a short call?"


@pytest.mark.parametrize("draft, found, goes", [
    ("The pilot price is $18,000.", "$18,000", False), ("A full year costs $18,000.", "$18,000", False), ("The full quarterly plan is $4,000.", "quarterly plan", False),
    ("The pilot price is $4,000 a month.", "The pilot price is $4,000", False), ("The pilot price is $4,000, travel included.", "The pilot price is $4,000", False),
    ("The price for 2 is $4,000 in total.", "The price for 2 is $4,000 in total.", False), ("The price for 2 is $4,000.", "The price for 2 is $4,000.", False), ("The price of one change is $4,000.", "$4,000", False),
    ("The pilot price is $4,000.", "The pilot price is $4,000.", True), ("The pilot price is $4,000.", "$4,000", True), ("Hello Ines, the pilot price is $4,000. We verify every change.", "The pilot price is $4,000", True),
    ("The pilot costs 4,000 USD in total.", "The pilot costs 4,000 USD in total.", True), ("Verified Change Delivery costs $4,000.", "costs $4,000", True), ("Full quarterly plan: $18,000.", "Full quarterly plan: $18,000.", True)])
def test_only_the_plain_price_needs_no_proof(rig, go, draft, found, goes):
    class C(M):
        def checker(self, u): return {"unproven": [found]}
    r = rig(kind=Companies, llm=C([("cost", "question", draft)]), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(1))
        await event(r, 2, M_, mail("q1_cto", "What does it cost?"), at(2))
    go(f())
    last = [m["text"] for m in r.market.sent if m["to"] == "q1_cto"][-1]
    assert (draft.removeprefix("Hello Ines, ") in last) == goes and ("What I can say for certain" in last) != goes, last


def talk(rig, go, *mails):
    """A call is booked on 5 January at 09:00 for 10:00; then these mails (day, hour, text). Returns our later mails and what the owner is told."""
    r = rig(kind=Companies, llm=M([("night", "question", "Every change is checked."), ("check", "question", "Every change is checked."), ("cost", "question", "The pilot price is $4,000."), ("call", "meeting", "Gladly."), ("meeting", "meeting", "Gladly.")]), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(0))
        for n, (day, hour, text) in enumerate([(1, 9, ASK), *mails], 2):
            await event(r, n, M_, mail("q1_cto", text), at(day, hour))
    go(f())
    ours = [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
    first = next(i for i, t in enumerate(ours) if "is booked for Tuesday 5 January at 10:00" in t)
    return ours[first + 1:], [json.loads(w["data"])["text"] for w in r.front.store.q("select data from work where kind='tell' and key like 'tell/slot/%' order by rowid")], r


@pytest.mark.parametrize("text, answer", [
    ("We have two engineers on call at night. Does the pilot cover changes made at night?", "Every change is checked."), ("It was good to have the call with Imani last week. How do you check a change?", "Every change is checked."),
    ("I did join the call last week, thank you. Do you check every change?", "Every change is checked."), ("We have a call with our board next week. What does the pilot cost?", "The pilot price is $4,000.")])
def test_a_call_only_mentioned(rig, go, text, answer):
    ours, told, _ = talk(rig, go, (11, 9, text))
    assert len(ours) == 1 and answer in ours[0] and "Imani" not in ours[0] and not told, (ours, told)


@pytest.mark.parametrize("text, wish", [("I missed our call, sorry. Could we have a short call on Wednesday 20 January at 14:30 instead?", "Wednesday 20 January at 14:30"), ("Could we have a short call on Wednesday 20 January at 10:00?", "Wednesday 20 January at 10:00"),
                                        ("Can we set up a meeting?", ""), ("How do you check a change? Let's have another call.", "")])
def test_a_new_call_with_their_wish(rig, go, text, wish):
    ours, told, r = talk(rig, go, (11, 9, text))
    assert "Tuesday 5 January at 10:00" in ours[-1] and "that time has passed" in ours[-1] and wish in ours[-1], ours
    assert len(told) == 1 and "has passed" in told[0] and wish in told[0] and "is booked" not in told[0], told
    assert len(r.market.bookings) == 1


@pytest.mark.parametrize("day, hour, over", [(1, 9, False), (1, 15, True), (2, 7, True), (3, 7, True)])
def test_over_by_date_and_hour(rig, go, day, hour, over):
    ours, told, _ = talk(rig, go, (day, hour, ASK))
    assert "Tuesday 5 January at 10:00" in ours[-1] if ours else not over, ours
    assert bool(told) == over and any("has passed" in t for t in ours) == over, (ours, told)


def test_no_call_in_the_past_before_eight(rig, go):
    r = rig(kind=Companies, llm=M([("call", "meeting", "Gladly.")]), data=quiet())
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, at(0))
        await event(r, 2, M_, mail("q1_cto", ASK), at(2, 7))
    go(f())
    assert [b["slot"] for b in r.market.bookings.values()] == ["m-d3-1000"]
    assert "Wednesday 6 January at 10:00" in [m["text"] for m in r.market.sent if m["to"] == "q1_cto"][-1]


def test_the_long_text_only_once(rig, go):
    ours, told, _ = talk(rig, go, (11, 9, ASK), (12, 9, ASK), (14, 9, "Could we have a call on Wednesday 20 January?"))
    assert [("has passed" in t, "reminded" in t) for t in ours] == [(True, False), (False, True), (False, True)], ours
    assert "Wednesday 20 January" in ours[-1] and "Wednesday 20 January" in told[-1], (ours, told)


def test_a_new_time_is_settled(rig, go):
    ours, told, _ = talk(rig, go, (11, 9, ASK), (12, 9, "Imani has written to me and we will have our call on Friday. Do you check every change?"))
    assert "Every change is checked." in ours[-1] and "Imani" not in ours[-1] and len(told) == 1, (ours, told)


@pytest.mark.parametrize("text, yes", [
    (ASK, True), ("Can we set up a meeting?", True), ("Is a quick chat possible?", True), ("Do you have time for a meeting on Thursday?", True), ("I'd like to schedule a new meeting.", True), ("Please book a call for Friday.", True),
    ("I am free for a call tomorrow.", True), ("How about a call next week?", True), ("A call next week would be good.", True), ("We need to have another call.", True), ("Can we reschedule our call?", True), ("Could we have a call with our CTO and you?", True), ("Can we hop on call tomorrow?", True), ("When is our call?", True),
    ("Could we talk next week?", True), ("Can we cover our engineers on call?", False), ("It was good to have the call.", False), ("I did join the call last week.", False), ("We have a call with our board next week.", False), ("Do you record the call?", False),
    ("Can you send me the paper before our call with our board?", False), ("We would like to thank you for the call last week.", False), ("We do not want a call. What does it cost?", False), ("We will have our call on Friday.", False)])
def test_wants_new_call(text, yes):
    assert wants_new_call(text) == yes
