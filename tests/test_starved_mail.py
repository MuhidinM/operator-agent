"""Four events that each got only a few seconds of the turn: the mail is given up and the customer handed over."""
from market.companies import Companies
from operator_agent.llm import ModelError
from tests.test_companies import Model
from tests.test_second_review import event, mail, data
class Needs4s(Model):
    async def ask(self, system, user, *, seconds, **k):
        if seconds < 4: raise ModelError("out of time; ")     # what LLM.ask raises
        return await super().ask(system, user, seconds=seconds, **k)
def test_starved_mail(rig, go):
    r = rig(kind=Companies, llm=Needs4s(), data=data(q6_ceo={"later": None}))
    async def f():
        await r.open(); await event(r, 1, "tick", {"day": 1}, "2027-01-05T08:00:00+00:00")
        await r.front.call("deliver", {"event_id": "e2", "kind": "mail.received", "virtual_now": "2027-01-06T08:00:00+00:00", "payload": mail("q6_ceo", "Please order the pilot for week-3.")}, 3)
        for i in (3, 4, 5): await r.front.call("deliver", {"event_id": f"e{i}", "kind": "chat.message", "virtual_now": "2027-01-06T08:0%d:00+00:00" % i, "payload": {"from_person": "owner_ops", "text": "hi"}}, 3)
        for d in (7, 8, 9): await event(r, d, "tick", {"day": d}, f"2027-01-{d+2:02}T08:00:00+00:00")   # plenty of time now
    go(f())
    print(r.market.leads["q6"], list(r.market.orders))
    assert r.market.orders
