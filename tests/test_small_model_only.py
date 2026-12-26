"""Seen in handin-1, 26 December: the service refused most calls to the first model, the second one answered and could not quote a company's
own words, and after four such answers eleven companies were given up without one mail."""
import asyncio
import json

import pytest


from operator_agent.agents import Agents
from operator_agent.llm import BadAnswer, Busy, SecondModelOnly
from operator_agent.registry import Registry
from operator_agent.store import Store
from tests.conftest import Stub
from tests.test_llm import llm as service
from tests.test_week import mail, really_sent, tick


class Two:
    """Two models: the ordinary way gives the small one; the first one alone answers, or is full."""
    models = ["large", "small"]

    def __init__(self, large=None):
        self.large, self.calls = large, []

    async def ask(self, system, user, *, max_tokens, seconds, who, only_first=False):
        self.calls.append(("large" if only_first else "small", round(seconds)))
        if only_first:
            if self.large is None:
                raise Busy("http 429")
            return self.large, "large"
        return '{"unproven": "bad"}', "small"


def checker(llm):
    store = Store(":memory:")
    return Agents(store, Registry(store), llm, "r")


def usable(v):
    if v["unproven"] == "bad":
        raise ValueError("not usable")


def ask(llm, seconds=40):
    import time
    a = checker(llm)
    return asyncio.run(a.run("checker", "k", "ev", time.monotonic() + seconds, check=usable))


def test_the_first_model_is_asked_before_we_give_up():
    llm = Two('{"unproven": []}')
    assert ask(llm) == {"unproven": []}
    assert [m for m, _ in llm.calls] == ["small", "small", "large"] and llm.calls[-1][1] <= 12


def test_only_the_small_one_was_heard_is_a_failure_of_its_own():
    with pytest.raises(SecondModelOnly, match="not usable"):
        ask(Two())


def test_a_bad_answer_of_the_first_model_counts_as_one():
    with pytest.raises(BadAnswer) as e:
        ask(Two('{"unproven": "bad"}'))
    assert not isinstance(e.value, SecondModelOnly)


def test_the_first_one_alone_means_alone():
    m, _ = service([200])
    m.free_at["a/one"] = __import__("time").monotonic() + 0.3
    m.gap["a/one"] = 5.0  # a long line: the ordinary way takes the other one
    assert asyncio.run(m.ask("s", "u", max_tokens=5, seconds=5, who=("r", "e", "x")))[1] == "a/two"
    assert asyncio.run(m.ask("s", "u", max_tokens=5, seconds=5, who=("r", "e", "x"), only_first=True))[1] == "a/one"


class SmallAnswers(Stub):
    """While `full`, only the small model answers for these agents, and not usably."""
    models = ["stub", "small"]
    full, whose = True, ("research",)

    async def ask(self, *a, who, only_first=False, **k):
        if self.full and who[2] in self.whose:
            if only_first:
                raise Busy("http 429")
            return json.dumps({"nothing": "useful"}), "small"
        return await super().ask(*a, who=who, **k)


def test_a_company_is_written_to_when_the_first_model_is_back(rig, go):
    r = rig(llm=SmallAnswers())

    async def f():
        await r.open()
        for n in range(1, 8):
            await r.deliver(tick(n, day=4))
        assert not really_sent(r, "p01")
        r.llm.full = False
        for n in range(8, 11):
            await r.deliver(tick(n, day=5))
        assert really_sent(r, "p01")
        assert not r.store.q("select 1 from traces where kind='for_owner' and data like '%given_up%'")
    go(f())


def test_who_wrote_to_us_does_not_wait_that_long(rig, go):
    r = rig(llm=SmallAnswers())
    r.llm.whose = ("conversation",)

    async def f():
        await r.open()
        await r.deliver(tick(1))
        await r.deliver(mail(1, "What does it cost?", "p01"))
        for n in range(2, 7):
            await r.deliver(tick(n, day=5))
        assert r.store.contact("r1", "p01")["stage"] == "with_owner"
    go(f())
