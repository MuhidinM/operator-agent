# What we sell

Made by `scripts/docs.py` from `registry/products/`. The prices are invented, and so are the companies we sell to. The figures are real results of two earlier projects; the exact words and their files are in `evidence/product-claims.yaml`.

## Backlog Sprint

We build, test and deliver one item from your backlog. Our delivery harness runs automatic tests on it before it goes live.

**Price:** 1,200 USD, fixed. **Delivery:** 5 working days, through the delivery harness.

**Fits:** Companies that build or run their own software and have a small, clear thing waiting to be built or repaired, such as one missing feature or one bug. Not for regulated medical devices, hardware or data entry.

**Terms:** One item, agreed in writing before work starts. Fixed price. If the item does not pass its tests, the client pays nothing.

**What we can prove**

- In a simulated client run (Halden Trail, run 2, our second try) 40 of 41 outcome checks passed. ([runs/run2/debrief.json](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/runs/run2/debrief.json))
- In that run every repeated request was handled once: 48 of 48. ([runs/run2/debrief.json](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/runs/run2/debrief.json))
- An automatic gate tests software before release, but failed checks can be waived: in one simulated run a release went live with 4 of 9 checks waived. ([CLAIMS.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/CLAIMS.md). Known gap 4. The gate stage itself is recorded in ledger/halden-trail-refund-desk.jsonl.)

**What we must admit**

- All runs so far were simulated clients, not real companies. ([CLAIMS.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/CLAIMS.md))
- Not every run succeeded: two runs for a second simulated client released nothing. ([CLAIMS.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/CLAIMS.md))
- The first release for that second client got only 6 of 42 outcome checks right. ([runs/larkspur-1/debrief/debrief.json](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/runs/larkspur-1/debrief/debrief.json))
- The 40 of 41 was a second try, with software written by hand; the first try got 3 of 41. ([RELEASES.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/RELEASES.md). The first try is in runs/run1/debrief.json.)
- Two later releases for the second client were written by hand and skipped the gate. ([CLAIMS.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/CLAIMS.md). Known gap 23. Each run got 42 of 42 outcome checks right.)

## Model Cost Setup

We set up your AI calls so that easier steps go to a smaller model and harder steps to a stronger one, with a record of every choice and what it cost.

**Price:** 1,400 USD, fixed. **Delivery:** 8 working days, through the owner's task list.

**Fits:** Companies whose own product or tools call AI models and who worry about what those calls cost. Not for companies that do not use AI models.

**Terms:** One product or tool, agreed in writing before work starts. Fixed price. If the setup does not run on your own calls, the client pays nothing.

**What we can prove**

- On five coding tasks our setup cost an estimated 18% less at list prices than the strong model alone would have cost for the same work. ([CLAIMS.md](https://github.com/MuhidinM/routed-harness/blob/1d11870/CLAIMS.md). The source calls this an estimate.)
- Every choice is recorded with its reason and can be replayed: 275 of 275 choices came out the same. ([observations/raw/2026-12-12-replay-0.5.2.jsonl](https://github.com/MuhidinM/routed-harness/blob/1d11870/observations/raw/2026-12-12-replay-0.5.2.jsonl). Five lines like this one; the decisions add up to 275 and none changed.)
- The setup can be switched off: in a short test of ours the next calls went to one model again. ([CLAIMS.md](https://github.com/MuhidinM/routed-harness/blob/1d11870/CLAIMS.md). Claim C7 there. One short session on simple prompts.)

**What we must admit**

- It did not make results better: 1 of 5 tasks passed with our setup, and the same 1 of 5 without it. ([CLAIMS.md](https://github.com/MuhidinM/routed-harness/blob/1d11870/CLAIMS.md))
- The small model alone was cheaper still and also passed 1 of 5. ([CLAIMS.md](https://github.com/MuhidinM/routed-harness/blob/1d11870/CLAIMS.md))
- That was one test on our own machine, not a real company, and your saving can differ. ([CLAIMS.md](https://github.com/MuhidinM/routed-harness/blob/1d11870/CLAIMS.md))

## Test Safety Net

We add automated tests around one risky part of your product, written from your own description of how it should behave.

**Price:** 800 USD, fixed. **Delivery:** 3 working days, through the delivery harness.

**Fits:** Companies that release their own software and where the same part has broken more than once after an update. One open bug or one late feature is not enough. Not for regulated medical devices or hardware.

**Terms:** One part of the product, agreed in writing before work starts. Fixed price. The tests stay in your own project, and your team may run and change them. If the tests do not run in your own project, the client pays nothing.

**What we can prove**

- For a simulated client, each of the 13 agreed rules has at least one test that names it. ([evidence/coverage/halden-trail.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/evidence/coverage/halden-trail.md). The table has 13 rows, R1 to R12 and CO-1, each with at least one test.)
- In one small trial, reading the client's own words gave the right answer 3 of 3 times, and reading our written rules 0 of 3. ([evidence/trials/two-readers.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/evidence/trials/two-readers.md). 3 of 3 right with the client's words, 0 of 3 with our rules.)

**What we must admit**

- Tests do not catch everything: in practice runs our checks caught 68 of 156 bugs that we planted on purpose. ([CLAIMS.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/CLAIMS.md))
- All runs so far were simulated clients, not real companies. ([CLAIMS.md](https://github.com/MuhidinM/verified-delivery-harness/blob/8de6aaf/CLAIMS.md))

## Adding a product

Add one file in `registry/products/` with the same fields and its quotes in `evidence/product-claims.yaml`. The program should need no change: the test `test_no_product_name_in_the_code` fails if a product is named in it. The second and third product came with commit `15454d4`, which also took the wording of the first one out of the code. A fourth has not been tried.
