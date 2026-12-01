# Compare finished eval runs

Audience: eval users and contributors.

The saved synthetic [`twelve_sessions`](../../../eval/fixtures/compare/twelve_sessions.json) replay pairs 11 of 12 interviews for the selected comparison. A run failed on the fifth interview. Read the paired count next to the scores, then open that interview's available outputs to see where evidence is missing.

Select up to four finished runs with eligible completed units in **History**, then choose **Compare**. Partial or cancelled runs can qualify if they have completed outputs. Compare checks that the requested item identities and pinned transcript, gold, coded span, language, clinician speaker and change goal agree. Engine, model combo and repeat count can differ. This lets you change an experimental setting while holding the input constant.

| View | What to read |
|---|---|
| **Overview** | Read the leaderboard, count-error verdict and item heatmap. Check coverage and exclusion details before comparing scores. |
| **Deep dive** | Read saved globals, line and slot scores, confusion and rationales. Open a metric or session to inspect the available evidence. |
| **More analysis** | Inspect reliability, cost versus count error, error by interview and coded length, and the human baseline. |
| **Global view** | Switch between a session matrix and one session. Inspect the original ratings, saved reasons, evidence and tips by run and repeat. |
| **Line view** | Select a session and turn to inspect aligned human codes, saved model instances and available human notes. The view displays a high/low quality label when supplied. |

If selected runs used different engine versions, **Show changes** brings up the installed Engine and Protocol release notes for the version range. The report combines verified saved inputs, scores and quotes. A missing line, a withheld rationale and an explicit empty code set carry different meanings.

Changing the selected run chips can change the paired cohort. The **All** view lists unavailable sessions separately when their saved transcript changed or is missing, while continuing to show the sessions that can be read. See [metric definitions](metrics.md) and the [site walkthrough](../reference/eval-site.md).
