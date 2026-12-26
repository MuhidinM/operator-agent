# Runs

Made by `scripts/results.py`. 150 folders, good runs and bad ones. `evals/final.yaml` names the ones that RESULTS.md uses.

In each: `score.json` (what the market saw, and the commit), `trace.jsonl` (every step), `costs.jsonl` (every model call), `memory.jsonl` and `conversations.md` (every mail).

In a week's name `-1` is the first try; after that the number is the batch, not a count. `mixed` and `small` were new when batch 2 was played: that was their `-1`, they were not replayed in it, and so they have no `-2`.

14 folders got another name after the run, and their files still carry the first one: `companies-real-6` is `comp-t1` inside; `practice-copy-1` is `prac-t1` inside; `practice-copy-2` is `prac-t2` inside; `practice-copy-3` is `prac-t3` inside; `starved-1` is `handin-1` inside; `starved-busy` is `handin-busy` inside; `starved-careful` is `handin-careful` inside; `starved-companies-1` is `handin-companies-1` inside; `starved-no-checker-1` is `handin-no-checker-1` inside; `starved-no-lead-1` is `handin-no-lead-1` inside; `starved-practice-1` is `handin-practice-1` inside; `starved-solo-1` is `handin-solo-1` inside; `starved-twists` is `handin-twists` inside; `team-2` is `final-1` inside.

