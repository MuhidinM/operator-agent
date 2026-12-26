"""Runs one agent: context in, checked JSON out. The answer is saved before anything is done with it, so a restart uses the same answer."""
from __future__ import annotations

import json
import os
import time

from .context import Context
from .llm import BadAnswer, ModelError, SecondModelOnly, find_json


class Agents:
    def __init__(self, store, registry, llm, run_id):
        self.store, self.registry, self.llm, self.run_id = store, registry, llm, run_id
        self.solo = os.environ.get("AGENT_SOLO") == "1"  # both only for measuring what a split buys (RESULTS.md)
        self.off = set(filter(None, os.environ.get("AGENT_OFF", "").split(",")))
        self.context = Context(store, registry, run_id)

    def _everything(self, agent):
        """For the comparison only: one agent that gets every part any of ours gets, with the largest budget of each."""
        parts = {}
        for s in self.registry.agents.values():
            for p in s.context:
                parts[p["part"]] = max(parts.get(p["part"], 0), p["max_tokens"])
        for p in self.registry.agents[agent].context:  # what this step gives directly comes last, as it does for the team
            parts[p["part"]] = parts.pop(p["part"])
        return [{"part": k, "max_tokens": v} for k, v in parts.items()]

    def _all_jobs(self, agent):
        jobs = "\n\n".join(f"### {s.job}\n{s.instructions}" for s in self.registry.agents.values() if s.id != "checker")
        return f"You are the only sales agent and do all of these jobs:\n\n{jobs}\n\nThe job to do now: {self.registry.agents[agent].job}."

    def saved(self, key) -> dict | None:
        r = self.store.one("select body from proposals where run_id=? and key=?", self.run_id, key)
        return json.loads(r["body"]) if r else None

    async def run(self, agent, key, event_id, end, *, contact=None, product=None, check=None, redo="", **given) -> dict:
        """check(answer) raises ValueError when the answer cannot be used; the agent then gets one more try with the reason.
        If only a stand-in answered both times, the first model is asked too, for at most 12 s; when it is full, the error says so."""
        if (v := self.saved(key)) is not None:
            return v
        spec = self.registry.agents[agent]
        if agent == "checker" and (self.solo or "checker" in self.off):  # one agent does not check itself: that second look is what the split buys
            return {"unproven": []}
        if agent in self.off:
            raise BadAnswer(f"{agent} is switched off")
        ctx, sizes = self.context.build(agent, contact, product, spec=self._everything(agent) if self.solo else None, **given)
        seen = self.context.seen
        system = f"{self._all_jobs(agent) if self.solo else spec.instructions}\nAnswer with one JSON object and nothing else. Its fields:\n{json.dumps(spec.output)}"
        note, last, first, heard = redo, "", (getattr(self.llm, "models", None) or [""])[0], set()
        for attempt in (1, 2, 3):
            left, alone = end - time.monotonic(), {}
            if attempt == 3:
                if first in heard:
                    break
                left, alone = min(left, 12), {"only_first": True}
            try:
                text, model = await self.llm.ask(system, ctx + (f"\n\n## correction\n{note}" if note else ""), max_tokens=spec.max_tokens_out,
                                                 seconds=left, who=(self.run_id, event_id, agent), **alone)
            except ModelError:
                if alone:
                    break
                raise
            heard.add(model)
            try:
                v = find_json(text)
                missing = [f for f in spec.output if f not in v]
                if missing:
                    raise ValueError(f"missing fields {missing}")
                if check:
                    check(v)
                with self.store.tx():
                    self.store.x("insert or ignore into proposals(run_id,key,agent,body) values(?,?,?,?)", self.run_id, key, agent, json.dumps(v, ensure_ascii=False))
                    self.store.trace(self.run_id, event_id, "agent", agent=agent, contact=contact, model=model, attempt=attempt, context_tokens=sizes, **seen, answer=v)
                return v
            except ValueError as e:
                last = str(e)
                note = f"Your last answer could not be used: {last}. Answer again, corrected."
                self.store.trace(self.run_id, event_id, "agent_retry", agent=agent, contact=contact, model=model, why=last, answer=text[:1500])
        raise (BadAnswer if first in heard else SecondModelOnly)(f"{agent}: {last}")
