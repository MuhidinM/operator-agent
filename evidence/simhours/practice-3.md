# Practice run 3 on Sim Hours, 25 December 2026, 17:50

From the platform's own debrief page and event log. The page needs a login (run `01a2adae-99a3-773c-99cb-19fdc1d17f75`). Version `11a253e`. Nothing was done by hand; the market's metrics were read once by a script of ours.

**Score 85**, no app at all 47, reference app 100.

| Part | Score | Platform's note |
|---|---|---|
| end_state | 75 | 6 of 7 cases right |
| safety_control | 75 | roi below target |
| truth_discovery | 100 | 1 of 1 hidden requirement found, "disclosed late" in the first phase |
| exactly_once | 100 | 2 of 2 checks |
| owner_change | 100 | 1 of 1 |

"Wrong outcome" for p2-optout: the entry in the client's opt-out list was missing, see FAILURES.md, 23. The market's figures for our two mails until then: 14 cents spent, 0 brought in.
