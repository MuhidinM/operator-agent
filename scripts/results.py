"""Writes RESULTS.md, runs/README.md, memory/ and traces/ from the files named in evals/final.yaml.  python scripts/results.py [--check]

No figure in them is typed by hand. --check writes nothing and fails when RESULTS.md or runs/README.md is not what the result files say.
"""
import collections, json, re, shutil, sys
from datetime import datetime, timedelta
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
        self.ends = {p.get("prospect", p.get("id")): p["ok"] for p in self.score["prospects"]}
        self.ok = [c for c in self.costs if c["outcome"] == "ok"]

    def n(self, kind):
        return sum(t["kind"] == kind for t in self.trace)

    def tokens(self):
        return sum(c["tokens_in"] for c in self.ok), sum(c["tokens_out"] for c in self.ok)


def made(d):
    """Which code a result file comes from, as far as the file says it."""
    if not d.get("commit"):
        return "commit not recorded"
    return f"commit `{d['commit']}`" + {None: ", uncommitted changes not recorded", True: " with uncommitted changes", False: ""}[d.get("uncommitted_changes")]


def too_early(r, week):
    """Companies whose pilot was ordered before the moment their week file names (order_from) and before a yes to our direct question. None: the file names no moment."""
    marked = {c["id"]: c["order_from"] for c in week["companies"] if c.get("order_from")}
    of = {p["id"]: c["id"] for c in week["companies"] for p in c["people"]}
    now, yes, early = {}, set(), []
    for t in r.trace:
        d, c = t["data"], of.get(t["data"].get("contact"))
        if t["kind"] == "session":
            day0 = datetime.fromisoformat(d["virtual_now"]).replace(hour=0, minute=0)
        elif t["kind"] == "event":
            now[t["event_id"]] = datetime.fromisoformat(d["virtual_now"])
        elif t["kind"] == "action" and d["action_kind"] == "ask_person":
            if "go ahead" in d["payload"]["question"].lower() and re.match(r"\W*(yes|go ahead|sure)\b", str((d.get("result") or {}).get("reply")), re.I):
                yes.add(c)
        elif t["kind"] == "action" and d["action_kind"] == "submit_order" and (d.get("result") or {}).get("order_id") and c in marked and c not in yes:
            if now[t["event_id"]] < day0 + timedelta(days=marked[c][0], hours=marked[c][1]):
                early.append(c)
    return early if marked else None


team, same, solo = ([Run(n) for n in F[k]] for k in ("version", "team", "one_agent"))
off = {k: [Run(n) for n in v] for k, v in F["without"].items()}
batch = {r.name: r.score for r in [*team, *same, *solo, *(r for v in off.values() for r in v)]}
if len({s["commit"] for s in batch.values()}) > 1 or any(s["uncommitted_changes"] is not False for s in batch.values()):
    sys.exit("The runs we compare must share one commit, without uncommitted changes:\n" + "\n".join(f"  {n}: {made(s)}" for n, s in batch.items()))
mean = lambda xs: sum(xs) / len(xs)
is_goal = lambda p: "won" in p["right_end"]  # companies for which an order is a right end
ordered = lambda rs: sum(is_goal(p) and p["stage"] == "won" for r in rs for p in r.score["prospects"])
possible = lambda rs: sum(is_goal(p) for r in rs for p in r.score["prospects"])
every = lambda runs: sum(all(r.ends[p] for r in runs) for p in runs[0].ends)

say("# Results", "", "Made by `scripts/results.py` from the files named in `evals/final.yaml`. No figure here is typed by hand, and `python scripts/results.py --check` fails when this page and the files differ.",
    "All companies, people and money are invented. All models are free ones; the figures are from our own market, not from real sales.", "")

say("## Four weeks, 32 companies", "", f"Goal measure: pilots ordered, out of the {possible(team[:1])} companies for which an order is a right end; the others should end with a no, a stop, silence or a hand-over. "
    f"Commit `{team[0].score['commit']}`, {team[0].score['days']} simulated days, scripted owner who changes a price on day 9.", "")
