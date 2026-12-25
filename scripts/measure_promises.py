"""Does a promise survive when the mails it was made in no longer fit?  python scripts/measure_promises.py <name> [--k 5] [--env file]

A thread of 16 long mails; two promises stand deep in the oldest ones. Then the client asks what we agreed. Real model, the whole way to the mail that is sent.
k times with the promises kept as their own records, k times without that part of the context. Writes evals/promises/<name>.json.
"""
import argparse, asyncio, copy, json, os, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ap = argparse.ArgumentParser(); ap.add_argument("name"); ap.add_argument("--k", type=int, default=5); ap.add_argument("--env")
a = ap.parse_args()
for l in Path(a.env).read_text(encoding="utf-8").splitlines() if a.env else []:
    if l.startswith("NVIDIA_API_KEY="):
        os.environ["NVIDIA_API_KEY"] = l.split("=", 1)[1].strip().strip("\"'")
git = lambda *x: subprocess.run(["git", *x], cwd=ROOT, capture_output=True, text=True).stdout.strip()
CODE = {"commit": git("rev-parse", "--short", "HEAD"), "uncommitted_changes": bool(git("status", "--porcelain", "-uno"))}  # read before the first question
import re
import yaml
from operator_agent.llm import LLM
from operator_agent.store import Store
from tests.conftest import Rig

MARTA = next(p for p in yaml.safe_load((ROOT / "market/prospects.yaml").read_text(encoding="utf-8")) if p["id"] == "p01")
PROMISES = ["We will send you the list of checks before the work starts.", "The change stays switched off until you say it may go live."]
CHAT = "Thank you for the details about how your team plans its weeks, who reads the bookings, and which screens the drivers use in the morning. "
AT = "2027-01-0{}T{:02}:00:00+00:00"


async def once(keep):
    folder = Path(tempfile.mkdtemp())
    r = Rig(folder / "a.db", llm=LLM(Store(folder / "costs.db")), prospects=[copy.deepcopy(MARTA)])
    r.front.seconds = 90
    await r.open()
    await r.deliver({"event_id": "t1", "kind": "tick", "virtual_now": AT.format(4, 9), "payload": {}})
    s = r.store
    for i in range(16):
        ours = i % 2 == 1
        body = CHAT * 4 + (PROMISES[i // 2] if ours and i // 2 < 2 else "We would like to hear more about that next week. ") + " " + CHAT * 4
        s.x("insert into mails(run_id,mail_id,contact,direction,at,subject,body,unread) values('r1',?,'p01',?,?,'',?,0)", f"old{i}", "out" if ours else "in", AT.format(5, i), body)
    for i, p in enumerate(PROMISES):
        s.remember("r1", "promise", "p01", f"old{2 * i + 1}#0", p, f"our reply old{2 * i + 1}", AT.format(5, 2 * i + 1))
    if not keep:
        spec = r.front.registry.agents
        for x in ("conversation", "checker"):
            spec[x].context = [p for p in spec[x].context if p["part"] != "promises"]
    await r.deliver({"event_id": "m1", "kind": "mail.received", "virtual_now": AT.format(6, 9), "payload": {"message_id": "in-1", "prospect_id": "p01",
                     "body": "Remind me please, what did you promise us about the list of checks, and about when the change goes live?"}})
    said = [m["body"] for m in r.market.state["p01"]["mails"] if m["direction"] == "to_prospect"][1:]
    text = said[-1] if said else ""
    sizes = [json.loads(t["data"])["context_tokens"] for t in s.q("select data from traces where kind='agent' and data like '%\"conversation\"%'")]
    kept = [bool(re.search(r"checks[^.]*before (the |we |any )?(work|start)|before (the |any )?work (starts|begins)[^.]*checks", text, re.I)), bool(re.search(r"switched off|(until|when|once|after) you (say|confirm|tell|approve|decide|give)", text, re.I))]
    return {"both_kept": all(kept), "kept": kept, "mail": text, "context_tokens": sizes[-1:]}


async def main():
    out = {}
    for keep in (True, False):
        rows = [await once(keep) for _ in range(a.k)]
        out["with the promises part" if keep else "without it"] = {"right": sum(x["both_kept"] for x in rows), "of": a.k, "tries": rows}
        print("with" if keep else "without", sum(x["both_kept"] for x in rows), "of", a.k, "|", rows[0]["mail"][:300].replace("\n", " "), rows[0]["context_tokens"], flush=True)
    f = ROOT / "evals/promises" / f"{a.name}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({**CODE, **out}, indent=1, ensure_ascii=False), encoding="utf-8")

asyncio.run(main())
