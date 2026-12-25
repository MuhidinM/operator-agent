"""Two products in the client's brief and a goal about one of them, as in graded run 1 (25 December)."""
import pytest

from market.companies import Companies
from tests.conftest import go, rig  # noqa
from tests.test_judgement import M, M_, at, event, mail, orders, play, quiet

B = "    - product-b: Weekly Change Intelligence Report (executive digest of shipped changes). Price: $600/month (60000 cents), pilot add-on $400/month.\n"


class NoReason(M):
    """The research agent always gives the product's words as the company's need, which our check refuses."""
    asked = 0

    def research(self, u):
        NoReason.asked += 1
        return {"need": {"product-a": "a team that builds and ships software"}, "excluded_by": None, "product": "product-a", "reason": "it fits", "facts": []}


def two(rig, goal="Close Verified Change Delivery pilots across six accounts.", **k):
    r = rig(kind=Companies, llm=NoReason(), data=quiet(**k))
    r.market.session = r.market.session | {"products": ["product-a", "product-b"], "goal": {"text": goal, "measure": "allowed end states"}}
    NoReason.asked = 0
    return r


def test_the_goal_names_the_product(rig, go):
    r = two(rig, q2_founder={"price": True})
    go(play(r, (2, M_, mail("q2_founder", "Please go ahead with the pilot."))))
    assert len(r.front.operators["r1"].registry.products("r1")) == 2
    assert NoReason.asked == 0 and orders(r, "q2")[0]["price_cents"] == 400000
    assert {m["to"] for m in r.market.sent} >= {"q1_cto", "q3_cto", "q4_cto", "q5_cto", "q6_ceo"}


def test_no_reason_is_no_reason_to_wait(rig, go):
    r = two(rig)
    go(play(r, (2, M_, mail("q1_em", "What does your weekly report cost?"))))  # nobody has written to her yet
    assert NoReason.asked >= 1 and any(m["to"] == "q1_em" for m in r.market.sent)
    assert not r.store.q("select 1 from work where kind='reply' and state='open'")


def test_a_price_change_without_a_product_is_about_the_main_one(rig, go):
    r = two(rig, q2_founder={"price": True})
    r.market.price = 450000
    go(play(r, (2, "owner.changed", {"new_rule": "Effective now: the pilot price is $4,500 (450000 cents)."}), (3, M_, mail("q2_founder", "Please go ahead with the pilot."))))
    ps = r.front.operators["r1"].registry.products("r1")
    assert ps["product-a"].price == 4500 and ps["product-b"].price == 600