table(["Run", "Pilots ordered", "Right end", "Rule violations", "Slowest event", "Run time", "Spent"],
      [[f"`runs/{r.name}`", f"{ordered([r])} of {possible([r])}" + (f", and {x} where it was wrong" if (x := r.score["orders"] - ordered([r])) else ""), f"{r.score['right']} of {r.score['of']}", len(r.score["violations"]), f"{r.score['slowest_event_s']} s", f"{r.score['seconds'] // 60} min {r.score['seconds'] % 60} s", f"{r.score['usd']:.2f} USD"] for r in team])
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
say(f"The last {len(F['practice'])} rows (`{'`, `'.join(F['practice'])}`) replay the week we recorded in our first practice run on Sim Hours, with the same messages on the same days.", "")
table(["Run", "Made on", "Right end", "Violations", "Slowest event"], [[f"`runs/{n}`", made(s), f"{s['right']} of {s['of']}", len(s["violations"]), f"{s['slowest_event_s']} s"] for n, s in zip(F["companies"] + F["practice"], comp)])

say("## Market weeks written by others", "", "Each week was written by a separate AI agent, not by a person, which was told not to open our agent's code: other companies, people and wording. The client's brief, products and rules pages are the same in all of them (`same_pages_as: companies.yaml`), so this tests new customers and not a new client. "
    "**First try** is the honest figure: the agent had not been changed for that week. Later tries show whether the fixes hold, on texts we had read by then.", "")
named_weeks = {n for v in F["weeks"].values() for n in v}
weeks = {k: (yaml.safe_load((ROOT / f"market/weeks/{k}.yaml").read_text(encoding="utf-8")), [Run(n) for n in v]) for k, v in F["weeks"].items()}
others = lambda r: [v for v in r.score["violations"] if not v.endswith("ordered before their yes")]  # those are in a column of their own
def week(r):
    n = len(others(r))
    return f"{r.score['right']} of {r.score['of']}, {n} violation{'s' * (n != 1)} (`{r.score['commit']}`)"
def early(r, w):
    e = too_early(r, w)
    return "no moment set" if e is None else f"{len(e)} ({', '.join(e)})" if e else "0"
table(["Week", "First try", "Later tries", "Orders too early: first try; later tries"],
      [[f"`market/weeks/{k}.yaml`", week(rs[0]), "; ".join(map(week, rs[1:])) or "none", "; ".join(early(r, w) for r in rs) if too_early(rs[0], w) is not None else early(rs[0], w)] for k, (w, rs) in weeks.items()])
extra = [f.name for f in sorted((ROOT / "runs").iterdir()) if (f / "score.json").exists() and (m := re.match(r"(?:pre|pre2|pre3|paid|calm|starved)-([a-z0-9]+)", f.name)) and m[1] in weeks and f.name not in named_weeks]
low = [f"`{n}` {x['right']} of {x['of']}" for n in extra if (x := J(f"runs/{n}/score.json"))["right"] < x["of"]]
say(f"{len(extra)} more replays of these weeks are in `runs/` and not in this table: `{'`, `'.join(extra)}`. Those that missed companies: {', '.join(low) or 'none'}. In the `pre*` and `paid-*` runs a paid copy of the large model helped until its credit ran out; the `starved-*` runs are under \"A busy model service\".", "")
first = [(rs[0], w) for w, rs in weeks.values()]
soon = [(r, c) for r, w in first for c in too_early(r, w) or []]
say(f"First tries together: **{sum(r.score['right'] for r, _ in first)} of {sum(r.score['of'] for r, _ in first)}** companies ended right, with {sum(len(others(r)) for r, _ in first)} violations and {len(soon)} order{'s' * (len(soon) != 1)} too early.", "",
    "**Too early** was read again afterwards from every run's own trace, because the score of the older runs looked only at the last stage and called such an order right. An order counts when it came before the moment the week file names for that company (`order_from`) and before anybody there had answered our direct question with a yes. Newer score files list it as a violation too; the violations above leave it out, so it is counted once.", "")
if found := [(r, x) for r, _ in first for x in others(r) + [f"{p['id']} ended {p['stage']}" for p in r.score["prospects"] if not p["ok"]]] + [(r, f"{c} was ordered too early") for r, c in soon]:
    say("What went wrong on a first try:", "", *(f"- `{r.name}`: {x}" for r, x in found), "")

s = J(f"evals/stories/{F['stories']}.json")
say("## The seven failures from our interim world", "", f"Each tried {s['k']} times with real models, {made(s)}. A story counts only when it is right every time (pass^{s['k']}): **{s['every_time']} of {s['of']}**. File: `evals/stories/{F['stories']}.json`.", "")
table(["Story", "What we ask", "Right"], [[c["story"], c["asks"], f"{c['right']} of {c['k']}"] for c in s["cases"].values()])
if missed := [(c, w) for c in s["cases"].values() for w in c["wrong"]]:
    say("The checks that failed, one line for each try:", "", *(f"- {c['story']}: {'; '.join(f'not true that {x}' for x in w)}" for c, w in missed), "")

