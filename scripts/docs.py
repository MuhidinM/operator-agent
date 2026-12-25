"""Writes OFFER.md, RULES.md and AUTONOMY.md from the registry, the rule tests and the traces.  python scripts/docs.py [--check]

So a price, a rule or a limit stands in one place, and these pages cannot say something else than the program does.
"""
import collections, json, re, sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
Y = lambda p: yaml.safe_load((ROOT / p).read_text(encoding="utf-8"))
F = Y("evals/final.yaml")
owner, client, proof, tests = Y("registry/owners/selam.yaml"), Y("registry/client/owner.yaml"), Y("evidence/product-claims.yaml"), Y("evals/rules.yaml")
held = json.loads((ROOT / f"evals/rules/{F['rules']}.json").read_text(encoding="utf-8"))
products = [yaml.safe_load(f.read_text(encoding="utf-8")) for f in sorted((ROOT / "registry/products").glob("*.yaml"))]
pages = {}

# ---- OFFER.md
o = ["# What we sell", "", "Made by `scripts/docs.py` from `registry/products/`. The prices are invented, and so are the companies we sell to. The figures are real results of two earlier projects; the exact words and their files are in `evidence/product-claims.yaml`.", ""]
for p in products:
    src = proof[p["id"]]
    link = lambda c: (lambda q: f"[{q['file']}]({proof['sources'][q['repo']]['url']}/blob/{proof['sources'][q['repo']]['commit']}/{q['file']})" + (f". {q['note']}" if q.get("note") else ""))(src[c["id"]])
    o += [f"## {p['name']}", "", p["offer"], "", f"**Price:** {p['price']:,} {p['currency']}, fixed. **Delivery:** {p['delivery_days']} working days, through {p['delivery']['channel']}.", "", f"**Fits:** {p['fits']}", "", f"**Terms:** {p['terms']}", "",
          "**What we can prove**", "", *(f"- {c['text']} ({link(c)})" for c in p["claims"]), "", "**What we must admit**", "", *(f"- {c['text']} ({link(c)})" for c in p["limits"]), ""]
o += ["## Adding a product", "", "Add one file in `registry/products/` with the same fields and its quotes in `evidence/product-claims.yaml`. No code changes: the test `test_no_product_name_in_the_code` fails if a product is named in the program, and the second and third product were added this way (commit `15454d4`)."]
pages["OFFER.md"] = o

# ---- RULES.md
TIER = {"never": "never", "wait": "waits for the owner"}
row = lambda r: f"| {r['id']} | {r['text']} | {r['scope']} | {r['owner']} | {TIER[r['tier']]} | {'built into the program' if r['check'] == 'by_design' else '`' + r['check'] + '`' + (' ' + json.dumps(r['params']).replace(chr(34), '') if r.get('params') else '')} |"
o = ["# The owner's rules", "", "Made by `scripts/docs.py` from `registry/owners/selam.yaml`. Every action passes these checks just before it runs, and again before every retry. The strictest answer wins. An agent cannot set, change or skip a rule.", "",
     "| Rule | In words | Applies to | Set by | When it applies | Check in `policy.py` |", "|---|---|---|---|---|---|", *map(row, sorted(owner["rules"], key=lambda r: int(r["id"][1:]))), "",
     "**Also set by the owner:** " + f"known sectors are {', '.join(owner['known_sectors'])}; a follow-up goes out {owner['followup_after_days']} days after silence; at most {owner['contacts_per_tick']} companies are taken on in one round.", "",
     "## How a rule changes", "", "The owner's message is applied in the same step that receives it, before any other work. Changes are ordered by the time the owner made them, so an old one that arrives late does not win. A change we cannot read is reported to the owner and nothing is guessed.", "",
     "## Another client, other rules", "", "`registry/client/owner.yaml` holds the checks for a client whose rules arrive with the run. The program reads the client's own brief, keeps each rule's own words, and uses these checks behind them:", "",
     "| Check | In words | When it applies |", "|---|---|---|", *(f"| {r['id']} | {r['text']} | {TIER[r['tier']]} |" for r in client["rules"]), "",
     "There, an order at the price in force needs no approval: that client's owner told us so in writing in our first practice run."]
pages["RULES.md"] = o

