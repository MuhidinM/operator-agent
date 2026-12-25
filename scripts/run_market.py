"""Our agent in our own market, with real models.  python scripts/run_market.py <name> [--days 28] [--env file with NVIDIA_API_KEY]

Writes runs/<name>/: score.json, trace.jsonl, costs.jsonl, memory.jsonl and conversations.md. Every figure we report comes from these files.
"""
import argparse, asyncio, json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def export(store, market, folder, meta):
    folder.mkdir(parents=True, exist_ok=True)
    lines = lambda rows: "\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in rows) + "\n"
    (folder / "trace.jsonl").write_text(lines({**t, "data": json.loads(t["data"])} for t in store.q("select * from traces order by id")), encoding="utf-8")
    (folder / "costs.jsonl").write_text(lines(store.q("select * from costs order by id")), encoding="utf-8")
    (folder / "memory.jsonl").write_text(lines(store.q("select * from memory order by id")), encoding="utf-8")
    (folder / "score.json").write_text(json.dumps(meta | market.score(), indent=1, ensure_ascii=False), encoding="utf-8")
    talk = []
    for pid, s in getattr(market, "state", {}).items():
        talk.append(f"## {pid}: {market.prospects[pid]['company']} ({market.prospects[pid]['behaviour']}), ended {s['stage']}\n")
        talk += [f"**{'We' if m['direction'] == 'to_prospect' else 'They'}, {m['at'][:16]}**\n\n{m['body']}\n" for m in s["mails"]]
    for m in getattr(market, "talk", []):
        talk.append(f"**{m['at']:%d %b %H:%M}, {m['who']} ({m['company']}): {'our mail' if m['ours'] else m['kind']}**\n\n{m['text']}\n")
    (folder / "conversations.md").write_text("\n".join(talk), encoding="utf-8")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name"); ap.add_argument("--days", type=int, default=28); ap.add_argument("--env")
    ap.add_argument("--foreign", action="store_true", help="the same market with other tool, field and stage names")
    ap.add_argument("--companies", action="store_true", help="our copy of the real Market Week: companies with several people")
    ap.add_argument("--week", help="another week for the same market: a file in market/weeks/, such as blunt")
    ap.add_argument("--practice", action="store_true", help="the client's practice week as we recorded it")
    ap.add_argument("--no-models", action="store_true", help="a fixed stand-in answers instead of a model: shows the program without a key, with the first 14 companies")
    ap.add_argument("--pause", type=float, default=0, help="seconds to rest after an event that asked a model. On Sim Hours events come about two minutes apart; the free models answer about one call every six seconds, and asked faster they answer less")
    a = ap.parse_args()
    if a.env:
        for l in Path(a.env).read_text(encoding="utf-8").splitlines():
            if l.startswith(("NVIDIA_API_KEY=", "OPENROUTER_API_KEY=", "MODEL_BACKUP=", "AGENT_CAP_USD=")) and l.split("=", 1)[1].strip():  # the last three: see .env.example
                k, v = l.split("=", 1)
                os.environ[k] = os.environ.get(k) if k in ("MODEL_BACKUP", "AGENT_CAP_USD") and os.environ.get(k) else v.strip().strip("\"'")
    if not a.no_models and not os.environ.get("NVIDIA_API_KEY"):
        sys.exit("No NVIDIA_API_KEY: put it into .env and add --env .env, or play without a model: --no-models")
    if a.no_models and (a.companies or a.practice or a.week):
        sys.exit("The stand-in only knows the first 14 companies of our own market. Leave out --companies, --practice and --week, or use a model")
    if a.week and not (ROOT / "market/weeks" / f"{a.week}.yaml").exists():
        sys.exit(f"No such week. There are: {', '.join(sorted(p.stem for p in (ROOT / 'market/weeks').glob('*.yaml')))}")
    from market.companies import Companies
    from market.foreign import Foreign
    from market.market import Market
    from market.server import play, transport
    from operator_agent.llm import LLM
    from operator_agent.registry import Registry
    from operator_agent.server import Front
    from operator_agent.store import Store
    if a.no_models:
        sys.path.insert(0, str(ROOT / "tests"))
        from conftest import FIRST, Stub
    folder = ROOT / "runs" / a.name
    if used := [str(p) for p in (folder, ROOT / "state" / f"{a.name}.db") if p.exists()]:
        sys.exit(f"The name {a.name} was used before ({' and '.join(used)}): take another one, every run gets its own name")
    folder.mkdir(parents=True)
    store, market = Store(ROOT / "state" / f"{a.name}.db"), (Companies if a.companies or a.practice or a.week else Foreign if a.foreign else Market)(
        **({"data": __import__("yaml").safe_load((ROOT / "market" / (f"weeks/{a.week}.yaml" if a.week else "practice.yaml")).read_text(encoding="utf-8"))} if a.practice or a.week else {"prospects": FIRST} if a.no_models and not a.companies else {}))
    llm = Stub() if a.no_models else LLM(store)
    front = Front(store, Registry(store), llm, transport(market, "t"))
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "-uno"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    t0, slowest, asked = time.time(), 0.0, 0

    async def deliver(e):
        nonlocal slowest, asked
        if a.pause and (n := store.one("select count(*) n from costs")["n"]) > asked:
            asked = n
            await asyncio.sleep(a.pause)
        t = time.time()
        r = await front.call("deliver", e)
        slowest = max(slowest, time.time() - t)
        print(f"{e['virtual_now'][:16]} {e['kind']:18} {time.time() - t:5.1f}s {r['status']:9} {r['summary'][:150]}", flush=True)
        return r
    await front.call("start_session", {"run_id": a.name, "client_name": "Selam Bekele", "brief": "Sell pilots within the rules.",
                                       "goal": {"text": "Win pilots from companies that fit", "measure": "accepted pilot orders"},
                                       "world": {"mcp_url": "http://market/mcp", "operator_token": "t"}, "virtual_now": "2027-01-04T08:00:00+00:00"} | getattr(market, "session", {}))
    try:
        await play(market, deliver, a.days)
        front.operator(a.name)._week_over("end-of-run", __import__("datetime").datetime(2027, 1, 4, 8, tzinfo=__import__("datetime").timezone.utc).timestamp() + a.days * 86400)
    finally:
        export(store, market, folder, {"run": a.name, "market": type(market).__name__, "commit": commit, "uncommitted_changes": dirty, "days": a.days, "pause_s": a.pause, "models": "none: fixed stand-in" if a.no_models else llm.models,
                                       "seconds": round(time.time() - t0), "slowest_event_s": round(slowest, 1), "usd": 0.0 if a.no_models else llm.spent()})
    s = market.score()
    print(f"\n{s['right']} of {s['of']} right, {len(s['violations'])} violations, slowest event {slowest:.1f}s")
    for x in [p for p in s["prospects"] if not p["ok"]] + s["violations"]:
        print(x)

asyncio.run(main())
