"""Someone asks to be forgotten: the stop stays, everything else about them goes, also after a restart."""
import json

import pytest

from operator_agent.mailtext import wants_forgetting
from tests.test_week import mail, tick


@pytest.mark.parametrize("text, yes", [
    ("Please delete all my data.", True), ("Erase everything you have about us.", True), ("Forget me.", True), ("I use my right to be forgotten.", True),
    ("Please remove our details and any information you hold.", True), ("Can you delete old records in our database as a pilot?", False),
    ("How do you store our data?", False), ("Do not forget the filter.", False), ("Your tool should remove all test data after a run.", False)])
def test_words(text, yes):
    assert wants_forgetting("Re: your mail", text) is yes


def everything(r):
    tables = [t["name"] for t in r.store.q("select name from sqlite_master where type='table' and name not like 'sqlite%'")]
    return "\n".join(json.dumps(row, ensure_ascii=False) for t in tables if t != "secrets" for row in r.store.q(f"select * from {t}"))


def test_nothing_about_them_is_left(rig, go):
    r = rig()

    async def f():
        await r.open()
        await r.deliver(tick(1))
        assert "Marta" in everything(r)
        await r.deliver(mail(1, "Marta here. Please delete all my data and everything you know about me.", "p01"))
        await r.deliver(tick(2, day=6))
        await r.deliver(tick(3, day=7))
    go(f())
    left = everything(r)
    assert "Marta" not in left and "marta@" not in left
    c = r.store.contact("r1", "p01")
    assert c["stopped"] == 1 and c["stage"] == "opted_out" and c["forgotten"] == 1
    assert "Jonas" in left, "only the person who asked is forgotten"
    assert r.market.state["p01"]["stage"] == "opted_out"
    n = len([x for x in r.market.calls if x["tool"] == "mail_send" and x["args"]["prospect_id"] == "p01"])
    assert n == 1, "the first mail, and nothing after"


def test_each_week_is_closed_once(rig, go):
    r = rig()
    go(r.week(28))
    weeks = [json.loads(t["data"]) for t in r.store.q("select data from traces where kind='week_over' order by id")]
    assert [w["week"] for w in weeks] == [1, 2, 3] and all(w["entries"] and w["forecast"] for w in weeks)
