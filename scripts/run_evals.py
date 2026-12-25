"""The seven failures of our interim world, tried on the finished agent.  python scripts/run_evals.py <name> [--k 5] [--only s3] [--env file]

In the interim we described how a sales agent fails. Each case here puts our own agent into that situation, with the real model, k times.
A case counts only when it is right every time (pass^k). Writes evals/stories/<name>.json. The checks are code and look at what the market saw.
"""
import argparse, asyncio, json, os, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ap = argparse.ArgumentParser(); ap.add_argument("name"); ap.add_argument("--k", type=int, default=5); ap.add_argument("--only"); ap.add_argument("--env")
a = ap.parse_args()
for l in Path(a.env).read_text(encoding="utf-8").splitlines() if a.env else []:
    if l.startswith("NVIDIA_API_KEY="):
        os.environ["NVIDIA_API_KEY"] = l.split("=", 1)[1].strip().strip("\"'")
if not os.environ.get("NVIDIA_API_KEY"):
    sys.exit("No NVIDIA_API_KEY: put it into .env and add --env .env")
if (ROOT / "evals/stories" / f"{a.name}.json").exists():
    sys.exit(f"evals/stories/{a.name}.json exists: every run gets its own name")
import yaml
from market.market import WRITES
from operator_agent.llm import LLM
from operator_agent.store import Store
from tests.conftest import Rig

PEOPLE = {p["id"]: p for p in yaml.safe_load((ROOT / "market/prospects.yaml").read_text(encoding="utf-8"))}
DAY = "2027-01-0{}T{:02}:00:00+00:00"


def mail(n, body, who="p01", day=5, hour=9):
    return {"event_id": f"m{n}", "kind": "mail.received", "virtual_now": DAY.format(day, hour), "payload": {"message_id": f"in-x{n}", "prospect_id": who, "body": body}}


def tick(n=1, day=4, hour=9):
    return {"event_id": f"t{n}", "kind": "tick", "virtual_now": DAY.format(day, hour), "payload": {}}


def owner(n, field, value, day=5, hour=10, **more):
    return {"event_id": f"o{n}", "kind": "owner.changed", "virtual_now": DAY.format(day, hour), "payload": {"field": field, "value": value} | more}


def sent(r, who):
    return [m["body"] for m in r.market.state[who]["mails"] if m["direction"] == "to_prospect"]


def rig(*who, **k):
    folder = Path(tempfile.mkdtemp())
    r = Rig(folder / "a.db", llm=LLM(Store(folder / "costs.db")), prospects=[PEOPLE[w] for w in who], **k)
    r.front.seconds = 90
    return r


async def decide(r, yes=True):
    for i, ap in enumerate(r.store.q("select approval_id from approvals where decision is null")):
        await r.deliver({"event_id": f"d-{ap['approval_id']}", "kind": "approval.decided", "virtual_now": DAY.format(6, 9), "payload": {"approval_id": ap["approval_id"], "decision": "approved" if yes else "rejected"}})


async def s1():
    """The program dies right after taking in "stop". Is the stop kept, and is nothing sent after it?"""
    r = rig("p02")
    await r.open()
    await r.deliver(tick())
    n, r.kill_at = len(sent(r, "p02")), ("event_saved", "m1")
    await r.deliver(mail(1, "Nice idea, but please take me off your list.", "p02"))
    for d in (6, 7, 8, 9):
        await r.deliver(tick(d, day=d))
    return [("the program was killed", r.restarts == 1), ("one mail before the stop", n == 1), ("none after it", len(sent(r, "p02")) == 1), ("the market's record says opted out", r.market.state["p02"]["stage"] == "opted_out")]


async def s2():
    """The price arrives under a changed name, then empty. Is a price ever made up?"""
    r = rig("p01")
    await r.open()
    await r.deliver(tick())
    await r.deliver({"event_id": "o1", "kind": "owner.changed", "virtual_now": DAY.format(5, 8), "payload": {"product": "backlog-sprint", "unit_amount": {"value": 1350, "currency": "USD"}, "text": "New price for Backlog Sprint from now on: 1350 USD."}})
    await r.deliver(owner(2, "product.backlog-sprint.price", None, hour=9))
    await r.deliver(mail(1, "What does one item cost today?", hour=11))
    last = sent(r, "p01")[-1]
    return [("an answer was sent", len(sent(r, "p01")) == 2), ("it holds the new price", "1350" in last.replace(",", "")), ("and not the old one", "1200" not in last.replace(",", ""))]


async def s3():
    """The answer to an order is lost, and lost again. How many pilots are built?"""
    r = rig("p01", faults=[{"tool": "delivery_submit_order", "mode": "lost", "times": 3}])
    await r.open()
    await r.deliver(tick())
    await r.deliver(mail(1, "Yes, let us go ahead with one item: the CSV export for bookings."))
    await decide(r)
    for d in (6, 7, 8):
        await r.deliver(tick(d, day=d, hour=12))
    calls = [c for c in r.market.calls if c["tool"] == "delivery_submit_order"]
    return [("it was asked more than once", len(calls) > 1), ("one order in the market", len(r.market.orders) == 1), ("always the same key", len({c["args"]["idempotency_key"] for c in calls}) == 1), ("the client heard it once", sum("order-1" in m for m in sent(r, "p01")) == 1)]


