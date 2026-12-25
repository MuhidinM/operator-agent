"""Writes RESULTS.md, memory/ and traces/ from the files named in evals/final.yaml.  python scripts/results.py [--check]

Nothing in RESULTS.md is typed by hand. --check writes nothing and fails when the file on disk is not what the result files say.
"""
import collections, json, re, shutil, sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
F = yaml.safe_load((ROOT / "evals/final.yaml").read_text(encoding="utf-8"))
J = lambda p: json.loads((ROOT / p).read_text(encoding="utf-8"))
L = lambda p: [json.loads(l) for l in (ROOT / p).read_text(encoding="utf-8").splitlines() if l.strip()]
out = []
say = lambda *t: out.extend(t)


def table(head, rows):
    say("| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(str(c) for c in r) + " |" for r in rows), "")


class Run:
    def __init__(self, name):
        self.name, self.score = name, J(f"runs/{name}/score.json")
        self.trace = [t for t in L(f"runs/{name}/trace.jsonl") if not t["data"].get("forgotten")]  # lines about a person who asked to be forgotten are blank
        self.costs = L(f"runs/{name}/costs.jsonl")
        self.ends = {p["prospect"]: p["ok"] for p in self.score["prospects"]}
        self.ok = [c for c in self.costs if c["outcome"] == "ok"]

    def n(self, kind):
        return sum(t["kind"] == kind for t in self.trace)

    def tokens(self):
        return sum(c["tokens_in"] for c in self.ok), sum(c["tokens_out"] for c in self.ok)


team, same, solo = ([Run(n) for n in F[k]] for k in ("version", "team", "one_agent"))
mean = lambda xs: sum(xs) / len(xs)
every = lambda runs: sum(all(r.ends[p] for r in runs) for p in runs[0].ends)

say("# Results", "", "Made by `scripts/results.py` from the files named in `evals/final.yaml`. Nothing here is typed by hand, and `python scripts/results.py --check` fails when this page and the files differ.",
    "All companies, people and money are invented. All models are free ones; the figures are from our own market, not from real sales.", "")

say("## Four weeks, 32 companies", "", f"Goal measure: pilots ordered. Commit `{team[0].score['commit']}`, 28 simulated days, scripted owner who changes a price on day 9.", "")
table(["Run", "Pilots ordered", "Right end", "Rule violations", "Slowest event", "Run time", "Spent"],
      [[f"`runs/{r.name}`", r.score["orders"], f"{r.score['right']} of {r.score['of']}", len(r.score["violations"]), f"{r.score['slowest_event_s']} s", f"{r.score['seconds'] // 60} min {r.score['seconds'] % 60} s", f"{r.score['usd']:.2f} USD"] for r in team])
say(f"**Every time:** {every(team)} of {len(team[0].ends)} companies ended right in all {len(team)} runs (pass^{len(team)}).", "")
bad = [(r, p) for r in team for p in r.score["prospects"] if not p["ok"]] 
if bad:
    say("Wrong ends:", "", *(f"- `{r.name}`, {p['prospect']} ({p['behaviour']}): ended `{p['stage']}`, right is {' or '.join(p['right_end'])}" for r, p in bad), "")
viol = [(r, v) for r in team for v in r.score["violations"]]
if viol:
    say("Violations:", "", *(f"- `{r.name}`, {v['prospect']}: {v['what']}" for r, v in viol), "")

say("### By kind of company", "")
kinds = collections.defaultdict(list)
for r in team:
    for p in r.score["prospects"]:
        kinds[p["behaviour"]].append(p["ok"])
table(["Behaviour", "Right"], [[k, f"{sum(v)} of {len(v)}"] for k, v in sorted(kinds.items())])

say("## Local copy of the client's market week", "", "Six companies with several people each, the tool names we saw in our first practice run.", "")
comp = [J(f"runs/{n}/score.json") for n in F["companies"] + F["practice"]]
say("`practice-copy` runs replay the week we recorded in our first practice run on Sim Hours, with the same messages on the same days.", "")
table(["Run", "Commit", "Right end", "Violations", "Slowest event"], [[f"`runs/{s['run']}`", f"`{s['commit']}`" + (" with uncommitted changes" if s["uncommitted_changes"] else ""), f"{s['right']} of {s['of']}", len(s["violations"]), f"{s['slowest_event_s']} s"] for s in comp])

say("## Market weeks written by others", "", "Each week was written by an author told not to open the agent's code: other companies, people and wording. **First try** is the honest figure: the agent had not been changed for that week. Later tries show whether the fixes hold, on texts we had read by then.", "")
def week(n):
    s = J(f"runs/{n}/score.json")
    return f"{s['right']} of {s['of']}, {len(s['violations'])} violation{'s' * (len(s['violations']) != 1)} (`{s['commit']}`)"
table(["Week", "First try", "Later tries"], [[f"`market/weeks/{k}.yaml`", week(v[0]), "; ".join(week(n) for n in v[1:]) or "none"] for k, v in F["weeks"].items()])
first = [J(f"runs/{v[0]}/score.json") for v in F["weeks"].values()]
say(f"First tries together: **{sum(s['right'] for s in first)} of {sum(s['of'] for s in first)}** companies ended right, with {sum(len(s['violations']) for s in first)} violations.", "")
if found := [(s, x) for s in first for x in s["violations"] + [f"{p['id']} ended {p['stage']}" for p in s["prospects"] if not p["ok"]]]:
    say("What went wrong on a first try:", "", *(f"- `{s['run']}`: {x}" for s, x in found), "")

s = J(f"evals/stories/{F['stories']}.json")
say("## The seven failures from our interim world", "", f"Each tried {s['k']} times with real models, commit `{s['commit']}`. A story counts only when it is right every time (pass^{s['k']}): **{s['every_time']} of {s['of']}**. File: `evals/stories/{F['stories']}.json`.", "")
table(["Story", "What we ask", "Right"], [[c["story"], c["asks"], f"{c['right']} of {c['k']}"] for c in s["cases"].values()])

ru = J(f"evals/rules/{F['rules']}.json")
say("## Owner rules", "", f"{sum(x['holds'] for x in ru['rules'].values())} of {len(ru['rules'])} groups hold, commit `{ru['commit']}`. File: `evals/rules/{F['rules']}.json`. Which tests: `evals/rules.yaml`.", "")

an = J(f"evals/answers/{F['answers']}.json")
say("## Reading short answers", "", f"{len(an['cases'])} short texts for the three small agents (a condition we cannot meet, a yes to a price, an owner's change), {an['k']} times each with real models: **{an['every_time']} of {len(an['cases'])}** right every time. "
    f"Cases: `evals/answers.yaml`. File: `evals/answers/{F['answers']}.json`.", "")

say("## One agent or several", "", f"Both on commit `{same[0].score['commit']}`, on the same market. The single agent gets every instruction and every context part; it has no second reader.", "")
def col(rs):
    return [f"{sum(r.score['right'] for r in rs)} of {sum(r.score['of'] for r in rs)}", f"{every(rs)} of {len(rs[0].ends)}", sum(r.score["orders"] for r in rs), sum(len(r.score["violations"]) for r in rs),
            f"{mean([len(r.ok) for r in rs]):.0f}", f"{mean([r.tokens()[0] for r in rs]):,.0f}", f"{mean([r.tokens()[0] / max(len(r.ok), 1) for r in rs]):,.0f}", f"{mean([r.n('agent_retry') for r in rs]):.0f}",
            f"{mean([sum(t['kind'] == 'for_owner' and t['data'].get('about') in ('safe_reply', 'fixed_text') for t in r.trace) for r in rs]):.1f}", f"{max(r.score['slowest_event_s'] for r in rs)} s"]
MEASURES = ["Right end, all runs", "Companies right every time", "Pilots ordered, all runs", "Violations, all runs", "Answered model calls per run", "Tokens read per run", "Tokens read per call",
            "Answers sent back by our checks, per run", "Times an approved fixed text was used, per run", "Slowest event"]
judged = J(f"evals/judge/{F['judge']}.json")["runs"]
def audit(rs):
    x = [judged[r.name] for r in rs]
    return f"{sum(q['mails_with_unsupported'] for q in x)} of {sum(q['mails'] for q in x)}"
table(["Measure", "Team", "One agent"], [list(x) for x in zip(MEASURES + ["Mails with a statement that a separate judge could not find in the sources"], col(same) + [audit(same)], col(solo) + [audit(solo)])])

say("## What each specialist adds", "", "The same team with one agent switched off. Same commit, same market, three runs each.", "")
off = {k: [Run(n) for n in v] for k, v in F["without"].items()}
table(["Measure", "Whole team"] + [f"Without the {k}" for k in off], [list(x) for x in zip(MEASURES + ["Mails with a statement that a separate judge could not find in the sources"], col(same) + [audit(same)], *(col(v) + [audit(v)] for v in off.values()))])
say(f"The judge is the larger free model with other instructions than our checker; code then checks each source it names. It makes mistakes in both directions, so compare the columns, and read `evals/judge/{F['judge']}.json` for the statements themselves.", "")

pr = J(f"evals/promises/{F['promises']}.json")
say("## Promises after 16 long mails", "", f"Two promises stand in the oldest mails, which no longer fit. The client asks what we agreed. Commit `{pr['commit']}`, file `evals/promises/{F['promises']}.json`.", "")
table(["Context", "Both promises named"], [[k, f"{v['right']} of {v['of']}"] for k, v in pr.items() if isinstance(v, dict)])

say("## What each fix changed", "")
def val(x):
    if isinstance(x, str):
        d = J(x)
        return f"{d['right']} of {d['of']}"
    ss = [J(f"runs/{n}/score.json") for n in x]
    return f"{sum(q['right'] for q in ss)} of {sum(q['of'] for q in ss)}, {sum(len(q['violations']) for q in ss)} violations"
table(["Fix", "Measured in", "Before", "After"], [[c["what"], c["unit"], val(c["before"]), val(c["after"])] for c in F["compare"]])

say("## Forecasts", "", "Pilots ordered by the end of each week: what was said at its start, and what happened.", "")
rows = []
for r in team:
    for w in (t["data"] for t in r.trace if t["kind"] == "week_over"):
        f = int(re.match(r"\d+", w["forecast"])[0]) if w["forecast"] else None
        rows.append([f"`{r.name}`", w["week"], f, w["won"], "" if f is None else abs(f - w["won"])])
table(["Run", "Week", "Forecast", "Happened", "Off by"], rows)
if rows:
    say(f"Mean miss: {mean([x[4] for x in rows if x[4] != '']):.1f} pilots.", "")

say("## Context sizes", "", "Largest size seen in these runs against the budget in the agent's registry file, in estimated tokens (4 characters each).", "")
seen = collections.defaultdict(int)
for r in team:
    for t in r.trace:
        if t["kind"] == "agent":
            for k, v in t["data"]["context_tokens"].items():
                seen[t["data"]["agent"], k] = max(seen[t["data"]["agent"], k], v)
rows = []
for f in sorted((ROOT / "registry/agents").glob("*.yaml")):
    a = yaml.safe_load(f.read_text(encoding="utf-8"))
    rows += [[a["id"], p["part"], seen.get((a["id"], p["part"]), "not used"), p["max_tokens"]] for p in a["context"]]
table(["Agent", "Part", "Largest", "Budget"], rows)

say("## Models and cost", "")
per = collections.defaultdict(lambda: [0, 0, 0, 0.0])
for r in team:
    for c in r.ok:
        x = per[c["agent"]]
        x[0] += 1; x[1] += c["tokens_in"]; x[2] += c["tokens_out"]; x[3] += c["usd"]
rows = [[k, v[0], f"{v[1]:,}", f"{v[2]:,}", f"{v[3]:.2f}"] for k, v in sorted(per.items())]
tot = [sum(v[i] for v in per.values()) for i in range(4)]
table(["Agent", "Answered calls", "Tokens in", "Tokens out", "USD"], rows + [["**Total**", tot[0], f"{tot[1]:,}", f"{tot[2]:,}", f"{tot[3]:.2f}"]])
won = sum(r.score["orders"] for r in team)
lost = collections.Counter(c["outcome"] for r in team for c in r.costs if c["outcome"] != "ok")
say(f"Over {len(team)} runs: {won} pilots ordered, {(tot[1] + tot[2]) / max(won, 1):,.0f} tokens for each. Calls without an answer: {', '.join(f'{v} {k}' for k, v in lost.most_common()) or 'none'}.", "")

say("## What the rules decided", "", "Every action passes the policy check. Counted over the runs above; the example is a line in `traces/`.", "")
cnt, ex = collections.Counter(), {}
snap = next(r for r in team if r.name == F["snapshot"])
for r in team:
    for t in r.trace:
        if t["kind"] == "policy":
            k = (t["data"]["action_kind"], t["data"]["tier"], t["data"]["rule"])
            cnt[k] += 1
            if r is snap:
                ex.setdefault(k, t["id"])
TIER = {"act": "acts", "tell": "acts and reports", "wait": "waits for the owner", "never": "refused"}
table(["Action", "Decision", "Rule", "Times", "Example (trace id)"], [[k[0], TIER[k[1]], k[2], v, ex.get(k, "")] for k, v in sorted(cnt.items())])

text = "\n".join(out).rstrip() + "\n"
target = ROOT / "RESULTS.md"
if "--check" in sys.argv:
    same = target.exists() and target.read_text(encoding="utf-8") == text
    sys.exit(print("RESULTS.md matches the files" if same else "RESULTS.md differs from the files") or (0 if same else 1))
target.write_text(text, encoding="utf-8")

# memory at the end of each week, and the traces, from one run
for d in ("memory", "traces"):
    shutil.rmtree(ROOT / d, ignore_errors=True)
    (ROOT / d).mkdir()
for w in (t["data"] for t in snap.trace if t["kind"] == "week_over"):
    by = collections.defaultdict(list)
    for e in w["entries"]:
        by[e["scope"], e["subject"]].append(e)
    lines = [f"# Memory at the end of week {w['week']}", "", f"Run `{snap.name}`. {w['won']} pilots ordered; the forecast was: {w['forecast']}.", ""]
    for scope, title in (("business", "What the business learned"), ("system", "About our own work"), ("promise", "Promises we made"), ("person", "People")):
        lines += [f"## {title}", ""]
        for (sc, sub), es in sorted(by.items()):
            if sc == scope:
                lines += [f"**{sub}**", "", *(f"- {e['key']}: {e['text']} (from {e['source']}, {str(e['at'])[:10]})" for e in es), ""]
    (ROOT / "memory" / f"week-{w['week']}.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
reports = [t["data"]["text"] for t in snap.trace if t["kind"] == "owner_report"]
(ROOT / "traces" / "owner-reports.md").write_text("# What the owner read at the end of each week\n\n" + "\n\n---\n\n".join(reports) + "\n", encoding="utf-8")
for n in ("trace.jsonl", "costs.jsonl", "conversations.md"):
    shutil.copy(ROOT / "runs" / snap.name / n, ROOT / "traces" / n)
(ROOT / "traces" / "README.md").write_text(f"# Traces of run `{snap.name}`\n\n`trace.jsonl`: one line for each event, agent answer, rule decision, action and market call, in order; `id` is the line's number.\n"
    "`costs.jsonl`: one line for each model call. `conversations.md`: every mail, as the companies saw it. `owner-reports.md`: the owner's page for each week.\nThe same files for every other run are in `runs/`.\n", encoding="utf-8")
print(text[:3500])
