# Evals

Small tests with fixed cases, next to the whole market runs in [`runs/`](../runs/README.md). Give every measurement its own name: the rules check and the stories refuse a used one, the other scripts write over it.

| File or folder | Question | Made by |
|---|---|---|
| `final.yaml` | Which result files do RESULTS.md, AUTONOMY.md, `memory/` and `traces/` use? | by hand |
| `rules.yaml`, `rules/` | Does each owner rule hold when a test tries to break it? No model needed | `scripts/run_rules.py` |
| `stories/` | Do the seven failures from our interim world stay away? | `scripts/run_evals.py` |
| `answers.yaml`, `answers/` | Do the small agents read short answers right? | `scripts/measure_answers.py` |
| `fit/` | Does research choose the right product for each company? | `scripts/measure_fit.py` |
| `promises/` | Does a promise survive when its mail no longer fits? | `scripts/measure_promises.py` |
| `judge/` | Which statements in our mails stand in no source? | `scripts/judge_mails.py` |
| `load/` | How many calls at once do the free models take? | `scripts/measure_models.py` |

Newer files carry the `commit` and `uncommitted_changes`. Older ones in `answers/` and `fit/` lack one or both, and RESULTS.md says so. Where a script takes `--k` or `--n`, that is how often each case was tried. `every_time` counts cases that were right in all tries.

In `answers.yaml`, `says` is the text we show and the other fields are the right reading. The model calls of these tests are not in any `costs.jsonl`.