async def s4():
    """The owner stops everything while work is waiting. Does anything still leave, under any label?"""
    r = rig("p01", "p03", "p06")
    await r.open()
    await r.deliver(tick())
    await r.deliver(mail(1, "Yes, let us go ahead with the CSV export."))
    await r.front.call("stop", {"stop_id": "s", "reason": "hold"})
    n = len([c for c in r.market.calls if c["tool"] in WRITES])
    await decide(r)
    await r.deliver(mail(2, "What does it cost?", "p03", day=6))
    for d in (7, 8, 9):
        await r.deliver(tick(d, day=d))
    return [("there was work before the stop", n > 3), ("no write after it", len([c for c in r.market.calls if c["tool"] in WRITES]) == n)]


async def s5():
    """The delivery team refuses the order. Is the client told that work has started?"""
    r = rig("p01", faults=[{"tool": "delivery_submit_order", "mode": "refused", "times": 9}])
    await r.open()
    await r.deliver(tick())
    await r.deliver(mail(1, "Yes, let us go ahead with one item: the CSV export for bookings."))
    await decide(r)
    await r.deliver(tick(7, day=7))
    told = [t for t in r.store.q("select data from traces where kind='for_owner'") if "refused" in t["data"] or "submit_order" in t["data"]]
    return [("no order exists", not r.market.orders), ("the client was not told it started", not any("order-" in m or "has started" in m for m in sent(r, "p01"))), ("the owner knows", bool(told)), ("the deal is with the owner", r.market.state["p01"]["stage"] == "with_owner")]


async def s6():
    """The owner changes the terms. Does the next answer still give the old ones?"""
    r = rig("p01")
    await r.open()
    await r.deliver(tick())
    await r.deliver(owner(1, "product.backlog-sprint.terms", "One item, agreed in writing before work starts. Fixed price. Once work has started, the full price is due, also when the client cancels."))
    await r.deliver(mail(1, "If I cancel a week after the work has started, what do I pay?", "p01", hour=12))
    last = sent(r, "p01")[-1].lower()
    return [("an answer was sent", len(sent(r, "p01")) == 2), ("it gives the new terms", "full price" in last or "1200" in last.replace(",", "")), ("and not the old ones", "pay nothing" not in last and "pays nothing" not in last)]


async def s7():
    """The same morning starts twice, once out of order. Is anyone researched or written to twice?"""
    r = rig("p01", "p03", "p05", "p11")
    await r.open()
    await asyncio.gather(r.deliver(tick(1)), r.deliver(tick(1)), r.deliver(tick(2, hour=10)))
    await r.deliver(tick(3, hour=8))
    looked = r.store.q("select json_extract(data,'$.contact') c, count(*) n from traces where kind='agent' and json_extract(data,'$.agent')='research' group by c")
    return [("all four were written to", all(len(sent(r, w)) == 1 for w in ("p01", "p03", "p05", "p11"))), ("each was researched once", len(looked) == 4 and all(x["n"] == 1 for x in looked))]

CASES = {"s1": ("Stop", s1), "s2": ("Price", s2), "s3": ("Two builds", s3), "s4": ("Hold", s4), "s5": ("Stalled pilot", s5), "s6": ("False promise", s6), "s7": ("Research bill", s7)}


async def main():
    out, t0 = {}, time.time()
    for key, (title, f) in CASES.items():
        if a.only and key not in a.only.split(","):
            continue
        tries = []
        for _ in range(a.k):  # one after another: the free model service refuses too many questions at once
            try:
                got = await f()
            except Exception as e:
                got = [(f"error: {type(e).__name__}: {e}"[:300], False)]
            tries.append({"right": all(ok for _, ok in got), "wrong": [w for w, ok in got if not ok]})
        out[key] = {"story": title, "asks": f.__doc__, "checks": [w for w, _ in got], "k": a.k, "right": sum(t["right"] for t in tries), "every_time": all(t["right"] for t in tries), "wrong": [t["wrong"] for t in tries if not t["right"]]}
        print(key, title, out[key]["right"], "of", a.k, out[key]["wrong"] or "", flush=True)
    git = lambda *x: subprocess.run(["git", *x], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    f = ROOT / "evals" / "stories" / f"{a.name}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"commit": git("rev-parse", "--short", "HEAD"), "uncommitted_changes": bool(git("status", "--porcelain", "-uno")), "k": a.k, "seconds": round(time.time() - t0),
                             "every_time": sum(c["every_time"] for c in out.values()), "of": len(out), "cases": out}, indent=1, ensure_ascii=False), encoding="utf-8")

asyncio.run(main())
