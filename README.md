# Operator agent

A small team of AI agents that sells an owner's products by mail, under the owner's written rules, and asks when a rule says so.

It is for an owner with a good product and no sales team. The hard part is not writing mail. It is staying right for weeks: never writing to someone who said stop, never quoting an old price, never ordering a pilot twice, also after a crash or while the owner changes the rules.

**Everything here is simulated.** Companies, people, prices and orders are invented. Nothing sends real mail.

## Try it

You need Python 3.13.

```
python -m venv .venv
.venv\Scripts\activate     # Linux, Mac: source .venv/bin/activate
pip install -r requirements.txt
python scripts/run_market.py demo --no-models
python scripts/story.py demo p03
```

The third step plays four weeks with 14 invented companies in under a minute. It needs no key: a fixed stand-in answers instead of a model. The last one shows one company's story (p01 to p14 in this demo): what they wrote, what each agent proposed, what the rules said, what was sent.

With real models (free): copy `.env.example` to `.env`, add a key from build.nvidia.com, and run

```
python scripts/run_market.py my-run --env .env
```

The free service refuses about half of the calls when it is busy. `.env.example` names an optional paid stand-in: a simulated week with six companies cost us about half a cent to 1.2 cents.

All 32 companies take five to ten minutes. Our final runs used `--pause 15`, which is kinder to the free service, and took up to 40 minutes. `runs/my-run/` then holds the score, every mail, every decision and every model call.

## Where to look

| Question | Page |
|---|---|
| What does it sell, and what can it prove? | [OFFER.md](OFFER.md) |
| Which rules does it keep? | [RULES.md](RULES.md) |
| What may it do alone? | [AUTONOMY.md](AUTONOMY.md) |
| How is it built, and why several agents? | [ARCHITECTURE.md](ARCHITECTURE.md) |
| What does each agent see and remember? | [CONTEXT.md](CONTEXT.md) |
| How well does it work? | [RESULTS.md](RESULTS.md) |
| What went wrong? | [FAILURES.md](FAILURES.md) |
| What is not proven? | [CLAIMS.md](CLAIMS.md) |

## Make it yours

| To change | Edit | Code |
|---|---|---|
| The owner, the rules, who is known | `registry/owners/` | none |
| A product | `registry/products/` | none |
| An agent's job, context or budget | `registry/agents/` | none, unless the job is new |
| Names a market uses for its tools | `registry/world-map.yaml` | none for tools of a known kind |
| A new kind of rule | `policy.py` | one small function |

Three uses we built for: a studio selling fixed-price software work, the same studio selling through a task list instead of a delivery system, and a client whose rules and products arrive only when the work starts.

## Check it

```
python -m pytest                                  # all tests, no key needed, about four minutes
python scripts/run_rules.py my-check              # the tests behind each owner rule
python scripts/run_evals.py my-evals --env .env   # the seven failure stories, with real models
python scripts/run_market.py my-week --week blunt --env .env   # a week written by somebody who did not see the agent
python scripts/results.py --check                 # does RESULTS.md match the files?
python scripts/docs.py --check                    # do OFFER, RULES and AUTONOMY match the registry and traces?
```

A few cases are skipped on other computers: they compare our product claims with the two earlier repositories below.

## Connect it to a market

The agent answers five calls (describe, start_session, deliver, status, stop). `python -m operator_agent.relay --env .env` connects it to Sim Hours without a public address; it needs `RELAY_KEY` from the endpoint's page there. Nothing else in this README needs that key.

## Not ready for production

It runs on one computer with one database file. There is no screen for the owner, no login and no real mail account. The full list is in [CLAIMS.md](CLAIMS.md).

## From earlier projects

The handling of MCP messages, the SQLite pattern and the model fallback come from [verified-delivery-harness](https://github.com/MuhidinM/verified-delivery-harness). The product Model Cost Setup is built on [routed-harness](https://github.com/MuhidinM/routed-harness).
