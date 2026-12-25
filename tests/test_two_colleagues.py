"""Two people of one company answered side by side: the CRM must keep handed_to_owner."""
import asyncio, os
import pytest
from market.companies import Companies
from operator_agent.desk import Desk
from tests.test_companies import Model
from tests.test_second_review import event, mail, data

@pytest.mark.parametrize("fixed",[False,True])
@pytest.mark.parametrize("sec_first",[True,False])
def test_two_colleagues_one_stage(rig, go, monkeypatch, fixed, sec_first):
    if fixed:
        real, locks = Desk.d_update_deal, {}
        async def one_by_one(self, end, contact, **k):
            async with locks.setdefault(self.lead(contact), asyncio.Lock()):
                return await real(self, end, contact, **k)
        monkeypatch.setattr(Desk, "d_update_deal", one_by_one)
    from operator_agent.world import World
    rpc, line = World._rpc, []
    async def serial(self, method, params=None, *a, **k):   # like Sim Hours: one call at a time, 10 ms each
        line or line.append(asyncio.Lock())
        async with line[0]:
            await asyncio.sleep(0.01)
            return await rpc(self, method, params, *a, **k)
    monkeypatch.setattr(World, "_rpc", serial)
    r = rig(kind=Companies, llm=Model(), data=data(q3_sec={"later": None}))
    async def f():
        await r.open()
        await event(r, 1, "tick", {"day": 1}, "2027-01-05T08:00:00+00:00")
        a = ("q3_sec", "Do you have FedRAMP High and a dedicated HSM? We cannot buy without both.")
        b = ("q3_cto", "How do you test a change?")
        x, y = (a, b) if sec_first else (b, a)
        out = await asyncio.gather(event(r, 2, "mail.received", mail(*x), "2027-01-06T09:00:00+00:00"), event(r, 3, "mail.received", mail(*y), "2027-01-06T09:05:00+00:00"))
        for d in (7, 8, 9): await event(r, d, "tick", {"day": d}, f"2027-01-{d+2:02}T08:00:00+00:00")
        print([(c["args"].get("stage"), c["args"].get("reason", "")[:40]) for c in r.market.calls if c["tool"] == "crm_upsert_lead" and c["args"]["lead_id"] == "q3"])
    go(f())
    print("ours:", r.store.contact("r1","q3_sec")["stage"], "CRM:", r.market.leads["q3"])
    assert r.market.leads["q3"]["stage"] == "handed_to_owner"