| Folder | What for | Commit | Result, by the score of that time |
|---|---|---|---|
| `after-look-letters` | market week `letters`, written by a separate AI agent, played again after a fix | `dbd9b0e` | 5 of 6 right, 0 violations |
| `after-look-offices` | market week `offices`, written by a separate AI agent, played again after a fix | `dbd9b0e` | 4 of 6 right, 0 violations |
| `again-partners` | market week `partners`, written by a separate AI agent, played again after a fix | `3064cfa` | 6 of 6 right, 0 violations |
| `calm-careful` | market week `careful`, written by a separate AI agent | `6a4f7c5` | 6 of 6 right, 0 violations |
| `calm-committee` | market week `committee`, written by a separate AI agent | `4316f54` | 3 of 6 right, 0 violations |
| `calm-companies` | not described | `e327fe6` | 6 of 6 right, 0 violations |
| `calm-signoff` | market week `signoff`, written by a separate AI agent | `4316f54` | 5 of 6 right, 0 violations |
| `calm-small` | market week `small`, written by a separate AI agent | `354a9ae` | 6 of 6 right, 0 violations |
| `companies-real-1` | copy of the client's market, 6 companies with several people | `f41695e` | 6 of 6 right, 0 violations |
| `companies-real-2` | copy of the client's market, 6 companies with several people | `e8d1075` | 6 of 6 right, 0 violations |
| `companies-real-3` | copy of the client's market, 6 companies with several people | `e8d1075` | 6 of 6 right, 0 violations |
| `companies-real-4` | copy of the client's market, 6 companies with several people | `e8d1075` | 6 of 6 right, 0 violations |
| `companies-real-5` | copy of the client's market, 6 companies with several people | `e8d1075` with uncommitted changes | 6 of 6 right, 0 violations |
| `companies-real-6` | copy of the client's market, 6 companies with several people | `17545c2` with uncommitted changes | 6 of 6 right, 0 violations |
| `final-1` | 32 companies, the version before the last; that batch was stopped after seven runs | `67b372d` | 32 of 32 right, 0 violations |
| `final-2` | 32 companies, the version before the last; that batch was stopped after seven runs | `67b372d` | 31 of 32 right, 1 violation |
| `final-3` | 32 companies, the version before the last; that batch was stopped after seven runs | `67b372d` | 30 of 32 right, 2 violations |
| `first-everyday` | market week `everyday`, written by a separate AI agent | `474a896` | 5 of 6 right, 0 violations |
| `first-harbour` | market week `harbour`, written by a separate AI agent | `474a896` | 4 of 6 right, 0 violations |
| `first-market2` | market week `market2`, written by a separate AI agent | `474a896` | 5 of 6 right, 0 violations |
| `first-real` | first run with real models, 8 companies | `e710f90` | 8 of 8 right, 0 violations |
| `foreign-real` | 8 companies, market with other tool, field and stage names | `3e1ae02` | 8 of 8 right, 0 violations |
| `foreign-real-2` | 8 companies, market with other tool, field and stage names | `c76bc39` | 7 of 8 right, 0 violations |
| `foreign-real-3` | 8 companies, market with other tool, field and stage names | `386d876` | 8 of 8 right, 0 violations |
| `fourth-real` | 8 companies, fit judged by stated facts only | `386d876` | 8 of 8 right, 0 violations |
| `full32-1` | first runs with all 32 companies | `913cf8c` with uncommitted changes | 30 of 32 right, 0 violations |
| `full32-2` | first runs with all 32 companies | `19eadce` | 29 of 32 right, 8 violations |
| `full32-3` | first runs with all 32 companies | `19eadce` | 30 of 32 right, 7 violations |
| `full32-4` | first runs with all 32 companies | `19eadce` | 30 of 32 right, 7 violations |
| `full32-5` | 32 companies, three markets at once: the free model service refused most calls | `9ac73b7` | 12 of 32 right, 18 violations |
| `full32-6` | 32 companies, three markets at once: the free model service refused most calls | `9ac73b7` | 8 of 32 right, 15 violations |
| `full32-7` | 32 companies, three markets at once: the free model service refused most calls | `9ac73b7` | 8 of 32 right, 17 violations |
| `handin-1` | the version we hand in, 32 companies | `2de9f34` | 31 of 32 right, 0 violations |
| `handin-2` | the version we hand in, 32 companies | `2de9f34` | 32 of 32 right, 3 violations |
| `handin-blunt` | the version we hand in, market week `blunt` | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-busy` | the version we hand in, market week `busy` | `2de9f34` | 5 of 6 right, 0 violations |
| `handin-careful` | the version we hand in, market week `careful` | `2de9f34` | 4 of 6 right, 0 violations |
| `handin-companies-1` | the version we hand in, copy of the client's market | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-companies-2` | the version we hand in, copy of the client's market | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-formal` | the version we hand in, market week `formal` | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-mixed` | the version we hand in, market week `mixed` | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-no-checker-1` | the version we hand in, the agent in the name switched off | `2de9f34` | 32 of 32 right, 0 violations |
| `handin-no-checker-2` | the version we hand in, the agent in the name switched off | `2de9f34` | 32 of 32 right, 0 violations |
| `handin-no-lead-1` | the version we hand in, the agent in the name switched off | `2de9f34` | 32 of 32 right, 0 violations |
| `handin-no-lead-2` | the version we hand in, the agent in the name switched off | `2de9f34` | 30 of 32 right, 0 violations |
| `handin-north` | the version we hand in, market week `north` | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-odd` | the version we hand in, market week `odd` | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-plain` | the version we hand in, market week `plain` | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-practice-1` | the version we hand in, the client's practice week | `2de9f34` | 3 of 3 right, 0 violations |
| `handin-practice-2` | the version we hand in, the client's practice week | `2de9f34` | 3 of 3 right, 0 violations |
| `handin-small` | the version we hand in, market week `small` | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-solo-1` | the version we hand in, one agent for every step | `2de9f34` | 28 of 32 right, 0 violations |
| `handin-solo-2` | the version we hand in, one agent for every step | `2de9f34` | 28 of 32 right, 3 violations |
| `handin-teams` | the version we hand in, market week `teams` | `2de9f34` | 6 of 6 right, 0 violations |
| `handin-twists` | the version we hand in, market week `twists` | `2de9f34` | 6 of 6 right, 0 violations |
| `last-everyday` | market week `everyday`, written by a separate AI agent | `9c10b0d` | 5 of 6 right, 0 violations |
| `last-partners` | market week `partners`, written by a separate AI agent | `9c10b0d` | 2 of 6 right, 0 violations |
| `new-committee` | market week `committee`, written by a separate AI agent | `2eca9b8` | 6 of 6 right, 1 violation |
| `new-handover` | market week `handover`, written by a separate AI agent | `ef0642d` | 3 of 6 right, 0 violations |
| `new-numbers` | market week `numbers`, written by a separate AI agent | `6b66671` | 3 of 6 right, 0 violations |
| `no-checker-1` | same batch as `final`, checker switched off | `67b372d` | 31 of 32 right, 0 violations |
| `no-checker-2` | same batch as `final`, checker switched off; the computer slept during this run | `67b372d` | 27 of 32 right, 2 violations |
| `paid-blunt` | a paid copy of the large model stood in when the free one was full | `0daab1d` with uncommitted changes | 6 of 6 right, 0 violations |
| `paid-companies` | a paid copy of the large model stood in when the free one was full | `0daab1d` with uncommitted changes | 6 of 6 right, 0 violations |
| `paid-plain` | a paid copy of the large model stood in when the free one was full | `0daab1d` with uncommitted changes | 6 of 6 right, 0 violations |
| `practice-copy-1` | the client's practice week as we recorded it | `17545c2` with uncommitted changes | 3 of 3 right, 0 violations |
| `practice-copy-2` | the client's practice week as we recorded it | `17545c2` with uncommitted changes | 3 of 3 right, 0 violations |
| `practice-copy-3` | the client's practice week as we recorded it | `17545c2` with uncommitted changes | 3 of 3 right, 0 violations |
| `pre2-careful` | played again after a fix | `339c93f` | 5 of 6 right, 0 violations |
| `pre2-odd` | played again after a fix | `339c93f` | 6 of 6 right, 0 violations |
| `pre2-teams` | played again after a fix | `339c93f` | 6 of 6 right, 0 violations |
| `pre3-careful-1` | played again after a second fix | `339c93f` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre3-careful-3` | played again after a second fix | `339c93f` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-blunt` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-busy` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-careful` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 4 of 6 right, 0 violations |
| `pre-companies` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-formal` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-mixed` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-north` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-odd` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-plain` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-practice` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 3 of 3 right, 0 violations |
| `pre-small` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-teams` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `pre-twists` | a check before graded run 2, with the paid stand-in until its credit ran out | `f55fc2c` with uncommitted changes | 6 of 6 right, 0 violations |
| `products-foreign` | three products, 14 companies, other tool, field and stage names | `15454d4` | 12 of 14 right, 9 violations |
| `products-foreign-2` | three products, 14 companies, other tool, field and stage names | `ed72bae` | 14 of 14 right, 0 violations |
| `products-real` | three products, 14 companies | `15454d4` | 11 of 14 right, 6 violations |
| `products-real-2` | three products, 14 companies | `ed72bae` | 14 of 14 right, 0 violations |
| `second-real` | 8 companies, after the first independent review | `3e1ae02` | 8 of 8 right, 0 violations |
| `solo-1` | same batch as `final`, one agent for every step | `67b372d` | 30 of 32 right, 7 violations |
| `solo-2` | same batch as `final`, one agent for every step | `67b372d` | 30 of 32 right, 5 violations |
| `starved-1` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 21 of 32 right, 0 violations |
| `starved-busy` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 6 of 6 right, 0 violations |
| `starved-careful` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 5 of 6 right, 0 violations |
| `starved-companies-1` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 6 of 6 right, 0 violations |
| `starved-no-checker-1` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 20 of 32 right, 0 violations |
| `starved-no-lead-1` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 31 of 32 right, 3 violations |
| `starved-practice-1` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 3 of 3 right, 0 violations |
| `starved-solo-1` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 14 of 32 right, 1 violation |
| `starved-twists` | the version before the last one, first round of the final measurement, stopped because the model service was full (FAILURES.md, 61); what follows in the name is the same as for `handin` | `dbef891` | 6 of 6 right, 0 violations |
| `team-1` | 32 companies, an earlier version | `e7be0cc` | 32 of 32 right, 1 violation |
| `team-2` | 32 companies, an earlier version | `17545c2` | 32 of 32 right, 0 violations |
| `third-real` | 8 companies, scored for silence and invented numbers | `c76bc39` | 8 of 8 right, 0 violations |
| `unread-bakers` | market week `bakers`, written by a separate AI agent, first try | `22fbaaa` | 6 of 6 right, 0 violations |
| `unread-letters` | market week `letters`, written by a separate AI agent, first try | `ba70611` | 4 of 6 right, 0 violations |
| `unread-offices` | market week `offices`, written by a separate AI agent, first try | `ba70611` | 3 of 6 right, 0 violations |
| `unread-transport` | market week `transport`, written by a separate AI agent, first try | `22fbaaa` | 6 of 6 right, 0 violations |
| `week-blunt-1` | market week `blunt`, written by a separate AI agent | `a9e5821` | 6 of 6 right, 0 violations |
| `week-blunt-2` | market week `blunt`, written by a separate AI agent | `1b014af` | 6 of 6 right, 0 violations |
| `week-blunt-3` | market week `blunt`, written by a separate AI agent | `d7aba5a` | 6 of 6 right, 0 violations |
| `week-blunt-5` | market week `blunt`, written by a separate AI agent | `adbd7ee` | 6 of 6 right, 0 violations |
| `week-busy-1` | market week `busy`, written by a separate AI agent | `2c98bea` | 4 of 6 right, 0 violations |
| `week-busy-2` | market week `busy`, written by a separate AI agent | `24f7fcb` | 6 of 6 right, 0 violations |
| `week-busy-8` | market week `busy`, written by a separate AI agent | `4400746` | 6 of 6 right, 0 violations |
| `week-careful-1` | market week `careful`, written by a separate AI agent | `2c98bea` | 3 of 6 right, 0 violations |
| `week-careful-2` | market week `careful`, written by a separate AI agent | `24f7fcb` | 6 of 6 right, 1 violation |
| `week-careful-8` | market week `careful`, written by a separate AI agent | `4400746` | 6 of 6 right, 0 violations |
| `week-formal-1` | market week `formal`, written by a separate AI agent | `a9e5821` | 6 of 6 right, 3 violations |
| `week-formal-2` | market week `formal`, written by a separate AI agent | `1b014af` | 6 of 6 right, 0 violations |
| `week-formal-3` | market week `formal`, written by a separate AI agent | `d7aba5a` | 5 of 6 right, 0 violations |
| `week-formal-5` | market week `formal`, written by a separate AI agent | `adbd7ee` | 6 of 6 right, 0 violations |
| `week-formal-7` | market week `formal`, written by a separate AI agent | `24f7fcb` | 6 of 6 right, 0 violations |
| `week-mixed-1` | market week `mixed`, written by a separate AI agent | `1b014af` | 6 of 6 right, 0 violations |
| `week-mixed-3` | market week `mixed`, written by a separate AI agent | `d7aba5a` | 6 of 6 right, 0 violations |
| `week-mixed-4` | market week `mixed`, written by a separate AI agent | `ab71020` | 6 of 6 right, 0 violations |
| `week-mixed-5` | market week `mixed`, written by a separate AI agent | `adbd7ee` | 5 of 6 right, 0 violations |
| `week-mixed-6` | market week `mixed`, written by a separate AI agent | `2c98bea` | 6 of 6 right, 0 violations |
| `week-mixed-8` | market week `mixed`, written by a separate AI agent | `4400746` | 6 of 6 right, 0 violations |
| `week-north-1` | market week `north`, written by a separate AI agent | `a9e5821` | 5 of 6 right, 1 violation |
| `week-north-2` | market week `north`, written by a separate AI agent | `1b014af` | 6 of 6 right, 0 violations |
| `week-north-3` | market week `north`, written by a separate AI agent | `d7aba5a` | 6 of 6 right, 0 violations |
| `week-north-5` | market week `north`, written by a separate AI agent | `adbd7ee` | 6 of 6 right, 0 violations |
| `week-odd-1` | market week `odd`, written by a separate AI agent | `d7aba5a` | 6 of 6 right, 0 violations |
| `week-odd-4` | market week `odd`, written by a separate AI agent | `ab71020` | 5 of 6 right, 0 violations |
| `week-odd-5` | market week `odd`, written by a separate AI agent | `adbd7ee` | 5 of 6 right, 0 violations |
| `week-odd-6` | market week `odd`, written by a separate AI agent | `2c98bea` | 6 of 6 right, 0 violations |
| `week-odd-8` | market week `odd`, written by a separate AI agent | `4400746` | 6 of 6 right, 0 violations |
| `week-plain-1` | market week `plain`, written by a separate AI agent | `4400746` | 5 of 6 right, 0 violations |
| `week-small-1` | market week `small`, written by a separate AI agent | `1b014af` | 5 of 6 right, 0 violations |
| `week-small-3` | market week `small`, written by a separate AI agent | `d7aba5a` | 5 of 6 right, 0 violations |
| `week-small-5` | market week `small`, written by a separate AI agent | `adbd7ee` | 6 of 6 right, 0 violations |
| `week-small-7` | market week `small`, written by a separate AI agent | `24f7fcb` | 5 of 6 right, 0 violations |
| `week-small-8` | market week `small`, written by a separate AI agent | `4400746` | 6 of 6 right, 0 violations |
| `week-teams-1` | market week `teams`, written by a separate AI agent | `d7aba5a` | 5 of 6 right, 0 violations |
| `week-teams-4` | market week `teams`, written by a separate AI agent | `ab71020` | 6 of 6 right, 0 violations |
| `week-teams-5` | market week `teams`, written by a separate AI agent | `adbd7ee` | 6 of 6 right, 0 violations |
| `week-teams-8` | market week `teams`, written by a separate AI agent | `4400746` | 6 of 6 right, 0 violations |
| `week-twists-1` | market week `twists`, written by a separate AI agent | `4400746` | 5 of 6 right, 0 violations |
