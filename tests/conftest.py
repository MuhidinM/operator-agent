import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
import yaml

from market.market import Market
from market.server import play, transport
from operator_agent.registry import Registry
from operator_agent.server import Front
from operator_agent.store import Store

import operator_agent.actions

operator_agent.actions.RETRIES = (0.001, 0.001, 0.001)  # the waits themselves are not what we test


class Killed(BaseException):
    """The program dies here. Not an Exception, so no handler in our code can save it."""


class Stub:
    """A stand-in for the model with fixed answers, so a failing test is a fault in our code."""
    models = ["stub"]

    def __init__(self, override=None, says=None):
        self.override, self.says, self.asked = override or {}, says or {}, []  # says: words in a mail -> how the model reads it

    async def ask(self, system, user, *, max_tokens, seconds, who):
        agent = who[2]
        self.asked.append((agent, user))
        v = self.override.get(agent)
        v = v(user) if callable(v) else v
        return json.dumps(v if v is not None else getattr(self, agent)(user)), "stub"

    def lead(self, u):
        return {"chosen": re.findall(r"^- (\w+):", u, re.M), "why": "list order"}

    def research(self, u):
        c = u.split("## company")[1]
        fit = None if re.search("regulated|no software of its own", c) else "model-cost-setup" if "AI models" in c or "AI model calls" in c else "test-safety-net" if "broke after" in c or "after an update" in c else "backlog-sprint"
        return {"need": {}, "excluded_by": None if fit else re.search("regulated|no software of its own", c).group(0), "product": fit, "reason": "public facts", "facts": [{"key": "backlog", "text": "small items waiting"}]}

    def outreach(self, u):
        names = json.loads(re.search(r"\{.*?\}", u.split("## task")[1], re.S).group(0))
        return {"slots": {n: f"About your backlog ({n}, {chr(97 + len(self.asked) // 26)}{chr(97 + len(self.asked) % 26)})." for n in names}}

    def checker(self, u):
        return {"unproven": []}

    def second_look(self, u):  # by default it changes nothing: the word rules are tested on their own
        return {"sentences": [], "open": "(stub)", "orders": "no"}

    def has_come(self, u):  # by default nothing has been shown to have come
        return {"sentences": []}

    def all_come(self, u):
        return {"waits": [], "missing": "not shown"}

    def pilot(self, u):
        return {"request_text": "Build the item they named.", "open_questions": []}

    def intake(self, u):
        return {"changes": [], "other": ["not understood"]}

    def conversation(self, u):
        mail = re.findall(r'<mail from="PROSPECT[^>]*>\n(.*?)\n</mail>', u, re.S)[-1].lower()
        days = re.search(r"Delivery: (\d+)", u).group(1)
        price = re.search(r"Price: (\d+)", u).group(1)
        for words, answer in self.says.items():
            if words in mail:
                return {"claims": [], "wanted_price": None, "item": None, "ask_owner": None, "facts": [], "promises": [], "reply": ""} | answer
        base = {"claims": ["C1", "L1"], "wanted_price": None, "item": None, "ask_owner": None, "facts": [], "promises": []}
        if re.search("go ahead|let us start", mail):
            return base | {"intent": "accept", "reply": "", "item": "one item"}
        if "does not apply" in mail or "no thanks" in mail:
            return base | {"intent": "not_interested", "reply": ""}
        if "guarantee" in mail:
            return base | {"intent": "impossible", "reply": "We cannot promise a fixed saving."}
        if less := re.search(r"(?:for|do) (900|1100|700)\b", mail):
            return base | {"intent": "discount", "wanted_price": int(less.group(1)), "reply": f"The price is {price} USD and fixed. I will ask the owner about less."}
        if "tomorrow" in mail:
            return base | {"intent": "impossible", "reply": f"That is not possible. We build one item in {days} working days."}
        return base | {"intent": "question", "reply": f"One item, for example the size filter, for {price} USD in {days} working days. {' '.join(re.findall(r"- (?:C1|L1): (.*)", u))}"}


FIRST = yaml.safe_load((Path(__file__).resolve().parent.parent / "market/prospects.yaml").read_text(encoding="utf-8"))[:14]


class Rig:
    """Our market and our agent, wired together in one process. restart() throws the agent away and builds it again from its file."""

    def __init__(self, path, llm=None, kind=Market, **market):
        if issubclass(kind, Market) and "prospects" not in market:
            market["prospects"] = FIRST  # the stand-in model knows the first 14; all 32 are for real models (scripts/run_market.py)
        self.path, self.market, self.llm = path, kind(**market), llm or Stub()
        self.kill_at = None
        self.restarts = 0
        self.start()

    def hook(self, point, key):
        if self.kill_at and self.kill_at[0] == point and self.kill_at[1] in key:
            self.kill_at = None
            raise Killed(point)

    def start(self):
        self.store = Store(self.path, safe=False)
        self.front = Front(self.store, Registry(self.store), self.llm, transport(self.market, "t"), self.hook)

    async def open(self):
        return await self.front.call("start_session", {"run_id": "r1", "client_name": "Selam", "brief": "Sell pilots", "goal": {"text": "Win pilots", "measure": "orders"},
                                                       "world": {"mcp_url": "http://market/mcp", "operator_token": "t"}, "virtual_now": "2027-01-04T08:00:00+00:00"} | getattr(self.market, "session", {}))

    async def deliver(self, e):
        for _ in range(3):
            try:
                return await self.front.call("deliver", e)
            except Killed:
                self.restarts += 1
                self.store.db.close()
                self.start()  # Sim Hours sends the same event again
        raise AssertionError("kept dying")

    async def week(self, days=28):
        await self.open()
        await play(self.market, self.deliver, days)
        return self.market.score()


@pytest.fixture
def rig(tmp_path):
    return lambda **k: Rig(tmp_path / "agent.db", **k)


@pytest.fixture
def go():
    return lambda c: asyncio.run(asyncio.wait_for(c, 60))
