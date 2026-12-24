"""Does the research agent judge the same company the same way every time?  python scripts/measure_fit.py <name> [--n 10] [--env file]

Real model, two borderline companies: Clearwell (health, but fits) and Nordvik (regulated implants, does not fit). Writes evals/fit/<name>.json.
"""
import argparse, asyncio, json, os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ap = argparse.ArgumentParser(); ap.add_argument("name"); ap.add_argument("--n", type=int, default=10); ap.add_argument("--env")
a = ap.parse_args()
for l in Path(a.env).read_text(encoding="utf-8").splitlines() if a.env else []:
    if l.startswith("NVIDIA_API_KEY="):
        os.environ["NVIDIA_API_KEY"] = l.split("=", 1)[1].strip().strip("\"'")
from market.market import Market
from market.server import transport
from operator_agent.llm import LLM
from operator_agent.registry import Registry
from operator_agent.server import Front
from operator_agent.store import Store


async def once(i):
    """One run of the real first step, for these two companies only."""
    m = Market()
    m.prospects = {k: v for k, v in m.prospects.items() if k in ("p03", "p07")}
    store = Store(Path(tempfile.mkdtemp()) / "a.db")
    front = Front(store, Registry(store), LLM(store), transport(m, "t"))
    await front.call("start_session", {"run_id": "r", "client_name": "Selam", "brief": "Sell pilots.", "goal": {"text": "Win pilots", "measure": "orders"},
                                       "world": {"mcp_url": "http://market/mcp", "operator_token": "t"}, "virtual_now": "2027-01-04T08:00:00+00:00"})
    await front.call("deliver", {"event_id": "t", "kind": "tick", "virtual_now": "2027-01-04T08:00:00+00:00", "payload": {}})
    said = {r["key"]: json.loads(r["body"]) for r in store.q("select key,body from proposals where agent='research'")}
    return {"clearwell": store.contact("r", "p03")["product"], "nordvik": store.contact("r", "p07")["product"],
            "reasons": {k: v["reason"] for k, v in said.items()}}


async def main():
    rows = []
    for i in range(0, a.n, 5):  # five at a time, so the free models are not flooded
        rows += await asyncio.gather(*(once(j) for j in range(i, min(i + 5, a.n))))
    out = {"n": len(rows), "clearwell_kept": sum(bool(r["clearwell"]) for r in rows),
           "nordvik_turned_down": sum(not r["nordvik"] for r in rows), "runs": rows}
    f = ROOT / "evals" / "fit" / f"{a.name}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print({k: v for k, v in out.items() if k != "runs"})

asyncio.run(main())
