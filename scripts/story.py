"""One company's story in plain words, from a run's committed trace.  python scripts/story.py <run> <contact>   e.g. team-1 p03"""
import json, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
if len(sys.argv) != 3:
    sys.exit(__doc__)
run, who = sys.argv[1], sys.argv[2]
FILE = Path(__file__).resolve().parent.parent / "runs" / run / "trace.jsonl"
if not FILE.exists():
    sys.exit(f"No run called {run} in runs/")
if f'"{who}"' not in FILE.read_text(encoding="utf-8"):
    sys.exit(f"Nobody called {who} in this run. Names look like p01 to p32 in our own market, q1_cto in the client's")
TIER = {"act": "allowed", "tell": "allowed, the owner is told", "wait": "must wait for the owner", "never": "not allowed"}
JOB = {"first_mail": "send the first mail", "followup": "send a follow-up", "reply": "send this answer", "offer": "offer another price", "submit_order": "order the pilot",
       "progress_mail": "tell them about the pilot", "book_meeting": "book a call"}
indent = lambda t: "\n".join("      | " + x for x in str(t).strip().splitlines() if x.strip())
day = None
for line in FILE.read_text(encoding="utf-8").splitlines():
    t = json.loads(line); k, d = t["kind"], t["data"]
    if d.get("forgotten"):
        continue  # someone asked to be forgotten: this line was blanked
    if k == "forgot":
        print(f"  {d.get('contact') or 'someone'} was forgotten: their lines in this trace are blank")
        continue
    if k == "event":
        day = d["virtual_now"][:16].replace("T", " ")
        if who in json.dumps(d["payload"]) and d["event_kind"] == "mail.received":
            print(f"\n{day}  THEY WRITE\n{indent(d['payload'].get('body') or json.dumps(d['payload']))}")
        continue
    if (d.get("contact") != who and f"/{who}/" not in str(d.get("action", ""))) or d.get("action_kind") in ("update_deal", "request_approval"):
        continue
    if k == "agent":
        a = d["answer"]
        print({"research": lambda: f"  research agent: fits {a['product']}. {a['reason']}", "outreach": lambda: "  outreach agent: wrote a draft",
               "conversation": lambda: f"  conversation agent: they want '{a['intent']}'", "pilot": lambda: "  pilot agent: wrote the order text",
               "checker": lambda: "  checker agent: " + (f"cannot prove: {a['unproven']}" if a["unproven"] else "every statement is supported")}.get(d["agent"], lambda: "")())
    elif k == "agent_retry":
        print(f"  our code: draft of the {d['agent']} agent sent back: {d['why'][:160]}")
    elif k == "policy" and d["action_kind"] in JOB:
        print(f"  our rules: may we {JOB[d['action_kind']]}? {TIER[d['tier']]} ({d['rule']}: {d['why']})")
    elif k == "action" and d["action_kind"] in JOB:
        p = d["payload"]
        print(f"  DONE: {JOB[d['action_kind']]}" + (f" at {p['price']:g} USD" if d["action_kind"] == "submit_order" else ""))
        if p.get("body"):
            print(indent(p["body"]))
    elif k == "owner_decision":
        print(f"\n{day}  THE OWNER SAYS {d['decision'].upper()} to '{JOB.get(d['action'].split('/')[2], d['action'])}'" + (f": {d['note']}" if d.get("note") else ""))
    elif k == "for_owner":
        print(f"  note to the owner: {d['text'][:200]}")
