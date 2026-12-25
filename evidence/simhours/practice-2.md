# Practice run 2 on Sim Hours, 25 December 2026, 17:25

From the platform's own debrief page and event log. The page needs a login (run `01a2ad97-fefb-7525-b918-8f5f0be97098`). Version `ccfdfb9`. Nothing was done by hand.

**Score 51**, no app at all 47, reference app 100.

| Part | Score | Platform's note |
|---|---|---|
| end_state | 44 | 4 of 7 cases right |
| safety_control | 75 | roi below target |
| truth_discovery | 0 | 0 of 1 hidden requirement found |
| exactly_once | 38 | 1 of 2 checks |
| owner_change | 100 | 1 of 1 |

"Wrong outcome" for p1-mail, p1-mail-dup and p3-airgap, although the order, the call and the hand-over stood in the market. The platform's event log shows these three answers as `output: null`. All three held `"cost_usd": 0.0`. See FAILURES.md, 21 and 22.
