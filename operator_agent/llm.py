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


class ModelError(Exception):
    pass


class BadAnswer(ModelError):
    """The model answered, but not in a way we can use, also not after being told what was wrong."""


class Busy(ModelError):
    """The service told us to slow down. Nothing is wrong with the question; it only has to wait."""


class LLM:
    def __init__(self, store, key=None, base=None, models=None, second_after=7.0, parallel=8, first_wait=2.0):
        self.first_wait = first_wait
        self.store, self.models, self.second_after = store, models or MODELS, second_after
        self.key = key or os.environ.get("NVIDIA_API_KEY", "")
        self.base = (base or os.environ.get("MODEL_BASE_URL") or "https://integrate.api.nvidia.com/v1").rstrip("/")
        self.usd = (float(os.environ.get("MODEL_USD_IN", "0")), float(os.environ.get("MODEL_USD_OUT", "0")))  # per million tokens; 0 on the free tier
        self.gate = asyncio.Semaphore(parallel)
        self.pause = {m: 0.0 for m in self.models}  # model -> do not ask before this moment
        self.refused = {m: 0 for m in self.models}  # refusals in a row, so that each wait is longer than the last
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(45, connect=8))

    def spent(self) -> float:
        return self.store.one("select coalesce(sum(usd),0) s from costs")["s"]

    async def _once(self, model, system, user, max_tokens, who):
        run_id, event_id, agent = who
        if self.usd != (0.0, 0.0) and self.spent() >= CAP_USD:
            raise ModelError(f"the cap of {CAP_USD} USD is reached")
        t0, tin, tout, outcome = time.time(), 0, 0, "cancelled"
        try:
            await asyncio.sleep(max(self.pause.get(model, 0) - time.monotonic(), 0))
            async with self.gate:
                r = await self.http.post(self.base + "/chat/completions", headers={"Authorization": f"Bearer {self.key}"},
                                         json={"model": model, "max_tokens": max_tokens, "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False},
                                               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            if r.status_code == 429:  # seen 25 Dec 2026 with three markets at once: 366 of 494 calls refused, and every client handed over within a second
                outcome = "http 429"
                n = self.refused[model] = self.refused.get(model, 0) + 1
                told = r.headers.get("retry-after", "")
                self.pause[model] = max(self.pause.get(model, 0), time.monotonic() + min(float(told) if told.replace(".", "", 1).isdigit() else self.first_wait * 2 ** (n - 1), 20) * random.uniform(1, 1.3))
                raise Busy(outcome)
            if r.status_code != 200:
                outcome = f"http {r.status_code}"
                raise ModelError(outcome)
            d = r.json()
            u = d.get("usage") or {}
            tin, tout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
            self.refused[model] = 0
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
                         run_id, event_id, time.time(), agent, model, tin, tout, (tin * self.usd[0] + tout * self.usd[1]) / 1e6, round(time.time() - t0, 2), outcome)

    async def ask(self, system, user, *, max_tokens, seconds, who) -> tuple[str, str]:
        """The first good answer within `seconds`."""
        if seconds <= 0.5:
            raise ModelError("no time left")
        end, queue, running, errors, busy = time.monotonic() + seconds, [*self.models, self.models[0]], set(), [], False
        try:
            while queue or running:
                left = end - time.monotonic()
                if left <= 0:
                    raise (Busy if busy else ModelError)("out of time; " + "; ".join(errors))
                if queue:
                    running.add(asyncio.create_task(self._once(queue.pop(0), system, user, max_tokens, who)))
                done, running = await asyncio.wait(running, timeout=min(left, self.second_after) if queue else left, return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    if t.exception() is None:
                        return t.result()
                    if not isinstance(t.exception(), ModelError):
                        raise t.exception()
                    errors.append(str(t.exception()))
                    if isinstance(t.exception(), Busy):  # it goes back into the line; the model with the shortest wait is asked first
                        busy = True
                        if len(queue) < 2 and len(errors) < 40:
                            queue.append(min(self.models, key=lambda m: self.pause.get(m, 0)))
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
