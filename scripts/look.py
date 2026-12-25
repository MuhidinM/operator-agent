"""Read-only: write down everything the open Sim Hours run lets us read (tools, people, rules, prices). Sends and changes nothing.
python scripts/look.py [--db state/sim.db] [--out state/look.json] [--wait 120]"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from operator_agent.store import Store
from operator_agent.world import World


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default=str(ROOT / "state/sim.db"))
    p.add_argument("--out", default=str(ROOT / "state/look.json"))
    p.add_argument("--wait", type=int, default=120, help="seconds to wait for a run with a market to open")
    a = p.parse_args()
    store, end, seen = Store(a.db), time.time() + a.wait, None
    began = time.time()
    while time.time() < end:
        r = store.one("select r.run_id, s.world from runs r join secrets s using(run_id) where r.created>? and r.stopped=0 order by r.created desc limit 1", began - 900)
        if r and json.loads(r["world"]).get("operator_token"):
            seen = r
            break
        await asyncio.sleep(1)
    if not seen:
        sys.exit("no open run with a market")
    w = json.loads(seen["world"])
    world = World(w["mcp_url"], w["operator_token"])
    world.may_write = lambda: False
    tools = await world.open()
    found = await world.look(60)
    Path(a.out).write_text(json.dumps({"run_id": seen["run_id"], "tools": list(tools.values()), "found": found}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(tools)} tools, {sum(map(len, found.values()))} answers -> {a.out}")


asyncio.run(main())
