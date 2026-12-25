"""The way into Sim Hours without a public address: we connect out, ask for the next item, do it and send the answer back.

python -m operator_agent.relay --save-key      first time: copy the relay key on the Sim Hours page, then run this. It keeps the key in .env, unseen
python -m operator_agent.relay                 needs RELAY_KEY and NVIDIA_API_KEY in .env or in another file named with --env

Items are done side by side, so a stop is answered while an event is still being worked on. The same item may come twice; the front
gives a repeated call its first answer, so nothing is done twice. Every item is kept in state/<name>-inbox.jsonl, without the market's key.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

from .world import CONNECT_S, World, WorldError, _open, line

ROOT = Path(__file__).resolve().parent.parent


def hide(v):
    """The same data without anything that opens a door."""
    if isinstance(v, dict):
        return {k: "(hidden)" if any(w in k.lower() for w in ("token", "secret", "relay_key")) and isinstance(x, str) else hide(x) for k, x in v.items()}
    return [hide(x) for x in v] if isinstance(v, list) else v


def left(item) -> float | None:
    """Seconds until an item's deadline: a time as text, in seconds or in milliseconds, or a number of seconds after it was sent.
    None when it is not given or makes no sense (our clock may be wrong)."""
    d = item.get("deadline")
    try:
        if isinstance(d, (int, float)):
            sent = item.get("sent_wall_ms")
            t = d / 1000 if d > 1e11 else d if d > 1e8 else (sent / 1000 if isinstance(sent, (int, float)) else time.time()) + d
        else:
            t = datetime.fromisoformat(str(d).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    s = t - time.time()
    return s if 0 < s < 600 else None


def whole(v):
    """No fractions in an answer. Practice runs 1 and 2: each answer that held 0.0 reached Sim Hours as empty and was graded "wrong outcome"; each one with 0 was right."""
    if isinstance(v, dict):
        return {k: whole(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [whole(x) for x in v]
    return (int(v) if v == int(v) else f"{v:g}") if isinstance(v, float) else v


class Relay:
    def __init__(self, front, url, key, transport=None, log: Path | None = None, wait=20, say=print):
        self.front, self.log, self.wait, self.say = front, log, wait, say
        self.line = World(url, key)
        self.line.http = httpx.AsyncClient(timeout=httpx.Timeout(wait + 15.0, connect=CONNECT_S), transport=transport or line())
        self.doing: dict[str, asyncio.Task] = {}
        self.behind: set[asyncio.Task] = set()  # news being worked on after its answer went out
        self.done: dict[str, dict] = {}

    async def tool(self, name, **args) -> dict:
        return _open(await self.line._rpc("tools/call", {"name": name, "arguments": args}))

    def write(self, **row):
        if self.log:
            with self.log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"at": time.time()} | hide(row), ensure_ascii=False, default=str) + "\n")

    def unanswered(self) -> list[dict]:
        """Events we had said we were working on when this program last ended. They are not handed out again before their time is up."""
        items = {}
        for l in self.log.read_text(encoding="utf-8").splitlines() if self.log and self.log.exists() else []:
            try:
                row = json.loads(l)
            except ValueError:
                continue  # the line being written when we were killed
            if "item" in row and row["item"].get("tool") == "deliver" and time.time() - row["at"] < 120:
                items[row["item"]["message_id"]] = row["item"]
            elif "answer" in row:
                items.pop(row["message_id"], None)
        return list(items.values())

    async def run(self):
        pause, connected = 1, False
        for item in self.unanswered():
            self.take(item)
        while True:
            try:
                if not connected:
                    await self.line._hello()
                    connected = True
                    self.say("connected, waiting for Sim Hours")
                got = await self.tool("endpoint_inbox_next", wait_s=self.wait)
                pause = 1
                item = got.get("item") if "item" in got else got
                if item and item.get("message_id"):
                    self.take(item)
            except WorldError as e:
                self.say(f"relay: {e}; trying again in {pause} s")
                connected, self.line.session = False, None
                await asyncio.sleep(pause)
                pause = min(pause * 2, 15)

    def take(self, item):
        mid = item["message_id"]
        if mid in self.doing:
            return
        self.write(item=item)
        self.doing[mid] = asyncio.create_task(self.handle(item))
        self.doing[mid].add_done_callback(lambda t: (self.doing.pop(mid, None), t.cancelled() or t.exception() and self.say(f"item {mid}: {t.exception()!r}")))

    async def handle(self, item):
        mid, t = item["message_id"], time.time()
        if mid not in self.done:
            ack = asyncio.create_task(self.ack(mid)) if item.get("tool") == "deliver" else None
            self.done[mid] = whole(await self.answer(item))
            if ack:
                await ack
        await self.send(mid, self.done[mid])
        self.write(message_id=mid, answer=self.done[mid], seconds=round(time.time() - t, 2))
        args = item.get("args") or {}
        self.say(f"{item.get('kind')} {item.get('tool') or item.get('type') or ''} {args.get('kind', '')} {time.time() - t:.1f}s "
                 f"{str(self.done[mid].get('error') or self.done[mid]['output'].get('summary') or '')[:140]}")

    async def ack(self, mid):
        try:
            await self.tool("endpoint_inbox_ack", message_id=mid)
        except WorldError:
            pass  # then the item comes again, and gets the same answer

    async def answer(self, item) -> dict:
        kind, name, args = item.get("kind"), item.get("tool"), item.get("args") or {}
        if kind == "webhook":
            return await self.news(item)
        if kind == "probe":
            return {"output": {"status": 200, "body": await self.front.call("describe", {})}}
        name = name or "describe"
        rest = left(item)
        rest = max(rest - 13, 3) if rest else None  # models stop here; the last market call may take 9 s more, and the answer has to travel
        for again in (True, False):
            try:
                return {"output": await self.front.call(name, args, rest)}
            except (ValueError, KeyError) as e:
                if name != "deliver" or not again:
                    self.write(message_id=item["message_id"], problem=repr(e))
                    if name != "deliver" or "event_id" not in args:
                        return {"error": {"code": "bad_request", "message": str(e)[:300]}}
            except Exception as e:
                self.write(message_id=item["message_id"], problem=repr(e))
        if name == "deliver":  # the event is saved; the next one picks up what is left
            return {"output": {"event_id": args["event_id"], "status": "deferred", "summary": "saved; not finished because of an error on our side"}}
        return {"error": {"code": "internal", "message": "could not be done; the same call can be made again"}}

    async def news(self, item) -> dict:
        """A decision or a delivery step, sent apart from the calendar of events. It has 10 s, so it is saved, answered, and worked on behind that."""
        b, wid = item.get("body") or {}, str(item.get("webhook_id") or item["message_id"])
        if b.get("type") and isinstance(b.get("data"), dict):
            t = asyncio.create_task(self.front.call("deliver", {"event_id": f"news/{wid}", "kind": b["type"], "payload": b["data"]}, 40))
            self.behind.add(t)
            t.add_done_callback(lambda t: (self.behind.discard(t), t.cancelled() or t.exception() and self.write(message_id=item["message_id"], problem=repr(t.exception()))))
            await asyncio.wait({t}, timeout=2)
        return {"output": {}}

    async def send(self, mid, answer):
        for pause in (0.5, 1, 2, 4, 8, 0):
            try:
                r = await self.tool("endpoint_reply", message_id=mid, **answer)
                if r.get("status") in ("expired", "unknown"):
                    self.say(f"answer to {mid} was {r['status']}")
                return
            except WorldError as e:
                self.write(message_id=mid, problem=f"answer not sent: {e}")
                await asyncio.sleep(pause)


def save_key():
    """From the clipboard into .env, never on the screen."""
    text = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True, text=True).stdout
    key = re.search(r"swrelay\.v1\.[A-Za-z0-9._~+/=-]+", text or "")
    if not key:
        sys.exit("No relay key on the clipboard. Copy the key that starts with swrelay.v1. on the Sim Hours page, then run this again.")
    f = ROOT / ".env"
    lines = [l for l in (f.read_text(encoding="utf-8").splitlines() if f.exists() else []) if not l.startswith("RELAY_KEY=")]
    f.write_text("\n".join([*lines, f"RELAY_KEY={key.group(0)}"]) + "\n", encoding="utf-8")
    print("relay key saved in .env (that file is not part of the repository)")


def settings(*paths) -> dict:
    out = dict(os.environ)
    for path in [p for p in paths if p and Path(p).exists()]:
        for l in Path(path).read_text(encoding="utf-8").splitlines():
            if "=" in l and not l.lstrip().startswith("#"):
                k, v = l.split("=", 1)
                out[k.strip()] = v.strip().strip("\"'")
    return out


async def main():
    from .llm import LLM
    from .registry import Registry
    from .server import Front
    from .store import Store
    ap = argparse.ArgumentParser()
    ap.add_argument("--env")
    ap.add_argument("--name", default="sim")
    ap.add_argument("--save-key", action="store_true")
    a = ap.parse_args()
    if a.save_key:
        save_key()
    s = {"RELAY_URL": "https://simhours.10academy.org/api/mcp/relay"} | settings(ROOT / ".env", a.env)
    if missing := [k for k in ("RELAY_KEY", "NVIDIA_API_KEY") if not s.get(k)]:
        sys.exit(f"missing: {', '.join(missing)}")
    os.environ["NVIDIA_API_KEY"] = s["NVIDIA_API_KEY"]
    if s.get("MODEL_BACKUP") and (s.get("BACKUP_API_KEY") or s.get("OPENROUTER_API_KEY")):  # costs money, so only when it is named
        os.environ |= {"MODEL_BACKUP": s["MODEL_BACKUP"], "BACKUP_API_KEY": s.get("BACKUP_API_KEY") or s["OPENROUTER_API_KEY"]}
        print(f"paid stand-in while the free service is full: {s['MODEL_BACKUP']}, at most {os.environ.get('AGENT_CAP_USD', '3')} USD in this database")
    only = socket.socket()
    try:
        only.bind(("127.0.0.1", 47813))  # two of us on one database would each think the work is theirs
    except OSError:
        sys.exit("already running in another window")
    (ROOT / "state").mkdir(exist_ok=True)
    store = Store(ROOT / "state" / f"{a.name}.db")
    front = Front(store, Registry(store), LLM(store), seconds=75.0)
    await Relay(front, s["RELAY_URL"], s["RELAY_KEY"], log=ROOT / "state" / f"{a.name}-inbox.jsonl", say=lambda t: print(time.strftime("%H:%M:%S"), t, flush=True)).run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
