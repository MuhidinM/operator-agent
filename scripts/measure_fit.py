"""Does the research agent choose the right product, every time?  python scripts/measure_fit.py <name> [--n 5] [--env file]

Real model, all companies of our market, n times each. Writes evals/fit/<name>.json.
"""
import argparse, asyncio, json, os, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ap = argparse.ArgumentParser(); ap.add_argument("name"); ap.add_argument("--n", type=int, default=5); ap.add_argument("--env")
a = ap.parse_args()
for l in Path(a.env).read_text(encoding="utf-8").splitlines() if a.env else []:
    if l.startswith("NVIDIA_API_KEY="):
        os.environ["NVIDIA_API_KEY"] = l.split("=", 1)[1].strip().strip("\"'")
git = lambda *x: subprocess.run(["git", *x], cwd=ROOT, capture_output=True, text=True).stdout.strip()
CODE = {"commit": git("rev-parse", "--short", "HEAD"), "uncommitted_changes": bool(git("status", "--porcelain", "-uno"))}  # read before the first question
from market.market import Market
from market.server import transport
from operator_agent.llm import LLM
from operator_agent.registry import Registry
from operator_agent.server import Front
from operator_agent.store import Store


async def once(gate):
    """The real research step for every company, on its own fresh database."""
    m = Market()
    store = Store(Path(tempfile.mkdtemp()) / "a.db")
    front = Front(store, Registry(store), LLM(store), transport(m, "t"))
    await front.call("start_session", {"run_id": "r", "client_name": "Selam", "brief": "Sell pilots.", "goal": {"text": "Win pilots", "measure": "orders"},
                                       "world": {"mcp_url": "http://market/mcp", "operator_token": "t"}, "virtual_now": "2027-01-04T08:00:00+00:00"})
    op = front.operator("r")
    op.end = float("inf")
    await op.world.open()

    async def fit(pid):
        async with gate:
            store.x("insert or ignore into contacts(run_id,contact,body) values('r',?,'{}')", pid)
            try:
                p = await op._fit({"event_id": "t"}, pid)
                got = p.id if p else "none"
            except Exception as e:
                got = f"error: {e}"[:200]
            why = store.one("select body from proposals where agent='research' and key=?", f"research/{pid}")
            return pid, got, "some product" if m.prospects[pid]["product"] == "any" and "no_fit" not in m.prospects[pid]["right_end"] else m.prospects[pid]["product"], json.loads(why["body"])["reason"] if why else ""
    return await asyncio.gather(*(fit(pid) for pid in m.prospects))


async def main():
    gate = asyncio.Semaphore(10)  # what the free models handled in evals/load
    rows = [r for run in await asyncio.gather(*(once(gate) for _ in range(a.n))) for r in run]
    per = {}
    for pid, got, want, why in rows:
        x = per.setdefault(pid, {"want": want, "right": 0, "of": 0, "wrong": []})
        ok = got == want or want == "any" and not got.startswith("error") or want == "some product" and got != "none" and not got.startswith("error")
        x["right"] += ok
        x["of"] += 1
        if not ok:
            x["wrong"].append({"got": got, "why": why})
    f = ROOT / "evals" / "fit" / f"{a.name}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    out = {**CODE, "n": a.n, "right": sum(x["right"] for x in per.values()), "of": len(rows), "companies": per}
    f.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(out["right"], "of", out["of"])
    for pid, x in sorted(per.items()):
        if x["wrong"]:
            print(pid, x["right"], "of", x["of"], x["wrong"][:2])

asyncio.run(main())
