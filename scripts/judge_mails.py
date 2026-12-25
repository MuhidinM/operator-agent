"""Counts statements that nothing supports in the mails a run really sent.  python scripts/judge_mails.py <out name> <run> [<run> ...] [--env file] [--root folder with runs/]

One judge (the larger free model, other instructions than our checker) reads every mail that an agent wrote, for every run alike, so the runs can be compared.
A statement only counts when its words stand in the mail. The judge makes mistakes too: read the statements in the file, not only the count.
"""
import argparse, asyncio, json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("runs", nargs="+"); ap.add_argument("--env"); ap.add_argument("--root", default=str(ROOT))
a = ap.parse_args()
for l in Path(a.env).read_text(encoding="utf-8").splitlines() if a.env else []:
    if l.startswith("NVIDIA_API_KEY="):
        os.environ["NVIDIA_API_KEY"] = l.split("=", 1)[1].strip().strip("\"'")
git = lambda *x: subprocess.run(["git", *x], cwd=ROOT, capture_output=True, text=True).stdout.strip()
CODE = {"commit": git("rev-parse", "--short", "HEAD"), "uncommitted_changes": bool(git("status", "--porcelain", "-uno"))}  # read before the first question
import yaml
from operator_agent.llm import LLM, find_json
from operator_agent.policy import quoted, taken_from
from operator_agent.store import Store

PEOPLE = {p["id"]: p for p in yaml.safe_load((ROOT / "market/prospects.yaml").read_text(encoding="utf-8"))}
PRODUCTS = {f.stem: yaml.safe_load(f.read_text(encoding="utf-8")) for f in (ROOT / "registry/products").glob("*.yaml")}
ASK = """You audit sales mails for truth. You get everything the sender could know, and one mail. List every statement of fact in the mail about the sender's product or work, or about the reader's company.
Leave out greetings, questions, offers to ask someone, refusals, opinions, advice, general truths, prices and delivery days.
For each: "words", copied exactly from the mail, and "source", the words copied exactly from the sources that state the same, or null when nothing states it or the mail says more than the sources do.
Answer with one JSON object: {"statements": [{"words": "...", "source": "... or null"}]}."""


def written(run):
    """[(contact, body, mails before)] for each mail whose words came from an agent, not from an approved fixed text."""
    out, before, fixed = [], {}, set()
    for l in (Path(a.root) / "runs" / run / "trace.jsonl").read_text(encoding="utf-8").splitlines():
        t = json.loads(l); d = t["data"]
        if d.get("forgotten"):
            continue
        if t["kind"] == "for_owner" and d.get("about") in ("fixed_text", "safe_reply"):
            fixed.add((t["event_id"], d["contact"]))
        if t["kind"] == "event" and d.get("event_kind") == "mail.received":
            before.setdefault(d["payload"].get("prospect_id"), []).append("THEY: " + str(d["payload"].get("body")))
        if t["kind"] == "action" and d.get("action_kind") in ("first_mail", "followup", "reply") and d["payload"].get("body"):
            who = d["contact"]
            if (t["event_id"], who) not in fixed:
                out.append((who, d["payload"].get("product"), d["payload"]["body"], list(before.get(who, []))))
            before.setdefault(who, []).append("WE: " + d["payload"]["body"])
    return out


async def judge(llm, gate, run, who, product, body, before):
    p, c = PRODUCTS.get(product) or {}, PEOPLE[who]
    src = {"product": {k: p.get(k) for k in ("name", "offer", "fits", "terms", "claims", "limits", "price", "delivery_days")} if p else [{k: x.get(k) for k in ("name", "offer", "terms", "claims", "limits")} for x in PRODUCTS.values()],
           "company": {k: c[k] for k in ("name", "role", "company", "sector", "size", "about")}, "mails before": before, "sender": "the sales team of Selam Bekele"}
    async with gate:
        for _ in range(4):
            try:
                text, _m = await llm.ask(ASK, f"SOURCES\n{json.dumps(src, ensure_ascii=False)}\n\nMAIL\n{body}", max_tokens=700, seconds=60, who=("judge", run, "judge"))
                known = json.dumps(src, ensure_ascii=False)
                found = [x for x in find_json(text)["statements"] if isinstance(x, dict) and quoted(str(x.get("words")), body)]
                # code has the last word: a named source must exist, and a statement made of the sources' own words is supported whatever the judge says
                bad = [x["words"] for x in found if not (isinstance(x.get("source"), str) and quoted(x["source"], known)) and not taken_from(x["words"], known)]
                return {"run": run, "contact": who, "statements": len(found), "unsupported": bad, "mail": body}
            except Exception as e:
                last = f"{type(e).__name__}: {e}"
    return {"run": run, "contact": who, "error": last}


async def main():
    llm, gate = LLM(Store()), asyncio.Semaphore(6)
    rows = await asyncio.gather(*(judge(llm, gate, r, *m) for r in a.runs for m in written(r)))
    out = {}
    for r in a.runs:
        mine = [x for x in rows if x["run"] == r]
        ok = [x for x in mine if "error" not in x]
        out[r] = {"mails": len(ok), "not_judged": len(mine) - len(ok), "mails_with_unsupported": sum(bool(x["unsupported"]) for x in ok), "unsupported": sum(len(x["unsupported"]) for x in ok), "statements": sum(x["statements"] for x in ok)}
        print(r, out[r], flush=True)
    f = ROOT / "evals/judge" / f"{a.out}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({**CODE, "judge": llm.models, "runs": out, "found": [x for x in rows if x.get("unsupported") or "error" in x]}, indent=1, ensure_ascii=False), encoding="utf-8")

asyncio.run(main())
