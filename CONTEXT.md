# What each agent sees

Every agent's recipe is its file in `registry/agents/`: which parts, in which order, and the most tokens for each. `context.py` builds it. Each accepted answer in `traces/trace.jsonl` carries the size of every part before cutting (`context_wanted`), after cutting (`context_tokens`), and the names of the parts that were cut (`cut`). A refused answer (`agent_retry`) carries the reason and the answer instead. The trace keeps sizes, not the full text. The agent's instructions, and the correction it gets on a second try, come on top of these budgets. The largest sizes against their budgets are in [RESULTS.md](RESULTS.md), "Context sizes".

## One source for each shared fact

| Fact | Its only source | Read when |
|---|---|---|
| Price, delivery days, terms, claims, limits | the product's entry, with the owner's changes on top | at every call, and again just before sending |
| A price agreed with one person | the owner's approval | same |
| Rules | the owner's entry | same |
| Stage, stop, who answered last | the contact's record | same |
| Promises | their own records, written from the replies and offers we sent | when we answer that person, and when the second reader checks the answer |
| Public facts about a company | the contact's record, as the market gave it (part `company`) | at every call |
| What they told us | memory, each with its source and date | same |

One exception: research also notes useful public facts in memory, marked "public profile". They are copies. If the profile changes later, the copy stays until research writes it again.

No agent hands text to another agent. One leaves a record, the program gives it to the next. So a wrong price has one place where it can come from.

## The parts

| Agent | Parts |
|---|---|
| lead | goal, pipeline counts, results so far, companies due |
| research | products (offer and fit), the company's public facts, their mail if they wrote first, memory |
| outreach | the open slots, one product, one company, memory, the owner's edits of earlier drafts |
| conversation | rules, one product, company, **promises**, memory, what the client's team told us, the owner's edits, the thread |
| checker | product, company, memory, **promises**, what the client's team told us, their mail, the draft |
| pilot | product, company, memory, the thread |
| needs | product with its limits, their answer to our question |
| confirm | product, their answer to the price we named |
| second_look | their mail (up to 12,000 characters), our question, their answer. An answer that says no more than "go by my mail" is left out, because it made the model overlook what the mail left open |
| has_come | today's date and week, their mail, their answer in numbered sentences |
| all_come | today's date and week, their answer, and only the sentences of the mail that code has checked. Not the mail |
| intake | products, the owner's message |

## When a thread gets too long

The newest mails stay whole, four at most and as far as 2,500 tokens allow. One mail gets up to 900 tokens, with its beginning and end kept. Older ones shrink to 160 characters, then drop out, with a line saying how many are missing. The last words of the newest mail are always there.

Promises and facts are separate records, so they do not disappear with old mails. Their lists have a limit too, 400 tokens each: when it is full, the oldest are left out and a line says how many.

We tested it with 16 long mails and two promises deep in the oldest ones, and then asked what we had agreed (`scripts/measure_promises.py`): with the promises list both were named 3 of 5 times, without it 0 of 5. In the two misses the promises were in the context, but the answer did not use them: once we sent the client's own question back, once the standard text went out. An early try showed that the second reader did not see the promises and rejected true answers. It sees them now. This test puts the promises in by hand: it shows that they are kept, not that they are noticed. Noticing is code that reads "I will ..." in the mail that went out (`test_promises_are_read_from_the_mail_that_went_out`).

## Text from strangers

Mail is marked as information from a stranger. Hidden parts, such as comments in the mail's code, are cut out before any agent reads them, and the owner is told. If an agent still follows an instruction, the rules hold it back: a test uses an agent that obeys (`test_an_agent_that_misbehaves_is_held_back`).

## Memory

Three scopes: about a **person**, about our own **work**, and about the **business**. Promises are kept as a fourth list for each person.

- **Replace.** A new fact with the same person and key replaces the old one. The old one stays, marked with what replaced it. The agent names the key: when it picks another name for the same thing, both facts stay, each with its date.
- **Forget.** On request, everything about that person goes from memory, mails, actions, events and traces. What stays is their id and "stop", so that nobody writes to them again, and which other contacts belong to the same company. Company p17 in our market asks for this after our first mail. In `handin-1` it did: `memory/week-1.md` names p17 under "Forgotten this week".
- **Weekly.** `memory/week-1.md` to `week-4.md` show what was known at the end of each week.

Known gaps are in [CLAIMS.md](CLAIMS.md).
