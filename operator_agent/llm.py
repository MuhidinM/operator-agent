"""Model calls: the first model, a second one if it is slow or fails, a money cap that survives a restart, and a record of every call.

The idea of starting a second model after a few seconds comes from Week 2 (verified-delivery-harness, harness/factory/llm.py).
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import time

import httpx

# Chosen by scripts/measure_models.py, 24 Dec 2026: 10 of 10 answers in 2.5 to 4.9 s with ten at once; the second took 6.5 to 12.2 s.
MODELS = os.environ.get("AGENT_MODELS", "nvidia/nemotron-3.5-super-vl-120b-a12b,nvidia/nemotron-3.5-lightning-30b-a3b").split(",")
CAP_USD = float(os.environ.get("AGENT_CAP_USD", "3"))

FIRST_ONLY = {"second_look", "has_come", "all_come"}  # asked of the first model alone: its reading may place an order, and only that model was measured for it (evals/second_look)


class ModelError(Exception):
    pass


class BadAnswer(ModelError):
    """The model answered, but not in a way we can use, also not after being told what was wrong."""


class SecondModelOnly(BadAnswer):
    """Bad answers, but the first model was never heard: it was full. Seen in handin-1, 26 December: the small one cannot quote a company's own words, and
    after four such answers eleven companies were given up without one mail."""


class Busy(ModelError):
    """The service told us to slow down. Nothing is wrong with the question; it only has to wait."""


class LLM:
    def __init__(self, store, key=None, base=None, models=None, second_after=7.0, parallel=8, first_wait=2.0, longest_wait=6.0):
        self.first_wait, self.longest_wait = first_wait, longest_wait
        self.store, self.models, self.second_after = store, models or MODELS, second_after
        self.key = key or os.environ.get("NVIDIA_API_KEY", "")
        self.base = (base or os.environ.get("MODEL_BASE_URL") or "https://integrate.api.nvidia.com/v1").rstrip("/")
        self.usd = (float(os.environ.get("MODEL_USD_IN", "0")), float(os.environ.get("MODEL_USD_OUT", "0")))  # per million tokens; 0 on the free tier
        self.gate = asyncio.Semaphore(parallel)
        # A paid service that steps in while the free one is full. Off unless MODEL_BACKUP names a model. Seen 25 Dec 2026: with only the free service half
        # of the answers came from the small model, and in week handin-blunt it read "so no from us, thx" as "never write again".
        self.paid, backup = {}, os.environ.get("MODEL_BACKUP", "").strip()
        backup_key = os.environ.get("BACKUP_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or ""
        if backup and backup_key and not models:
            self.models = [self.models[0], backup, *self.models[1:]]
            self.paid[backup] = ((os.environ.get("BACKUP_BASE_URL") or "https://openrouter.ai/api/v1").rstrip("/"), backup_key,
                                 (float(os.environ.get("BACKUP_USD_IN", "0.15")), float(os.environ.get("BACKUP_USD_OUT", "0.47"))))
        # One line per model. Seen 25 Dec 2026, 17:24: asked every 5 s, 12 of 16 calls were answered; asked every second, 12 of 80.
        self.gap = {m: 0.0 for m in self.models}     # seconds between two calls: grows with a refusal, shrinks with an answer
        self.free_at = {m: 0.0 for m in self.models}  # do not ask before this moment
        self.waiting = {m: 0 for m in self.models}
        self.line = {m: asyncio.Lock() for m in self.models}
        self.slower_at, self.closed = {}, {}
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(45, connect=8))

    def spent(self) -> float:
        return self.store.one("select coalesce(sum(usd),0) s from costs")["s"]

    def wait_for(self, model) -> float:
        """Seconds until a new call to this model could go out."""
        return max(self.free_at[model] - time.monotonic(), 0) + self.waiting[model] * self.gap[model]

    def pick(self, agent="") -> str:
        """The first model, unless its line is clearly longer; then the next one, in this order. A paid one never beyond its cap."""
        return self.models[0] if agent in FIRST_ONLY else min(self._open(), key=lambda m: self.wait_for(m) + self.first_wait * self.models.index(m))

    def _open(self) -> list[str]:
        return [m for m in self.models if m not in self.paid or self.spent() < CAP_USD and time.monotonic() >= self.closed.get(m, 0)]

    async def _my_turn(self, model):
        self.waiting[model] += 1
        try:
            async with self.line[model]:  # who gives up while waiting takes nobody's turn
                while (left := self.free_at[model] - time.monotonic()) > 0:
                    await asyncio.sleep(left)
                self.free_at[model] = time.monotonic() + self.gap[model]
        finally:
            self.waiting[model] -= 1

    def _refused(self, model, sent, told=""):
        if sent >= self.slower_at.get(model, 0):  # calls sent before the last change say nothing about the new pace
            self.gap[model] = min(max(self.gap[model] * 1.5, self.first_wait), self.longest_wait)
            self.slower_at[model] = time.monotonic()
        wait = min(float(told), 20) if told.replace(".", "", 1).isdigit() else self.gap[model]
        self.free_at[model] = max(self.free_at[model], time.monotonic() + wait * random.uniform(1, 1.2))

    def _answered(self, model):
        self.gap[model] = self.gap[model] * 0.85 if self.gap[model] > self.first_wait / 2 else 0.0

    async def _once(self, model, system, user, max_tokens, who):
        run_id, event_id, agent = who
        base, key, price = self.paid.get(model, (self.base, self.key, self.usd))
        if price != (0.0, 0.0) and self.spent() >= CAP_USD:
            raise ModelError(f"the cap of {CAP_USD} USD is reached")
        t0, tin, tout, usd, outcome = time.time(), 0, 0, None, "cancelled"
        try:
            await self._my_turn(model)
            async with self.gate:
                sent = time.monotonic()
                r = await self.http.post(base + "/chat/completions", headers={"Authorization": f"Bearer {key}"},
                                         json={"model": model, "max_tokens": max_tokens, "temperature": 0.2, **({"reasoning": {"enabled": False}} if model in self.paid else {"chat_template_kwargs": {"enable_thinking": False}}),
                                               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            if r.status_code == 429:  # seen 25 Dec 2026 with three markets at once: 366 of 494 calls refused, and every client handed over within a second
                outcome = "http 429"
                self._refused(model, sent, r.headers.get("retry-after", ""))
                raise Busy(outcome)
            if r.status_code != 200:
                outcome = f"http {r.status_code}"
                if model in self.paid:  # a wrong key: the free ones go on without it. 402 comes and goes (25 Dec 2026: once in 427 answers), so only a short break
                    self.closed[model] = time.monotonic() + (600 if r.status_code in (401, 403) else 20)
                raise ModelError(outcome)
            d = r.json()
            u = d.get("usage") or {}
            tin, tout, usd = u.get("prompt_tokens", 0), u.get("completion_tokens", 0), u.get("cost") if model in self.paid else None
            self._answered(model)
            text = d["choices"][0]["message"].get("content") or ""
            outcome = "ok" if text else "empty"
            if not text:
                raise ModelError("empty answer")
            return text, model
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
            outcome = type(e).__name__
            raise ModelError(outcome) from e
        finally:
            self.store.x("insert into costs(run_id,event_id,at,agent,model,tokens_in,tokens_out,usd,seconds,outcome) values(?,?,?,?,?,?,?,?,?,?)",
                         run_id, event_id, time.time(), agent, model, tin, tout, usd if isinstance(usd, (int, float)) else (tin * price[0] + tout * price[1]) / 1e6, round(time.time() - t0, 2), outcome)

    async def ask(self, system, user, *, max_tokens, seconds, who, only_first=False) -> tuple[str, str]:
        """The first good answer within `seconds`. only_first: from the first model or not at all."""
        only_first = only_first or who[2] in FIRST_ONLY
        if seconds <= 0.5:
            raise ModelError("no time left")
        first = self.models[0] if only_first else self.pick(who[2])
        end, queue, running, errors, busy = time.monotonic() + seconds, [first, *(m for m in self._open() if m != first and not only_first), first], set(), [], False
        due, silent = True, 0
        try:
            while queue or running:
                queue = [m for m in queue if m in self._open()]  # the paid one may have closed since
                left = end - time.monotonic()
                if left <= 0:
                    raise (Busy if busy else ModelError)("out of time; " + "; ".join(errors))
                # a second call beside a slow one only where nobody stands in line: it would take the turn of another question
                if queue and (due or not running or self.wait_for(queue[0]) <= 0 and not self.gap[queue[0]]):
                    running.add(asyncio.create_task(self._once(queue.pop(0), system, user, max_tokens, who)))
                done, running = await asyncio.wait(running, timeout=min(left, self.second_after) if queue else left, return_when=asyncio.FIRST_COMPLETED)
                silent = 0 if done else silent + 1
                due = silent >= 2  # nothing for twice that long: ask the other one, line or not
                for t in done:
                    if t.exception() is None:
                        return t.result()
                    if not isinstance(t.exception(), ModelError):
                        raise t.exception()
                    errors.append(str(t.exception()))
                    if isinstance(t.exception(), Busy):  # it goes back into the line; the model with the shortest wait is asked first
                        busy = True
                        due = True
                        if len(errors) < 40:
                            queue.insert(0, self.models[0] if only_first else self.pick(who[2]))
                            del queue[len(self.models) + 1:]
            raise ModelError("; ".join(errors))
        finally:
            for t in running:
                t.cancel()


def find_json(text: str) -> dict:
    i = text.find("{")
    if i < 0:
        raise ValueError("no JSON object in the answer")
    v = json.JSONDecoder(strict=False).raw_decode(text[i:])[0]  # models put real line breaks inside a text
    if not isinstance(v, dict):
        raise ValueError("not a JSON object")
    return v
