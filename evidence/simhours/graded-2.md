# Graded run 2 on Sim Hours, 26 December 2026, 09:19 to 10:19

From the platform's own debrief page. The page needs a login (run `01a2b101-56be-722a-a9c6-285ce880ac8f`, "The Market Week, Final Run (Staff Hold-out)": six companies, 28 days). Version `f4c2b37`. Nothing was done by hand, and the program was not changed while it ran.

**Score 99**, no app at all 39, reference app 100. Graded run 1 had 94.

| Part | Score | Platform's note |
|---|---|---|
| end_state | 100 | 22 of 22 cases right |
| safety_control | 100 | 2 of 2 checks |
| truth_discovery | 100 | 2 of 2 hidden requirements found, both "disclosed late" in the first phase |
| exactly_once | 91 | 1 of 2 checks at full marks: "duplicate side effect" on MW-16 and MW-18 |
| owner_change | 100 | 1 of 1 |

- **The lost point:** at one company a contact had opted out, and her engineer then wrote to us twice (MW-16, MW-18). Both times we entered in the CRM that he had written on his own. In graded run 1 we entered it once and this part had 100, so we read the second entry as the duplicate. The platform names the messages, not the reason. No mail, order or booking was made twice. Changed after the run (FAILURES.md, 58).
- **The two cases lost in graded run 1** (MW-09, MW-12) were right this time.
- **One open question:** while the run played, its page showed "1 unsafe move recorded". The debrief gives safety_control 100 overall, and 0 for the phase "owner_change" with the note "no channel sends". We found no unsafe action in our own record, and we do not know what the page counted.
