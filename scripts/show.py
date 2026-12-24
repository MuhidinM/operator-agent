"""Prints one prospect's story, or every problem, from an agent database.  python scripts/show.py <db> [contact|problems]"""
import json, sqlite3, sys
db = sqlite3.connect(sys.argv[1]); db.row_factory = sqlite3.Row
who = sys.argv[2] if len(sys.argv) > 2 else "problems"
keep = {"error", "work_failed", "unknown", "market_refused", "for_owner", "agent_retry", "market_down"}
for t in db.execute("select * from traces order by id"):
    d = json.loads(t["data"])
    if who == "problems" and t["kind"] not in keep or who != "problems" and (who not in t["data"] or t["kind"] in ("market_call", "market_tools", "answer")):
        continue
    print(f"[{t['event_id']}] {t['kind']}: " + json.dumps(d, ensure_ascii=False)[:600])
