"""Do the small agents read short answers right, every time?  python scripts/measure_answers.py <name> [--k 5] [--env file]

Real model, the cases in evals/answers.yaml, each k times with the checks our code makes. Writes evals/answers/<name>.json.
"""
import argparse, asyncio, json, os, subprocess, sys, tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ap = argparse.ArgumentParser(); ap.add_argument("name"); ap.add_argument("--k", type=int, default=5); ap.add_argument("--env")
a = ap.parse_args()
for l in Path(a.env).read_text(encoding="utf-8").splitlines() if a.env else []:
    if l.startswith("NVIDIA_API_KEY="):
        os.environ["NVIDIA_API_KEY"] = l.split("=", 1)[1].strip().strip("\"'")
git = lambda *x: subprocess.run(["git", *x], cwd=ROOT, capture_output=True, text=True).stdout.strip()
CODE = {"commit": git("rev-parse", "--short", "HEAD"), "uncommitted_changes": bool(git("status", "--porcelain", "-uno"))}  # read before the first question
from market.companies import Companies
from market.server import transport
from operator_agent.llm import LLM
from operator_agent.registry import Registry
from operator_agent.server import Front
from operator_agent.store import Store


async def main():
    m, store = Companies(), Store(Path(tempfile.mkdtemp()) / "a.db")
    front = Front(store, Registry(store), LLM(store), transport(m, "t"))
    await front.call("start_session", {"run_id": "r", "client_name": "Verified Delivery", "brief": "Sell pilots.", "world": {"mcp_url": "http://market/mcp", "operator_token": "t"},
                                       "virtual_now": "2027-01-04T08:00:00+00:00"} | m.session)
    op, gate = front.operator("r"), asyncio.Semaphore(2)
    op.end = float("inf")
    await op.world.open()
    await op._read_brief("t")
    for p in await op.world.list_all("list_prospects", 15):
        op._list_contact(p, "t")

    async def one(kind, n, i, c):
        async with gate:
            try:
                if kind == "needs":
                    v = await op._read_need(f"t/{kind}/{n}/{i}", "t", "q1_cto", c["says"])
                    ok, got = bool(v["limit"]) == c["limit"] and (v["stop"] is True) == c["stop"], v
                elif kind == "confirm":
                    v = await op.agents.run("confirm", f"t/{kind}/{n}/{i}", "t", float("inf"), contact="q1_cto", product="product-a", answer=c["says"])
                    ok, got = v["answer"] in c["answer"].split(" or "), v
                else:
                    v = await op.agents.run("intake", f"t/{kind}/{n}/{i}", "t", float("inf"), message={"new_rule": c["says"]})
                    ch = [x for x in v["changes"] if isinstance(x, dict) and x.get("value") is not None]
                    ok, got = (not ch if not c["field"] else len(ch) == 1 and ch[0].get("field") == c["field"] and float(ch[0]["value"]) == c["value"]), v
            except Exception as e:
                ok, got = False, f"{type(e).__name__}: {e}"[:200]
            return kind, n, ok, got
    cases = yaml.safe_load((ROOT / "evals/answers.yaml").read_text(encoding="utf-8"))
    rows = await asyncio.gather(*(one(k, n, i, c) for k, cs in cases.items() for n, c in enumerate(cs) for i in range(a.k)))
    out = {**CODE, "k": a.k, "cases": [{"agent": k, "says": c["says"], "right": sum(r[2] for r in rows if r[:2] == (k, n)), "wrong": [r[3] for r in rows if r[:2] == (k, n) and not r[2]]}
                                                                              for k, cs in cases.items() for n, c in enumerate(cs)]}
    out |= {"right": sum(c["right"] for c in out["cases"]), "of": len(rows), "every_time": sum(c["right"] == a.k for c in out["cases"])}
    f = ROOT / "evals/answers" / f"{a.name}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(out["right"], "of", out["of"], "| every time:", out["every_time"], "of", len(out["cases"]))
    for c in out["cases"]:
        if c["wrong"]:
            print(c["agent"], c["right"], "of", a.k, c["says"][:70], c["wrong"][:2])

asyncio.run(main())
