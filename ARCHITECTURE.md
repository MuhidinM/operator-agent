# Architecture

**The agents propose, the program decides.** No agent holds a tool that can send, promise or order anything.

```mermaid
flowchart LR
  E[Event: new day, mail,<br>owner's decision, delivery news] --> S[(Saved first)] --> W[List of work]
  W --> C[Context for one agent] --> A[Agent proposes]
  A --> T{Text check, second reader}
  T --> P{Owner's rules, read now}
  P -->|allowed| R[(Action record)] --> M[Market tool] --> R
  P -->|owner decides| Q[Question to the owner] --> P
  P -->|refused| N[Note to the owner]
```

## Parts

| Part | File | What it does |
|---|---|---|
| Front door | `server.py`, `relay.py` | The five contract tools: describe, start_session, deliver, status, stop. A repeated event gets the first answer |
| Executor | `executor.py` | Saves the event, turns it into work, calls agents, carries out what is allowed. Work left after 45 seconds waits for the next event |
| Rules | `policy.py` | Reads the owner's rules, the price and the contact's state just before every action and every retry |
| Action record | `actions.py` | Writes each action down before it is done, under a key made from run, person, kind and purpose |
| Context | `context.py` | Builds what an agent sees from its registry file. See [CONTEXT.md](CONTEXT.md) |
| Registries | `registry/` | Owner and rules, products, agents, names of other markets' tools. All files, no code. Three products run from their entries; the code names none of them (`tests/test_products.py`), and every 32-company run of the version we hand in orders all three |
| Market adapter | `world.py`, `desk.py` | The only files that know a market's tool names |
| The client's market | `client_market.py`, `brief.py` | Reads the client's brief, asks people for hidden rules, and asks a buyer back before an order |
| Reading | `mailtext.py` | Cuts quoted and hidden text, finds stop words, conditions next to a yes, and promises |
| Models | `agents.py`, `llm.py` | Calls a model, checks the form of its answer, tries the smaller model when the larger one is slow or refused |
| Memory, traces, costs | `store.py` | One SQLite file |

## One agent or several

The first two rows and the checker were measured on the same commit and the same 32 companies, in turn ([RESULTS.md](RESULTS.md), "One agent or several"). The others are separate tests; each names its file.

| Agent | Its one job | Why it is separate | What we measured |
|---|---|---|---|
| all of them | Work split by job, instead of one agent with every instruction and no second reader | Each call reads only what its job needs | In 2 runs each: the team 63 of 64 right, the team without the checker 64 of 64, one agent 56 of 64. The one agent read about 4.9 times as many tokens a run as the team without the checker, the fair comparison |
| lead | Who goes first today | The day has room for 12 companies | No effect shown: 62 of 64 without it, 63 of 64 with it. It is asked only 2 times a run, and its first choice in `handin-1` was simply the list order (trace 8). It is the first agent we would take out |
| research | Which product fits, if any | It must quote the facts, and it sees all products | Right product 160 of 160 times in a separate test, commit not recorded (`evals/fit/32-quotes-2.json`). In `handin-1` our checks refused 37 of its 66 answers, and p10 was lost that way; in `handin-2` it chose the wrong product for one company (FAILURES.md, 63 and 66) |
| outreach | The first line of a mail | It sees one product only, so it cannot mix two | Not measured alone |
| conversation | Reads a mail and answers it | One agent for both, because the answer depends on the reading | Not measured against a split |
| checker | Looks for claims without a source | A writer does not see its own invention | No gain in how companies end: 64 of 64 without it, 63 of 64 with it, and 178 answered calls a run against 302. Without a second reader one mail named a client we never had (FAILURES.md, 67). What it does for the truth of the mails is in RESULTS.md, "What each specialist adds" |
| pilot | The mail when work is accepted or delivered | It may only repeat what the delivery team said | Not measured alone |
| second_look | Copies the words that are still open before a pilot is ordered | Word rules cannot tell a harmless "if" from a real condition. It must quote, so code can check it | On 60 fresh mails it held up 1 of 26 real orders and let 1 of 34 open ones through, against 15 and 4 for the word rules alone (`evals/second_look/README.md`) |
| has_come, all_come | When a buyer says "not before the fair is over": the first copies from their mail what shows that it is over, the second sees only the copy and names what it does not show | The one who finds the proof does not judge it | On 40 new cases none of the 20 that must wait was placed too early, and 13 of the 20 clear ones were freed (`evals/second_look/README.md`) |
| needs, confirm, intake | Read one answer or one message of the owner | A narrow question with a short answer | Short texts read right every time: needs 9 of 9, confirm 7 of 7, intake 1 of 3 (`evals/answers/handin.json`; CLAIMS.md, gap 21) |

The second look is asked only where the word rules hesitate, and only of the large model, because only that one was measured. Code keeps it from overruling a no, another price, a later day, a colleague who has to agree, or a newer mail.

Prices, forecasts, tiers, stop words and keys have one right answer, so code gives it. The lead's forecast stayed at 3 or 4 pilots in four runs that ended with 18 or 19; arithmetic replaced it.

## Exactly once, also after a crash

1. The event is saved before it is worked on.
2. The agent's answer is saved. A restart uses it and does not ask again.
3. The action is written as "about to do", with the exact text and its key, and then sent.
4. If the answer is lost, we look in the market for what happened, or send the same text with the same key. If neither is possible, no mail, order or booking is repeated, and the owner is told.

Tests kill the program at 11 points (`tests/test_week.py`). One kill and restart can be read line by line in [traces-restart/](traces-restart/README.md).

## Three markets, one program

Our own market has 32 invented companies, a scripted owner and faults that can be switched on. `market/foreign.py` is the same market with other names. `market/companies.py` copies the client's practice week, where a company has several people and rules must be asked for. The program finds out from the tools it is offered.

There, a person needs about 20 seconds to answer and calls are handled one by one, so questions stand in a line, the one an order hangs on first. The rules are checked again after the wait, directly before a call leaves, because a stop or a new price may have come in (FAILURES.md, 22 and 25).

## When the free model is full

First the free large model, then the same model at a paid service (off unless `MODEL_BACKUP` names it, with a cap), then the free small one. The small model misread mails that cannot be undone (FAILURES.md, 26 and 64), so a step that only it has answered badly waits for the large one (61). When a call is refused, the pause before the next grows, up to six seconds.

## What we would do differently

- **LangGraph** has checkpoints ready, but a paused step runs again from its start, so the action record would still be ours to write.
- **SQLite** serves one program on one computer. Two copies would need a shared database and a lock per contact.
- **The client's market has its own branches inside `executor.py`.** A third market with other habits would need them moved out first.
- **Work happens only while an event is open.** Simple and safe, but a busy morning is finished an event later.