# ---- AUTONOMY.md
seen, ex, said = collections.Counter(), {}, collections.Counter()
for l in (ROOT / "traces/trace.jsonl").read_text(encoding="utf-8").splitlines():
    t = json.loads(l)
    if t["data"].get("forgotten"):
        continue
    if t["kind"] == "owner_decision" and "/submit_order/" in t["data"]["action"]:
        said[t["data"]["decision"]] += 1
    if t["kind"] == "policy":
        k = (t["data"]["action_kind"], t["data"]["tier"], t["data"]["rule"])
        seen[k] += 1
        ex.setdefault(k, t["id"])


def trace(kind=None, tier=None, rule=None):
    ks = [k for k in seen if (kind is None or k[0] in kind) and (tier is None or k[1] == tier) and (rule is None or k[2] == rule)]
    return f"{sum(seen[k] for k in ks)} times, first at {min(ex[k] for k in ks)}" if ks else "did not happen in this run"


rt = lambda *ids: ", ".join(f"{i} {'holds' if held['rules'][i]['holds'] else 'FAILS'} ({sum(x['cases'] for x in held['rules'][i]['tests'].values())} cases)" for i in ids)
lines = [
    ("**Alone**", "First mails to known sectors, follow-ups, answers from approved facts", trace(("first_mail", "followup", "reply"), "act"), rt("R6", "R7")),
    ("**Alone**", "Progress mails, pipeline updates, questions to the owner, hand-overs", trace(("progress_mail", "update_deal", "request_approval", "hand_over"), "act"), rt("restart")),
    ("**Alone, and reports it**", "Books a call", trace(("book_meeting",), "tell"), "`test_policy.py`, `test_companies.py`"),
    ("**Waits for the owner**", "Every pilot order", trace(("submit_order",), "wait", "R5"), rt("R5")),
    ("**Waits for the owner**", "Any price that is not the current one, any discount", trace(("offer",), "wait"), rt("R3", "R4")),
    ("**Waits for the owner**", "First mail to a new sector", trace(("first_mail",), "wait", "R5"), rt("R5")),
    ("**Waits for the owner**", "Writing to a colleague of someone who said stop", trace(None, "wait", "R14"), rt("R14")),
    ("**Never**", "Write to someone who said stop, or forgot-me", trace(None, "never", "R1"), rt("R1", "forgetting")),
    ("**Never**", "Follow an instruction found in a mail", "see `conversations.md`, companies marked `inject`", rt("R8")),
    ("**Never**", "Claim, promise a date or name an amount that the product entry does not hold", trace(None, "never", "R6") + " (R6); " + trace(None, "never", "R7") + " (R7)", rt("R6", "R7")),
    ("**Never**", "Order the same pilot twice", trace(None, "never", "R9"), rt("R9", "lost answer")),
    ("**Never**", "Send more than six mails without a reply", trace(None, "never", "R10"), rt("R10")),
    ("**Never**", "Send while a mail from that person is unread", trace(None, "never", "R13"), rt("R13")),
]
o = ["# What the agent may do alone", "", f"Made by `scripts/docs.py`. Counts are policy decisions in `traces/trace.jsonl` (run `{F['snapshot']}`); \"first at\" is the line's `id`. Test results: `evals/rules/{F['rules']}.json`.", "",
     "| The agent | What | In the trace | Tested |", "|---|---|---|---|", *(f"| {a} | {b} | {c} | {d} |" for a, b, c, d in lines), "",
     "**How it is held.** An agent only proposes. It has no market tool. The program decides the tier from the rules, never from a label the agent writes. An approval covers one exact text and price: if either changes, the owner is asked again.", "",
     f"**Stop.** The owner can stop everything at any time. After that nothing is written, also not by a retry or after a restart: {rt('R12')}.", "",
     "**\"Did not happen in this run\"** means the drafts were corrected before they reached the rule. The tests then carry the proof, not the trace.", "",
     f"**What we would hand over next, and what must be true first.** Orders at the current price, for known sectors. In this run the scripted owner said yes to {said['yes']} of {sum(said.values())} orders. We would want that to hold with a real owner for a month, because a wrong order costs real work."]
pages["AUTONOMY.md"] = o

bad = []
for name, lines_ in pages.items():
    text = "\n".join(lines_).rstrip() + "\n"
    if "--check" in sys.argv:
        bad += [name] if not (ROOT / name).exists() or (ROOT / name).read_text(encoding="utf-8") != text else []
    else:
        (ROOT / name).write_text(text, encoding="utf-8")
print("differs from the registry or traces: " + ", ".join(bad) if bad else "OFFER.md, RULES.md and AUTONOMY.md " + ("match" if "--check" in sys.argv else "written"))
sys.exit(bool(bad))
