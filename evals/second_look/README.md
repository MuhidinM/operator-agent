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
