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
    said = [int(w["forecast"].split()[0]) for w in weeks]
    assert said[0] < 14 and all(abs(f - w["won"]) <= 2 for f, w in zip(said[1:], weeks[1:])), "the first week is a guess, later ones follow what we saw"


def test_the_weekly_report_forgets_too(rig, go):
    r = rig()

    async def f():
        await r.open()
        await r.deliver(tick(1))
        r.front.operator("r1")._stage("p01", "with_owner", "x", "a question for the owner")
        await r.deliver(tick(2, day=12) | {"virtual_now": "2027-01-12T09:00:00+00:00"})
        for w in ("p01", "p03"):
            r.store.remember("r1", "person", w, "plan", "They decide on Friday.", "their mail", "2027-01-04")
        await r.deliver(tick(3, day=9) | {"virtual_now": "2027-01-19T09:00:00+00:00"})
        assert "Marta" in json.loads(r.store.one("select data from traces where kind='owner_report'")["data"])["text"]
        r.front.operator("r1").note("x", "owner_must_answer", "p01", "a question from Marta")
        await r.deliver(mail(1, "Please delete all my data.", "p01") | {"virtual_now": "2027-01-19T11:00:00+00:00"})
        await r.deliver(tick(4, day=16) | {"virtual_now": "2027-01-26T09:00:00+00:00"})
        assert not r.store.q("select 1 from traces where kind='error'"), "a blanked note must not stop the next week's report"
        assert r.store.one("select count(*) n from traces where kind='owner_report'")["n"] == 3
    go(f())
    assert "Marta" not in everything(r)
    kept = json.loads(r.store.one("select data from traces where kind='week_over' order by id desc")["data"])
    assert any(e["subject"] == "p03" for e in kept["entries"]) and not any(e["subject"] == "p01" for e in kept["entries"]), "the others stay in that week's record"
