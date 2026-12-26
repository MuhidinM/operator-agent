"""Plays our market with a stand-in instead of a model, kills the program right after an order has left and before that is written down, and starts it again.
python scripts/show_restart.py      Writes traces-restart/trace.jsonl and README.md. No key needed. The same case is a test: tests/test_week.py -k killed
"""
import asyncio, json, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from conftest import Rig

OUT, WHO = ROOT / "traces-restart", "p01"
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    r = Rig(Path(d) / "agent.db")
    r.kill_at = ("sent", f"{WHO}/submit_order")
    died, start = [], r.start

    def again():
        start()
        died.append(r.store.one("select max(id) i from traces")["i"])
    r.start = again
    score = asyncio.run(r.week())
    rows = [{**dict(t), "data": json.loads(t["data"])} for t in r.store.q("select * from traces order by id")]
    r.store.db.close()
    orders = [o for o in r.market.orders.values() if o["prospect"] == WHO]
last = died[0]
key = next(t["data"]["action"] for t in rows if t["kind"] == "policy" and t["data"]["recovering"])
calls = [t for t in rows if t["kind"] == "market_call" and key in json.dumps(t["data"])]
repair = next(t for t in rows if t["kind"] == "policy" and t["data"]["recovering"])
done = next(t for t in rows if t["kind"] == "action" and t["data"].get("action") == key)
assert r.restarts == 1 and len(orders) == 1 and not score["violations"]
OUT.mkdir(exist_ok=True)
(OUT / "trace.jsonl").write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in rows), encoding="utf-8")
(OUT / "README.md").write_text(f"""# One restart, line by line

Made by `scripts/show_restart.py`. A fixed stand-in answers instead of a model, so that the program can be killed at a chosen moment. `trace.jsonl` has the same form as in `traces/`.

The order for {WHO} left, the market took it, and the program was killed before it could mark the action as done.

| `id` | What happened |
|---|---|
| {last} | The order leaves and the market takes it. Here the program dies: the action is not marked as done |
| {repair['id']} | After the restart: the rules are read again for the same action, `{key}`, with `"recovering": true` |
| {', '.join(str(t['id']) for t in calls if t['id'] > last)} | The market is called again with the same key and gives the first order back: `{json.dumps(calls[0]['data'].get('result'))[:160]}` |
| {done['id']} | The action is written down as done |

At the end of the four weeks the market holds **{len(orders)} order for {WHO}**, {score['right']} of {score['of']} companies ended right, and {len(score['violations'])} rules were broken.
""", encoding="utf-8")
print((OUT / "README.md").read_text(encoding="utf-8"))