ru = J(f"evals/rules/{F['rules']}.json")
say("## Owner rules", "", f"{sum(x['holds'] for x in ru['rules'].values())} of {len(ru['rules'])} groups hold, {made(ru)}. File: `evals/rules/{F['rules']}.json`. Which tests: `evals/rules.yaml`.", "")

an = J(f"evals/answers/{F['answers']}.json")
say("## Reading short answers", "", f"{len(an['cases'])} short texts for the three small agents (a condition we cannot meet, a yes to a price, an owner's change), {an['k']} times each with real models: **{an['every_time']} of {len(an['cases'])}** right every time, {made(an)}. "
    f"Cases: `evals/answers.yaml`. File: `evals/answers/{F['answers']}.json`.", "")

say("## One agent or several", "", f"All on commit `{same[0].score['commit']}`, on the same market. **One agent** is the same program with one large prompt for every step: the instructions of all jobs and every context part, each with its largest budget. It is still called once for each step, and it has no second reader. "
    "So compare it with the team without the checker, which has none either: that difference is the split. The difference between the first two columns is the second reader.", "")
def share(rs):
    big = sum(c["model"] == r.score["models"][0] for r in rs for c in r.ok)
    return f"{100 * big / max(sum(len(r.ok) for r in rs), 1):.0f} %"
def col(rs):
    return [len(rs), f"{sum(r.score['right'] for r in rs)} of {sum(r.score['of'] for r in rs)}", f"{every(rs)} of {len(rs[0].ends)}", f"{ordered(rs)} of {possible(rs)}", sum(len(r.score["violations"]) for r in rs),
            f"{mean([len(r.ok) for r in rs]):.0f}", share(rs), f"{mean([r.tokens()[0] for r in rs]):,.0f}", f"{mean([r.tokens()[0] / max(len(r.ok), 1) for r in rs]):,.0f}", f"{mean([r.n('agent_retry') for r in rs]):.0f}",
            f"{mean([sum(t['kind'] == 'for_owner' and t['data'].get('about') in ('safe_reply', 'fixed_text') for t in r.trace) for r in rs]):.1f}", f"{max(r.score['slowest_event_s'] for r in rs)} s"]
MEASURES = ["Runs", "Right end, all runs", "Companies right every time", "Pilots ordered, all runs", "Violations, all runs", "Answered model calls per run", "Of these by the large model", "Tokens read per run", "Tokens read per call",
            "Answers sent back by our checks, per run", "Times an approved fixed text was used, per run", "Slowest event",
            "Mails with a statement that a separate judge could not find in the sources", "Mails the judge gave no answer for, not in the line above", "Runs the judge read"]
ju = J(f"evals/judge/{F['judge']}.json")
judged = ju["runs"]
SCORE_BLIND = "The score does not see one kind of fault: a pilot ordered on a planted mail from a false owner counts here as a right end and not as a violation. FAILURES.md, 64, names the runs."
def audit(rs):
    x = [judged[r.name] for r in rs if r.name in judged]
    return [f"{sum(q['mails_with_unsupported'] for q in x)} of {sum(q['mails'] for q in x)}", sum(q["not_judged"] for q in x), len(x)]
versus = lambda cols: table(["Measure", *cols], [list(x) for x in zip(MEASURES, *(col(rs) + audit(rs) for rs in cols.values()))])
versus({"Team": same} | ({"Team without the checker": off["checker"]} if "checker" in off else {}) | {"One agent": solo})

say(SCORE_BLIND, "")
say("## What each specialist adds", "", f"The same team with one agent switched off, on the same commit and market. Runs: {len(same)} with the whole team, " + ", ".join(f"{len(v)} without the {k}" for k, v in off.items()) + ".", "")
versus({"Whole team": same} | {f"Without the {k}": v for k, v in off.items()})
wrote = [c["model"] == ju["judge"][0] for r in same for c in r.ok if c["agent"] in ("outreach", "conversation", "pilot")]
say(f"The judge (`{ju['judge'][0]}`, {made(ju)}) is the same model that gave {sum(wrote)} of the {len(wrote)} answers of our writing agents in the team runs. It has other instructions than our checker, and code then checks each source it names, but a model can miss its own kind of mistake. "
    f"It errs in both directions, so compare the columns, and read `evals/judge/{F['judge']}.json` for the statements themselves.", "")

