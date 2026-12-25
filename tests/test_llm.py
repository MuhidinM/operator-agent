"""The model service is full: wait and ask again, never give a client up for it."""
import asyncio
import time

import httpx
import pytest

from operator_agent.llm import LLM, Busy
from operator_agent.store import Store
from tests.conftest import Stub
from tests.test_week import mail, really_sent, tick


def llm(answers, **k):
    """answers: status codes in order; the last one repeats."""
    seen = []

    def handle(req):
        code = answers[min(len(seen), len(answers) - 1)]
        seen.append(code)
        return httpx.Response(code, headers=k.get("headers", {}), json={"choices": [{"message": {"content": "{}"}}], "usage": {}})
    m = LLM(Store(), key="k", base="http://m", models=["a/one", "a/two"], first_wait=0.02)
    m.http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return m, seen


def test_it_waits_and_then_gets_an_answer():
    m, seen = llm([429] * 7 + [200])
    assert asyncio.run(m.ask("s", "u", max_tokens=5, seconds=20, who=("r", "e", "x")))[0] == "{}"
    assert len(seen) == 8


def test_it_says_busy_when_the_time_is_up():
    m, seen = llm([429])
    t = time.monotonic()
    with pytest.raises(Busy):
        asyncio.run(m.ask("s", "u", max_tokens=5, seconds=1.0, who=("r", "e", "x")))
    assert time.monotonic() - t < 2 and len(seen) < 30, "each wait is longer than the last"


def test_nobody_is_handed_over_because_the_service_is_full(rig, go):
    class Full(Stub):
        full = 0

        async def ask(self, *a, who, **k):
            if who[2] == "conversation" and self.full:
                self.full -= 1
                raise Busy("http 429")
            return await super().ask(*a, who=who, **k)
    r = rig(llm=Full())

    async def f():
        await r.open()
        await r.deliver(tick(1))
        r.llm.full = 6
        await r.deliver(mail(1, "What does it cost?", "p01"))
        for n in range(2, 10):
            await r.deliver(tick(n, day=5))
        assert r.store.contact("r1", "p01")["stage"] == "talking" and len(really_sent(r, "p01")) == 2
    go(f())
