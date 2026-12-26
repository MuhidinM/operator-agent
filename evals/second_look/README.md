# Has the buyer really ordered?

The word rules in `mailtext.py` read a buyer's answer first. Where they hesitate, one more agent (`registry/agents/second_look.yaml`) copies the words that are still open on the buyer's side. This page shows why it may decide anything at all.

| File | What it is |
|---|---|
| `practice.json` | 80 invented mails (36 orders, 44 "not yet"), used while the instructions were written |
| `fresh.json` | 60 more (26 orders, 34 "not yet"), written by another agent and used once, after the instructions were final |
| `practice-large.json`, `fresh-large.json` | every answer of the model |
| `fresh-large-2.json` | the same 60 mails after two reviews had changed what the model gets to read (FAILURES 56, 57) |
| `practice-large-first-version.txt` | the summary and the wrong answers of the first version of the instructions |

| On the 60 fresh mails | "Not yet" read as an order | An order held up |
|---|---|---|
| Word rules alone (`scripts/word_rules_alone.py`) | 4 of 34 | 15 of 26 |
| Second look (`scripts/measure_second_look.py`) | 1 of 34 | 2 of 26 |
| Second look after the two reviews | 1 of 34 | 1 of 26 |

- The one wrong order, both times, is `fresh_36`: they name another price ($3,600). In the product the code checks the price itself, so the second look has no say in it.
- The orders held up are calls that the model never answered because it was busy. In the product the order then waits and is tried again.
- The first version of the instructions read 20 of 44 open practice mails as orders: "please go by my mail" in the answer drowned the open point in the mail. That answer is now left out, and the model first copies the sentences that matter.

**What this does not show.** The mails and the labels come from language models; a second one checked the labels without seeing them, no person did. The comparison of the word rules leaves out our price check and our look at newer mails.

## Has what they wait for happened? (26 December, agents `has_come` and `all_come`)

A buyer orders by mail, and when we ask back they say their usual sentence: "My yes comes by mail, not before the fair is over". `has_come` copies from the mail what shows that it is over, code checks the copy and the dates, `all_come` sees only the copied words and names what they do not show, and the second look reads the mail alone. All four must agree, otherwise the order is held and we ask once more, as before.

| Cases | Must wait: placed too early | Clear: placed | File |
|---|---|---|---|
| 53 practice cases, first wording | 0 of 38 | 2 of 15 | `when-practice-1.json` |
| the same, asked in smaller steps | **4 of 38** | 13 of 15 | `when-practice-2.json` |
| the same, with the second reader | 0 of 38 | 9 of 15 | `when-practice-3.json` |
| the same, second reader told our calendar | 0 of 38 | 11 of 15 | `when-practice-4.json` |
| 40 fresh cases on that version | 0 of 20 | 8 of 20 | `when-fresh-1.json` |
| both again, after an attack made the checks in code stricter | 0 of 38, 0 of 20 | 6 of 15, 8 of 20 | `when-practice-5.json`, `when-fresh-2.json` |
| second reader lists what each thing is shown by | **1 of 38** | 13 of 15 | `when-practice-6.json` |
| code also stops at "I have not written it yet" (final) | 0 of 38 | 14 of 15 | `when-practice-7.json` |
| **40 new cases on the final version, run once, nothing changed after** | **0 of 20** | **13 of 20** | `when-fresh2-1.json` |

The practice cases are 38 that two reviewers used to break our first fix (a word rule), five real mails from our own weeks and ten we made up. The fresh ones were written by agents that had not seen the prompts. The last row is the one to believe; the practice rows were used to improve the wording. The step is meant to be careful: a held order costs one question, a wrong one breaks a rule. Twenty cases that must wait are few, and each row is one run, so the numbers can move.

In the program the word rules read the answer first and the price check, newer mails and colleagues are looked at by code. This measurement leaves them out.

Again: `python scripts/measure_has_come.py <file with NVIDIA_API_KEY> evals/second_look/when-fresh2.json out.json`