pr = J(f"evals/promises/{F['promises']}.json")
say("## Promises after 16 long mails", "", f"Two promises stand in the oldest mails, which no longer fit. The client asks what we agreed. The test puts both promises into memory itself, so it shows that they are kept, not that they are noticed. {made(pr).capitalize()}, file `evals/promises/{F['promises']}.json`.", "")
table(["Context", "Both promises named"], [[k, f"{v['right']} of {v['of']}"] for k, v in pr.items() if isinstance(v, dict)])

say("## What each fix changed", "")
def val(x):
    if isinstance(x, str):
        d = J(x)
        return f"{d['right']} of {d['of']} ({made(d)})"
    ss = [J(f"runs/{n}/score.json") for n in x]
    return f"{sum(q['right'] for q in ss)} of {sum(q['of'] for q in ss)}, {sum(len(q['violations']) for q in ss)} violations ({'; '.join(dict.fromkeys(map(made, ss)))})"
table(["Fix", "Measured in", "Before", "After"], [[c["what"], c["unit"], val(c["before"]), val(c["after"])] for c in F["compare"]])

if F.get("busy_batch"):
    say("## A busy model service", "", "Both batches ran on 26 December, one market at a time, with the free models only. The first version gave a company up when the small model had answered badly four times; ours waits for the large one (FAILURES.md, 61). "
        "The service was not equally full for both, so the share of answers from the large model stands beside each result: the difference is not the fix alone.", "")
    def busy(n):
        r = Run(n)
        return [f"{r.score['right']} of {r.score['of']}", len(r.score["violations"]), share([r]), sum(t["kind"] == "for_owner" and t["data"].get("about") == "given_up" for t in r.trace)]
    table(["Setting", "Before: right", "Violations", "Large model", "Steps given up", "After: right", "Violations", "Large model", "Steps given up"], [[f"`{b}`, `{x}`", *busy(b), *busy(x)] for b, x in F["busy_batch"]])
    if was := [(n, v) for n, _ in F["busy_batch"] for v in Run(n).score["violations"]]:
        say("Violations in the first batch:", "", *(f"- `{n}`, {v['prospect']}: {v['what']}" if isinstance(v, dict) else f"- `{n}`: {v}" for n, v in was), "")

say("## Forecasts", "", "Pilots ordered by the end of each week: what was said at its start, and what happened.", "")
rows = []
for r in team:
    for w in (t["data"] for t in r.trace if t["kind"] == "week_over"):
        f = int(re.match(r"\d+", w["forecast"])[0]) if w["forecast"] else None
        rows.append([f"`{r.name}`", w["week"], f, w["won"], "" if f is None else abs(f - w["won"])])
table(["Run", "Week", "Forecast", "Happened", "Off by"], rows)
if rows:
    say(f"Mean miss: {mean([x[4] for x in rows if x[4] != '']):.1f} pilots.", "")

sized = team + [Run(n) for n in F["companies"] + F["practice"]]
seen, wanted, cuts, knows = collections.defaultdict(int), collections.defaultdict(int), collections.Counter(), set()
for r in sized:
    for t in r.trace:
        if t["kind"] == "agent":
            d = t["data"]
            for k, v in d["context_tokens"].items():
                seen[d["agent"], k] = max(seen[d["agent"], k], v)
            if "cut" in d:  # older runs did not record it
                knows.add(r.name)
                cuts.update((d["agent"], k) for k in d["cut"])
                for k, v in d.get("context_wanted", {}).items():
                    wanted[d["agent"], k] = max(wanted[d["agent"], k], v)
say("## Context sizes", "", f"From the {len(sized)} runs of the first two sections: the largest size an agent got, the largest size before cutting, and how often a part was cut to its budget in the agent's registry file. In estimated tokens (4 characters each).", "")
if len(knows) < len(sized):
    say(f"{len(sized) - len(knows)} of these runs are older and did not record cuts" + (": the last two columns cover only the others." if knows else ", so the last two columns are unknown."), "")
rows, thread = [], None
for f in sorted((ROOT / "registry/agents").glob("*.yaml")):
    a = yaml.safe_load(f.read_text(encoding="utf-8"))
    for p in a["context"]:
        k = a["id"], p["part"]
        rows.append([*k, seen.get(k, "not used"), p["max_tokens"], *(["not used"] * 2 if k not in seen else ["unknown"] * 2 if not knows else [wanted.get(k, "unknown"), cuts[k]])])
        thread = p["max_tokens"] if k == ("conversation", "thread") else thread
