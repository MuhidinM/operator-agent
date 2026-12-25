"""Runs the tests behind every owner rule.  python scripts/run_rules.py <name>      Writes evals/rules/<name>.json. No model is needed."""
import json, re, subprocess, sys, tempfile, time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RULES = yaml.safe_load((ROOT / "evals/rules.yaml").read_text(encoding="utf-8"))
TEXT = {r["id"]: r for r in yaml.safe_load((ROOT / "registry/owners/selam.yaml").read_text(encoding="utf-8"))["rules"]}
if len(sys.argv) != 2:
    sys.exit(__doc__)
f = ROOT / "evals/rules" / f"{sys.argv[1]}.json"
if f.exists():
    sys.exit(f"{f} exists: every check gets its own name")
t0 = time.time()


def run(test):
    file, name = test.split("::")
    out = Path(tempfile.mkdtemp()) / "r.xml"
    subprocess.run([sys.executable, "-m", "pytest", "-q", f"tests/{file}.py::{name}", f"--junitxml={out}"], cwd=ROOT, capture_output=True)
    cases = ET.parse(out).getroot().findall(".//testcase") if out.exists() else []
    return test, {c.get("name"): "failed" if c.find("failure") is not None or c.find("error") is not None else "skipped" if c.find("skipped") is not None else "passed" for c in cases}


def count(cases, rule):
    """A test with one case for each rule, such as test_each_rule[...-R14], counts for a rule only with that rule's own cases."""
    expects = {n: m[1] for n in cases if (m := re.search(r"-(R\d+|default)\]$", n))}
    own = [x for n, x in cases.items() if n not in expects or expects[n] == rule]
    return {"cases": len(own), "passed": own.count("passed"), "skipped": own.count("skipped"), "failed": [n for n, x in cases.items() if x == "failed" and (n not in expects or expects[n] == rule)]}


tests = sorted({t for ts in RULES.values() for t in ts}, key=lambda t: "killed" not in t)
with ThreadPoolExecutor(6) as pool:
    done = dict(pool.map(run, tests))
git = lambda *x: subprocess.run(["git", *x], cwd=ROOT, capture_output=True, text=True).stdout.strip()
out = {"commit": git("rev-parse", "--short", "HEAD"), "uncommitted_changes": bool(git("status", "--porcelain", "-uno")), "seconds": round(time.time() - t0),
       "rules": {}}
for k, ts in RULES.items():
    got = {t: count(done[t], k) for t in ts}
    out["rules"][k] = {"text": TEXT.get(k, {}).get("text"), "holds": all(x["passed"] and not x["failed"] for x in got.values()), "tests": got}
f.parent.mkdir(parents=True, exist_ok=True)
f.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
print(sum(r["holds"] for r in out["rules"].values()), "of", len(RULES), "hold;", sum(map(len, done.values())), "cases;", [k for k, r in out["rules"].items() if not r["holds"]], out["seconds"], "s")
if n := sum(list(d.values()).count("skipped") for d in done.values()):
    print(n, "cases skipped: they need the two repositories the product claims come from (README, \"From earlier projects\")")
