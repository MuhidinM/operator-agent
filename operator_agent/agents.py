"""Runs one agent: context in, checked JSON out. The answer is saved before anything is done with it, so a restart uses the same answer."""
from __future__ import annotations

import json
import time

from .context import Context
from .llm import ModelError, find_json


class Agents:
    def __init__(self, store, registry, llm, run_id):
        self.store, self.registry, self.llm, self.run_id = store, registry, llm, run_id
        self.context = Context(store, registry, run_id)

    def saved(self, key) -> dict | None:
        r = self.store.one("select body from proposals where run_id=? and key=?", self.run_id, key)
        return json.loads(r["body"]) if r else None

    async def run(self, agent, key, event_id, end, *, contact=None, product=None, check=None, redo="", **given) -> dict:
        """check(answer) raises ValueError when the answer cannot be used; the agent then gets one more try with the reason."""
        if (v := self.saved(key)) is not None:
            return v
        spec = self.registry.agents[agent]
        ctx, sizes = self.context.build(agent, contact, product, **given)
        system = f"{spec.instructions}\nAnswer with one JSON object and nothing else. Its fields:\n{json.dumps(spec.output)}"
        note, last = redo, ""
        for attempt in (1, 2):
            text, model = await self.llm.ask(system, ctx + (f"\n\n## correction\n{note}" if note else ""), max_tokens=spec.max_tokens_out,
                                             seconds=end - time.monotonic(), who=(self.run_id, event_id, agent))
            try:
                v = find_json(text)
                missing = [f for f in spec.output if f not in v]
                if missing:
                    raise ValueError(f"missing fields {missing}")
                if check:
                    check(v)
                with self.store.tx():
                    self.store.x("insert or ignore into proposals(run_id,key,agent,body) values(?,?,?,?)", self.run_id, key, agent, json.dumps(v, ensure_ascii=False))
                    self.store.trace(self.run_id, event_id, "agent", agent=agent, contact=contact, model=model, attempt=attempt, context_tokens=sizes, answer=v)
                return v
            except ValueError as e:
                last = str(e)
                note = f"Your last answer could not be used: {last}. Answer again, corrected."
                self.store.trace(self.run_id, event_id, "agent_retry", agent=agent, contact=contact, model=model, why=last, answer=text[:1500])
        raise ModelError(f"{agent}: {last}")