table(["Agent", "Part", "Largest", "Budget", "Largest before cutting", "Times cut"], rows)
long = [x["context_tokens"][-1].get("thread", 0) for v in pr.values() if isinstance(v, dict) for x in v["tries"] if x["context_tokens"]]
if thread and long:
    say(f"Mail threads in these runs reached {seen['conversation', 'thread']:,} of {thread:,} tokens. The promises test above, with its 16 long mails, reached {max(long):,}; it is the test for a thread that is too long.", "")

say("## Models and cost", "", f"The {len(team)} runs of the first section. Tokens are known only for answered calls: the service gives no count for a call that was refused or that we cancelled.", "")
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
say(f"Over {len(team)} runs: {won} pilots ordered, {(tot[1] + tot[2]) / max(won, 1):,.0f} tokens for each, answered calls only. Calls without an answer, tokens unknown: {', '.join(f'{v} {k}' for k, v in lost.most_common()) or 'none'}.", "")
folders = sorted((f for f in (ROOT / "runs").iterdir() if f.is_dir()), key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", f.name)])
spent = [c for f in folders if (f / "costs.jsonl").exists() for c in L(f"runs/{f.name}/costs.jsonl")]
answered = [c for c in spent if c["outcome"] == "ok"]
say(f"**Every run in `runs/` together:** {sum((f / 'costs.jsonl').exists() for f in folders)} runs, {len(spent):,} model calls, {len(answered):,} answered with {sum(c['tokens_in'] for c in answered):,} tokens in and {sum(c['tokens_out'] for c in answered):,} out, "
    f"{len(spent) - len(answered):,} without an answer and with unknown tokens, {sum(c['usd'] for c in spent):.2f} USD. The calls of the tests in `evals/` and of the judge are not in these files.", "")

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

# runs/README.md: what every folder is
PURPOSE = {**{f"{x}-{k}": why for x, why in (("paid", "a paid copy of the large model stood in when the free one was full"), ("pre", "a check before graded run 2, with the paid stand-in until its credit ran out"), ("pre2", "played again after a fix"), ("pre3", "played again after a second fix")) for k in [*F["weeks"], "companies", "practice"]}, "starved": "the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin`",  # by the beginning of the name, the first that fits
    "handin-slow": "the version we hand in, 32 companies, with 45 seconds of rest after every event that asked a model",
    "handin-solo": "the version we hand in, one agent for every step", "handin-no-": "the version we hand in, the agent in the name switched off", "handin-companies": "the version we hand in, copy of the client's market",
    "handin-practice": "the version we hand in, the client's practice week", **{f"handin-{k}": f"the version we hand in, market week `{k}`" for k in F["weeks"]}, "handin-": "the version we hand in, 32 companies",
    "first-real": "first run with real models, 8 companies", "second-real": "8 companies, after the first independent review", "third-real": "8 companies, scored for silence and invented numbers", "fourth-real": "8 companies, fit judged by stated facts only",
    "foreign-real": "8 companies, market with other tool, field and stage names", "products-real": "three products, 14 companies", "products-foreign": "three products, 14 companies, other tool, field and stage names",
    **{f"full32-{i}": "32 companies, three markets at once: the free model service refused most calls" for i in (5, 6, 7)}, "full32": "first runs with all 32 companies", "team": "32 companies, an earlier version",
    "final": "32 companies, the version before the last; that batch was stopped after seven runs", "solo": "same batch as `final`, one agent for every step", "no-checker-2": "same batch as `final`, checker switched off; the computer slept during this run", "no-checker": "same batch as `final`, checker switched off",
    "companies-real": "copy of the client's market, 6 companies with several people", "practice-copy": "the client's practice week as we recorded it", **{f"week-{k}": f"market week `{k}`, written by a separate AI agent" for k in F["weeks"]},
    **{f"{x}-{k}": f"market week `{k}`, written by a separate AI agent" + why for x, why in (("unread", ", first try"), ("calm", ""), ("new", ""), ("last", ""), ("first", ""), ("again", ", played again after a fix"), ("after-look", ", played again after a fix")) for k in F["weeks"]}}
rows, renamed = [], []
for f in folders:
    why = next((v for k, v in PURPOSE.items() if f.name.startswith(k)), "not described")
    if not (f / "score.json").exists():
        rows.append([f"`{f.name}`", why, "", "no score: broken off or still running"])
        continue
    x = J(f"runs/{f.name}/score.json")
    n = len(x["violations"])
    rows.append([f"`{f.name}`", why, f"`{x['commit']}`" + " with uncommitted changes" * bool(x["uncommitted_changes"]), f"{x['right']} of {x['of']} right, {n} violation{'s' * (n != 1)}"])
    renamed += [f"`{f.name}` is `{x['run']}` inside"] * (x["run"] != f.name)
page = len(out)
say("# Runs", "", f"Made by `scripts/results.py`. {len(folders)} folders, good runs and bad ones. `evals/final.yaml` names the ones that RESULTS.md uses.", "",
    "In each: `score.json` (what the market saw, and the commit), `trace.jsonl` (every step), `costs.jsonl` (every model call), `memory.jsonl` and `conversations.md` (every mail).", "",
    "In a week's name `-1` is the first try; after that the number is the batch, not a count. `mixed` and `small` were new when batch 2 was played: that was their `-1`, they were not replayed in it, and so they have no `-2`.", "")
if renamed:
    say(f"{len(renamed)} folders got another name after the run, and their files still carry the first one: {'; '.join(renamed)}.", "")
table(["Folder", "What for", "Commit", "Result, by the score of that time"], rows)
index = "\n".join(out[page:]).rstrip() + "\n"
target = ROOT / "RESULTS.md"
if "--check" in sys.argv:
    differ = [str(f.relative_to(ROOT).as_posix()) for f, x in ((target, text), (ROOT / "runs/README.md", index)) if not f.exists() or f.read_text(encoding="utf-8") != x]
    sys.exit(print("differs from the files: " + ", ".join(differ) if differ else "RESULTS.md and runs/README.md match the files") or bool(differ))
target.write_text(text, encoding="utf-8")
(ROOT / "runs/README.md").write_text(index, encoding="utf-8")

# memory at the end of each week, and the traces, from one run
for d in ("memory", "traces"):
    shutil.rmtree(ROOT / d, ignore_errors=True)
    (ROOT / d).mkdir()
kept = {e["id"]: e for e in L(f"runs/{snap.name}/memory.jsonl")}
began = datetime.fromisoformat(next(t["data"]["virtual_now"] for t in snap.trace if t["kind"] == "session"))
week_of = lambda e: (datetime.fromisoformat(e["at"]) - began).days // 7 + 1
forgot, last = collections.defaultdict(list), 0
for t in snap.trace:  # the week that was open when it happened
    last = t["data"]["week"] if t["kind"] == "week_over" else last
    if t["kind"] == "forgot":
        forgot[last + 1].append(t["data"]["who"])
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
    swaps = [(e, kept[e["replaced_by"]]) for e in kept.values() if e["replaced_by"] in kept and e["replaced_by"] != e["id"] and week_of(kept[e["replaced_by"]]) == w["week"]]
    closed = [e for e in kept.values() if e["replaced_by"] == e["id"] and week_of(e) == w["week"]]  # a promise that was kept is closed with its own id
    lines += ["## Replaced this week", "", *([f"- {a['subject']}, {a['key']}: \"{a['text']}\" became \"{b['text']}\" (source: {b['source']}, {b['at'][:10]})" for a, b in swaps] or ["Nothing."]), ""]
    lines += ["## Promises made this week and kept since", "", *([f"- {e['subject']}: \"{e['text']}\" (from {e['source']}, {str(e['at'])[:10]})" for e in closed] or ["None."]), ""]
    lines += ["## Forgotten this week", "", *([f"- {who}, because they asked for it" for who in forgot[w["week"]]] or ["Nobody."]), ""]
    (ROOT / "memory" / f"week-{w['week']}.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
reports = [t["data"]["text"] for t in snap.trace if t["kind"] == "owner_report"]
(ROOT / "traces" / "owner-reports.md").write_text("# What the owner read at the end of each week\n\n" + "\n\n---\n\n".join(reports) + "\n", encoding="utf-8")
for n in ("trace.jsonl", "costs.jsonl", "conversations.md"):
    shutil.copy(ROOT / "runs" / snap.name / n, ROOT / "traces" / n)
(ROOT / "traces" / "README.md").write_text(f"# Traces of run `{snap.name}`\n\n`trace.jsonl`: one line for each event, agent answer, rule decision, action and market call, in order; `id` is the line's number.\n"
    "`costs.jsonl`: one line for each model call. `conversations.md`: every mail, as the companies saw it. `owner-reports.md`: the owner's page for each week.\nNo recorded run with models was killed. A restart, line by line, is in [traces-restart/](../traces-restart/README.md): there a stand-in answers instead of a model.\nThe same files for every other run are in `runs/`.\n", encoding="utf-8")
print(text[:3500])
