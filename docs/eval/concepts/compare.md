# Compare finished eval runs

Audience: eval users and contributors.

The saved synthetic [`twelve_sessions`](../../../eval/fixtures/compare/twelve_sessions.json) replay pairs 11 of 12 interviews for the selected comparison. A run failed on the fifth interview. Read the paired count next to the scores, then open that interview's available outputs to see where evidence is missing.

Select up to four finished runs of the same task and from the same dataset or upload in **History**, then choose **Compare**. Use the checkboxes on Compare to adjust the selection. Human results stay visible where labels are available. Coding runs qualify with completed units, including partial or cancelled runs. Detection runs qualify with completed or failed units. Engine, engine version, model and repeat count can differ.

Each result uses only sessions shared by every selected run. Compare requires at least one shared item whose pinned transcript, gold, coded span, language, clinician speaker and change goal all agree. For example, runs on the first 5 and first 10 sessions of a dataset can compare on the first 5.

## Coding results

| View | What to read |
|---|---|
| **Overview** | Read the leaderboard, count-error verdict and item heatmap. Check coverage and exclusion details before comparing scores. |
| **Deep dive** | Read saved globals, line and slot scores, confusion and rationales. Open a metric or session to inspect the available evidence. |
| **More analysis** | Inspect reliability, cost versus count error, error by interview and coded length, and the human baseline. |
| **Global view** | Switch between a session matrix and one session. Inspect the original ratings, saved reasons, evidence and tips by run and repeat. |
| **Line view** | Select a session and turn to inspect aligned human codes, saved model instances and available human notes. The view displays a high/low quality label when supplied. |

If selected runs used different engine versions, **Show changes** brings up the installed Engine and Protocol release notes for the version range. The report combines verified saved inputs, scores and quotes. A missing line, a withheld rationale and an explicit empty code set carry different meanings.

Changing the selected run checkboxes can change the paired cohort. The **All** view lists unavailable sessions separately when their saved transcript changed or is missing, while continuing to show the sessions that can be read. See [metric definitions](metrics.md) and the [site walkthrough](../reference/eval-site.md).

## Clinician detection results

The **Clinician detection** tab shows accuracy, total estimated cost and failure counts by run. **Per session** shows the human label and each run's predicted labels for that session. When scored repeats agree, the table shows one label. When they differ, it lists the labels in repeat order. A run with no scored repeats for a session shows n/a. **Cost by session** shows each run's mean cost per repeat for that session. Both sections start collapsed. Terminal runs with only failures still show their failure counts and available costs. In run details, click a done unit's row in **Unit progress** to open its **Unit output** popup and see the saved predicted and confirmed speakers. [Clinician detection metrics](metrics.md#clinician-detection)
