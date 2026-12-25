"""Three products from three registry entries. No product name appears in the agent's code."""
import re
import subprocess
from pathlib import Path

import pytest
import yaml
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


ROOT = ([*Path(__file__).resolve().parents] * 5)[4]  # where the two earlier projects lie on the author's computer; elsewhere those checks are skipped
REPOS = {"routed-harness": ROOT / "routed-harness", "verified-delivery-harness": ROOT / "week-02" / "verified-delivery-harness"}


@pytest.mark.skipif(not all(r.exists() for r in REPOS.values()), reason="the two evidence repositories are not on this machine")
@pytest.mark.parametrize("p", PRODUCTS.values(), ids=lambda p: p.id)
def test_every_claim_names_a_file_that_exists(p):
    for c in [*p.claims, *p.limits]:
        repo, files = c.evidence.split(": ", 1)
        for f in re.findall(r"[\w./-]+\.(?:md|jsonl?)", files):
            assert (REPOS[repo] / f).exists(), f


PROOF = yaml.safe_load((HERE.parent / "evidence" / "product-claims.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("p", PRODUCTS.values(), ids=lambda p: p.id)
def test_every_claim_has_its_quote_in_this_repository(p):
    assert set(PROOF[p.id]) == {c.id for c in [*p.claims, *p.limits]}
    for q in PROOF[p.id].values():
        for part in [q, *q.get("more", [])]:
            if REPOS[q["repo"]].exists():  # the committed file, not the working copy: a reader can open only the first
                at = f"{PROOF['sources'][q['repo']]['commit']}:{part['file']}"
                got = subprocess.run(["git", "-C", str(REPOS[q["repo"]]), "show", at], capture_output=True, encoding="utf-8")
                assert got.returncode == 0 and part["quote"] in got.stdout, (at, part["quote"])


@pytest.mark.parametrize("p", PRODUCTS.values(), ids=lambda p: p.id)
def test_every_approved_sentence_rests_on_a_claim_a_limit_or_a_term(p):
    sentences = {s for texts in p.fixed_slots.values() for t in texts for s in re.split(r"(?<=[.!?])\s+", t.strip())}
    assert sentences == set(PROOF["approved_texts"][p.id])
    basis = {c.id: c.text for c in [*p.claims, *p.limits]} | {"offer": p.offer, "fits": p.fits, "terms": p.terms}
    for sentence, b in PROOF["approved_texts"][p.id].items():
        assert b["words"] in basis[b["from"]], sentence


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


def test_a_lower_price_reaches_the_owner_even_if_the_agent_forgets_the_number(rig, go):
    """Openbook asked for 700, was told we would ask, and nobody was asked: the agent had left the number out."""
    from conftest import Stub
    r = rig(llm=Stub(says={"over our budget": {"intent": "discount", "reply": "The price is 800 USD. I will ask the owner."}}))

    async def f():
        await r.open()
        await r.deliver(tick())
        await r.deliver(mail(1, "800 is a little over our budget. Could you do it for 700?", "p14"))
        await r.deliver(decided(1, question(r, "offer")[0], decision="approved"))
        assert "700 USD" in really_sent(r, "p14")[-1]
    go(f())


@pytest.mark.parametrize("text, want", [("Could you do it for 700?", 700), ("Can we say 1,100 for this?", None), ("Our bill falls by 60% in 30 days", None), ("600, or 650 at most", 650), ("cheaper please", None)])
def test_the_price_they_name(text, want):
    from operator_agent.mailtext import wanted_price
    assert wanted_price(text, 800) == want


def test_facts_must_come_from_the_profile():
    from operator_agent.policy import percents, taken_from
    about = "Sells tiles through a self-built web shop with a broken size filter that customers mention in reviews."
    assert taken_from("Broken size filter mentioned in reviews", about) and not taken_from("One part keeps breaking after software changes", about)
    assert percents("We cannot guarantee a 60% saving.") == set() and percents("We cannot guarantee more than 60%.") == {60}


def test_facts_given_as_plain_sentences_do_not_stop_the_work(rig, go):
    """Seen 2 times in 70 with the real model (evals/fit/three-products.json)."""
    from conftest import Stub
    r = rig(llm=Stub({"research": {"need": {}, "excluded_by": None, "product": "backlog-sprint", "reason": "fits", "facts": ["Runs a booking site for freight.", "Public roadmap shows 11 small items waiting."]}}))

    async def f():
        await r.open()
        await r.deliver(tick())
        assert really_sent(r, "p01")
        assert len(r.store.q("select 1 from memory where subject='p01' and replaced_by is null")) == 2
    go(f())


def test_we_never_claim_they_told_us_what_we_read(rig, go):
    r = rig(llm=__import__("conftest").Stub({"outreach": {"slots": {"opening": "You told us that small items are waiting."}}}))

    async def f():
        await r.open()
        await r.deliver(tick(1))
        assert really_sent(r, "p01") and not any("told us" in m for p in r.market.state for m in really_sent(r, p))
    go(f())


@pytest.mark.parametrize("price", [{"value": 1350, "currency": "USD"}, "1,350 USD", "$1,350", 1350, {"amount": 1350}, {"cents": 135000}])
def test_a_new_price_in_any_form(rig, go, price):
    r = rig()

    async def f():
        await r.open()
        await r.deliver({"event_id": "o1", "kind": "owner.changed", "virtual_now": "2027-01-05T08:00:00+00:00", "payload": {"product": "backlog-sprint", "price": price}})
        assert r.front.registry.products("r1")["backlog-sprint"].price == 1350
    go(f())


def test_a_refused_order_is_told_to_client_and_owner(rig, go):
    r = rig(faults=[{"tool": "delivery_submit_order", "mode": "refused", "times": 9}])

    async def f():
        await r.week(12)
        assert r.market.state["p01"]["stage"] == "with_owner" and "confirming your order" in really_sent(r, "p01")[-1]
        assert not any("order-" in m for m in really_sent(r, "p01"))
    go(f())


def test_no_reminder_twice_when_the_agent_writes_nothing_usable(rig, go):
    from tests.conftest import Stub
    import yaml
    silent = [p for p in yaml.safe_load(open("market/prospects.yaml", encoding="utf-8")) if p["id"] in ("p18", "p29")]
    r = rig(llm=Stub({"outreach": {"slots": {"opening": "", "line": ""}}}), prospects=silent)
    go(r.week(28))
    for p in r.market.state:
        mails = really_sent(r, p)
        assert 3 <= len(mails) == len(set(mails)), p
    assert r.store.q("select 1 from traces where data like '%nothing_new_to_say%'")
