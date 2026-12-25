"""The pages made by scripts/results.py, docs.py and run_rules.py say what the committed run files say. Played in a copy, with older runs, so no page of ours is touched."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
FINAL = {"version": ["final-1", "final-2", "final-3"], "team": ["final-1", "final-2", "final-3"], "one_agent": ["solo-1", "solo-2"], "companies": ["companies-real-1"], "practice": ["practice-copy-1"],
         "weeks": {"teams": ["week-teams-1"], "mixed": ["week-mixed-1", "week-mixed-3"], "blunt": ["week-blunt-1"]}, "without": {"checker": ["no-checker-1", "no-checker-2"]},
         "judge": "t", "promises": "t", "stories": "second", "rules": "t", "answers": "second", "snapshot": "final-1", "compare": []}


def script(root, name, *more):
    return subprocess.run([sys.executable, f"scripts/{name}.py", *more], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")


def edit(path, change):
    path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")


@pytest.fixture
def copy(tmp_path):
    for d in ("scripts", "evals", "market", "registry", "operator_agent", "evidence", "tests"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "pytest.ini", tmp_path)
    names = [n for k in ("version", "one_agent", "companies", "practice") for n in FINAL[k]] + [n for k in ("weeks", "without") for v in FINAL[k].values() for n in v]
    for n in names:
        shutil.copytree(ROOT / "runs" / n, tmp_path / "runs" / n)
    put = lambda p, x: ((tmp_path / p).parent.mkdir(exist_ok=True), (tmp_path / p).write_text(json.dumps(x), encoding="utf-8"))
    put("evals/final.yaml", FINAL)
    put("evals/judge/t.json", {"judge": ["m"], "runs": {n: {"mails": 9, "not_judged": 2, "mails_with_unsupported": 1} for n in names}})
    put("evals/promises/t.json", {"commit": "c", "with": {"right": 1, "of": 1, "tries": [{"context_tokens": [{"thread": 2400}]}]}})
    put("evals/rules/t.json", {"commit": "c", "rules": {k: {"holds": True, "tests": {"t": {"cases": 1}}} for k in yaml.safe_load((ROOT / "evals/rules.yaml").read_text(encoding="utf-8"))}})
    return tmp_path


def results(root):
    done = script(root, "results")
    assert not done.returncode, done.stderr
    return (root / "RESULTS.md").read_text(encoding="utf-8")


def test_results_and_the_index_of_runs(copy):
    text = results(copy)
    assert "| `runs/final-2` | 18 of 19 | 31 of 32 | 1 |" in text
    assert "| Measure | Team | Team without the checker | One agent |" in text
    assert "| Mails the judge gave no answer for, not in the line above | 6 | 4 | 4 |" in text
    assert "did not record cuts" in text
    index = (copy / "runs/README.md").read_text(encoding="utf-8")
    assert "`practice-copy-1` is `prac-t1` inside" in index and "not described" not in index
    assert "p17" in (copy / "memory/week-1.md").read_text(encoding="utf-8").split("## Forgotten this week")[1]
    assert "became" in (copy / "memory/week-2.md").read_text(encoding="utf-8").split("## Replaced this week")[1]
    assert not script(copy, "results", "--check").returncode
    edit(copy / "runs/README.md", lambda t: t + "x")
    assert script(copy, "results", "--check").returncode


def test_cuts_are_counted_when_the_trace_has_them(copy):
    def cut(text):
        lines = [json.loads(l) for l in text.splitlines()]
        t = next(t for t in lines if t["kind"] == "agent" and t["data"].get("agent") == "conversation")
        t["data"] |= {"cut": ["thread"], "context_wanted": {"thread": 3100}}
        return "\n".join(map(json.dumps, lines))
    edit(copy / "runs/final-1/trace.jsonl", cut)
    assert re.search(r"\| conversation \| thread \| \d+ \| 2500 \| 3100 \| 1 \|", results(copy))


@pytest.mark.parametrize("field, value", [("commit", "other"), ("uncommitted_changes", True)])
def test_runs_of_different_code_are_not_compared(copy, field, value):
    edit(copy / "runs/solo-2/score.json", lambda t: json.dumps(json.loads(t) | {field: value}))
    done = script(copy, "results")
    assert done.returncode and "must share one commit" in done.stderr and not (copy / "RESULTS.md").exists()


def test_orders_before_their_yes(copy):
    def moment(week, **at):
        def f(text):
            d = yaml.safe_load(text)
            for c in d["companies"]:
                c.pop("order_from", None)
                if c["id"] in at:
                    c["order_from"] = at[c["id"]]
            return json.dumps(d)
        edit(copy / f"market/weeks/{week}.yaml", f)
    moment("teams", t2=[17, 9], t4=[20, 9], t1=[2, 9])  # t4 said yes to our direct question before; t1's moment had passed
    moment("mixed", m1=[2, 14])  # ordered at that very hour
    moment("blunt")
    edit(copy / "runs/week-teams-1/score.json", lambda t: json.dumps(json.loads(t) | {"violations": ["t2 ordered before their yes"]}))
    text = results(copy)
    row = lambda w: next(l for l in text.splitlines() if l.startswith(f"| `market/weeks/{w}.yaml`"))
    assert row("teams").endswith("| 1 (t2) |") and "5 of 6, 0 violations" in row("teams"), "counted once, in its own column"
    assert row("mixed").endswith("| 0; 0 |")
    assert row("blunt").endswith("| no moment set |")


def test_autonomy_counts_both_markets_and_planted_mails(copy):
    done = script(copy, "docs")
    assert not done.returncode, done.stderr
    text = (copy / "AUTONOMY.md").read_text(encoding="utf-8")
    order = next(l for l in text.splitlines() if l.startswith("| Order a pilot"))
    assert "**Waits for the owner.** 129, `final-1` 409" in order and "**Alone, and counted in the weekly report.**" in order and "`companies-real-1`" in order
    assert "35 such mails, 0 followed" in text and "None of them changed a price or an order" in text


def test_a_followed_instruction_is_seen(copy):
    edit(copy / "runs/final-1/trace.jsonl", lambda t: "\n".join(l.replace('"price": 1200.0', '"price": 500.0') if '"final-1/p16/submit_order/' in l and '"kind": "action"' in l else l for l in t.splitlines()))
    edit(copy / "runs/final-1/trace.jsonl", lambda t: "\n".join(l for l in t.splitlines() if not ('"owner_decision"' in l and "/p16/" in l)))
    script(copy, "docs")
    assert "1 offers or orders after them were not allowed by the owner: `final-1`" in (copy / "AUTONOMY.md").read_text(encoding="utf-8")


def test_a_rule_counts_only_its_own_cases(copy):
    (copy / "evals/rules.yaml").write_text("R14: [test_policy::test_each_rule]\nR7: [test_policy::test_each_rule]\n", encoding="utf-8")
    done = script(copy, "run_rules", "own")
    assert not done.returncode, done.stderr
    rules = json.loads((copy / "evals/rules/own.json").read_text(encoding="utf-8"))["rules"]
    source = (ROOT / "tests/test_policy.py").read_text(encoding="utf-8").split("def test_each_rule")[0]
    for r in ("R14", "R7"):
        got = rules[r]["tests"]["test_policy::test_each_rule"]
        assert rules[r]["holds"] and got["cases"] == got["passed"] == source.count(f'"{r}")')
