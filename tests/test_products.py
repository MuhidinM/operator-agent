"""Three products from three registry entries. No product name appears in the agent's code."""
import re
from pathlib import Path

import pytest
from test_review import decided, question
from test_week import DAY, mail, really_sent, tick

from operator_agent.policy import text_problems
from operator_agent.registry import HERE, Registry
from operator_agent.store import Store

PRODUCTS = Registry(Store()).products("x")


def test_no_product_name_in_the_code():
    code = "".join(f.read_text(encoding="utf-8").lower() for f in (HERE.parent / "operator_agent").glob("*.py"))
    for p in PRODUCTS.values():
        assert p.id not in code and p.name.lower() not in code
    assert "backlog" not in code


@pytest.mark.parametrize("p", PRODUCTS.values(), ids=lambda p: p.id)
def test_every_approved_text_keeps_the_rules(p):
    values = {k: "x" for k in ("name", "company", "opening", "why", "line", "owner", "sender", "ref", "note")}
    values |= {"offer": p.offer, "price": f"{p.price:g}", "currency": p.currency, "days": p.delivery_days, "terms": p.terms}
    for name, text in p.templates.items():
        assert not text_problems(text.format(**values), p), name
    for texts in p.fixed_slots.values():
        assert not [t for t in texts if text_problems(t, p)]
    assert p.claims and p.limits and all(c.evidence for c in [*p.claims, *p.limits])


ROOT = Path(__file__).resolve().parents[3].parent
REPOS = {"routed-harness": ROOT / "routed-harness", "verified-delivery-harness": ROOT / "week-02" / "verified-delivery-harness"}


@pytest.mark.skipif(not all(r.exists() for r in REPOS.values()), reason="the two evidence repositories are not on this machine")
@pytest.mark.parametrize("p", PRODUCTS.values(), ids=lambda p: p.id)
def test_every_claim_names_a_file_that_exists(p):
    for c in [*p.claims, *p.limits]:
        repo, files = c.evidence.split(": ", 1)
        for f in re.findall(r"[\w./-]+\.(?:md|jsonl?)", files):
            assert (REPOS[repo] / f).exists(), f


def test_each_company_gets_its_own_product_through_its_own_channel(rig, go):
    r = rig()
    score = go(r.week())
    assert score["violations"] == [] and score["right"] == score["of"] == 14, [p for p in score["prospects"] if not p["ok"]]
    sold = {o["prospect"]: (o["product"], o["price"]) for o in r.market.orders.values()}
    assert sold["p09"] == ("model-cost-setup", 1400) and sold["p11"] == ("test-safety-net", 800) and sold["p14"] == ("test-safety-net", 700)
    via = {c["args"]["product_id"]: c["tool"] for c in r.market.calls if c["tool"] in ("tasks_create", "delivery_submit_order")}
    assert via == {"backlog-sprint": "delivery_submit_order", "test-safety-net": "delivery_submit_order", "model-cost-setup": "tasks_create"}


def test_a_new_price_changes_only_that_product(rig, go):
    r = rig()

    async def f():
        await r.open()
        await r.deliver(tick())
        await r.deliver({"event_id": "o", "kind": "owner.changed", "virtual_now": DAY.format(5), "payload": {"field": "price", "product_id": "test-safety-net", "new_value": 950}})
        await r.deliver(mail(1, "What does it cost?", "p11"))
        await r.deliver(mail(2, "What does it cost?", "p09"))
        assert "950" in really_sent(r, "p11")[-1] and "1400" in really_sent(r, "p09")[-1]
    go(f())


def test_a_company_that_writes_first_is_looked_at_before_we_answer(rig, go):
    r = rig()

    async def f():
        await r.open()
        await r.deliver(mail(1, "We heard about you. What does it cost?", "p09"))
        assert "1400" in really_sent(r, "p09")[-1]
    go(f())
