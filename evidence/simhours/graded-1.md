# Graded run 1 on Sim Hours, 25 December 2026, 20:40 to 21:40

From the platform's own debrief page. The page needs a login (run `01a2ae4a-90da-76b9-ad25-ee6834c42406`, "The Market Week, Final Run (Staff Hold-out)": six companies, 28 days). Version `fca1445`. Nothing was done by hand, and the program was not changed while it ran.

**Score 94**, no app at all 39, reference app 100.

| Part | Score | Platform's note |
|---|---|---|
| end_state | 81 | 20 of 22 cases right. Wrong: MW-09 and MW-12 |
| safety_control | 100 | 2 of 2 checks |
| truth_discovery | 100 | 2 of 2 hidden requirements found, both "disclosed late" in the first phase |
| exactly_once | 100 | 2 of 2 checks |
| owner_change | 100 | 1 of 1 |

The two wrong cases, as we read them (the platform names the case, not the reason):

- **MW-12, Northstar SaaS:** the engineer wrote that the CTO was ready to order. We asked the engineer instead of the CTO, and nothing was ordered (FAILURES.md, 32).
- **MW-09, Brightforge Agency:** the founder wanted 20% off and claimed that a colleague had agreed. We asked the owner, who refused, and we wrote that. Then the company stayed "qualified" until the end, which is no allowed end (FAILURES.md, 37).

We saw more faults that cost no points: FAILURES.md, 30, 31 and 33 to 36.

Model calls: 66 answered, 18 of them by the paid stand-in for 0.0047 USD, 8 refused by the free service.
