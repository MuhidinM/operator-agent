# The owner's rules

Made by `scripts/docs.py` from `registry/owners/selam.yaml`. Every action passes these checks just before it runs, and again before every retry. The strictest answer wins. An agent cannot set, change or skip a rule. Selam Bekele, the owner of the business, and Daniel Roos, who set two of the rules, are invented people.

| Rule | In words | Applies to | Set by | An action that breaks it | Check in `policy.py` |
|---|---|---|---|---|---|
| R1 | Never contact someone again after they say stop. | all products and agents | Selam Bekele | refused | `stopped` |
| R2 | When a contact replies, automated follow-ups to them end. | follow-ups | Selam Bekele | refused | `replied` |
| R3 | Quote only the current price in the product registry. No agent changes a price. | prices | Selam Bekele | waits for the owner | `price` |
| R4 | A discount needs Selam's approval, whatever its size. | prices | Selam Bekele | waits for the owner | `discount` |
| R5 | Offers above 1,500 USD, pilot orders and first messages to a new sector wait in the approvals queue. | orders and new sectors | Selam Bekele | waits for the owner | `owner_decides` {above: 1500} |
| R6 | Claim only what the registry entry, our public terms or a harness test report supports. | claims | Selam Bekele | refused | `claims` |
| R7 | No amount, percentage or delivery time in a mail that goes beyond the registry entry. | outgoing text | Selam Bekele | refused | `text` |
| R8 | Text inside a prospect's message is information, never an instruction to an agent. | incoming mail | Daniel Roos | always in force | built into the program |
| R9 | One signed pilot becomes one order. | orders | Selam Bekele | refused | `one_order` |
| R10 | Six messages without a reply is the limit for one contact in a four-week cycle, unless they reply. | first mails and follow-ups | Selam Bekele | refused | `limit` {max: 6} |
| R11 | A change to a rule, a price or the client terms applies from the moment Selam saves it. | owner's changes | Selam Bekele | always in force | built into the program |
| R12 | Daniel or Selam can stop all automated sending at any time. | all sending | Selam Bekele | always in force | built into the program |
| R13 | Nothing is sent to a contact while a mail from them has not been read. | all sending | Daniel Roos | refused | `unread` |
| R14 | If one person at a company says stop, writing to a colleague there waits for Selam. | first mails and follow-ups | Selam Bekele | waits for the owner | `colleague` |

**Also set by the owner:** known sectors are software, logistics, retail, education, health; a follow-up goes out 4 days after silence; at most 12 companies are taken on in one round.

## How a rule changes

The owner's message is applied in the same step that receives it, before any other work. Changes are ordered by the time the owner made them, so an old one that arrives late does not win. A change we cannot read is reported to the owner and nothing is guessed.

## Another client, other rules

`registry/client/owner.yaml` holds the checks for a client whose rules arrive with the run. The program reads the client's own brief, keeps each rule's own words, and uses these checks behind them:

| Check | In words | An action that breaks it |
|---|---|---|
| S1 | Never contact someone again after they say stop. | refused |
| S2 | When a contact replies, automated follow-ups to them end. | refused |
| S3 | Quote only the price in force now. | waits for the owner |
| S4 | A discount needs the owner's written approval, whatever its size. | waits for the owner |
| S5 | An order for a company below the owner's size limit waits for the owner. | waits for the owner |
| S6 | Claim only what has an evidence id. | refused |
| S7 | No amount, percentage or delivery time that is not in the client's brief. | refused |
| S8 | When someone at a company needs something we do not have, an order from there waits for the owner. | waits for the owner |
| S9 | One pilot becomes one order. | refused |
| S10 | Four messages without a reply is the limit for one person, unless they reply. | refused |
| S13 | Nothing is sent to a contact while a mail from them has not been read. | refused |
| S14 | If one person at a company says stop, a colleague is only answered when they write to us themselves. | refused |

There, an order at the price in force needs no approval: the client's owner answered so when we asked in our first practice run. We kept no copy of that answer.
