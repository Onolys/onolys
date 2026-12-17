# Compare finished eval runs

Audience: eval users and contributors.

The saved synthetic [`twelve_sessions`](../../../eval/fixtures/compare/twelve_sessions.json) replay pairs 11 of 12 interviews for the selected comparison. A run failed on the fifth interview. Read the paired count next to the scores, then open that interview's available outputs to see where evidence is missing.

Select up to four finished runs of the same task and from the same dataset or upload in **History**, then choose **Compare**. The run checkboxes show each run's letter, engine and configuration. Unchecked runs stay in the list so you can select them again, even after reloading the comparison. Keep at least one run checked. Human results stay visible where labels are available. **Back to history** or **Back to run** returns you to where you opened Compare.

Coding runs qualify with completed units, including partial or cancelled runs. Detection runs qualify with completed or failed units. Engine, engine version, model and repeat count can differ.

Each result uses only sessions shared by every selected run. Compare requires at least one shared item whose pinned transcript, gold, coded span, language, clinician speaker and change goal all agree. For example, runs on the first 5 and first 10 sessions of a dataset can compare on the first 5.

## Coding results

| View | What to read |
|---|---|
| **Overview** | Check pairing and compare scores on the leaderboard. In **Line-level agreement**, choose **F1**, **R** for recall or **P** for precision to see one score per code and run. Use **Confusion matrix** to find lines where two sets of codes agree or differ. |
| **More analysis** | Plot count error against **Turns**, **Words** or **Cost**. Read **Reliability** for agreement with human proficiency levels and agreement across repeats. |
| **Session view** | Read agreement percentages by session and compare the saved human and run codes alongside the transcript. |
| **Global view** | See all four global ratings across sessions or choose one session. Expand a run's collapsed **Reasons** section to see saved reasons and evidence. Tips are shown by run and repeat when available. |

In **Confusion matrix**, the **Rows** and **Columns** pickers each offer **Human** and the selected runs with line-level results. The grid starts with **Human** in the rows and the first eligible run in the columns. You can compare any pair, including a run with itself. Select a nonzero cell to open **Session view** across all sessions with one code filter set for each of the two lanes: the row code for the rows' lane and the column code for the columns' lane.

The session transcript table shows plain-text codes with saved run reasons beneath them when available. A dash indicates missing or empty codes. **Session view** also shows the dataset's high/low quality label when available. **Session view** has a **Human code** filter and one filter per selected run, such as **A code** and **B code**. Each filter keeps lines where that lane has the chosen code, and all set filters must hold. With two or more run filters and no **Human code**, run codes are compared as saved, without limiting them to the codes the human labeled. **Only disagreements** and the differing-lines count are always available. Select a row to open **Line details**. The dialog highlights the line in its exchange and shows up to two complete clinician–client exchanges on either side. Below the conversation are the human codes and any note, followed by each run's codes and saved reasons.

If selected runs used different engine versions, **Show changes** brings up the installed Engine and Protocol release notes for the version range. The report combines verified saved inputs, scores and quotes. A missing line, a withheld rationale and an explicit empty code set carry different meanings.

Changing the selected run checkboxes can change the paired cohort. In **Session view**, **All sessions** lists unavailable sessions separately when their saved transcript changed or is missing. See [metric definitions](metrics.md) and the [site walkthrough](../reference/eval-site.md).

## Clinician detection results

The **Clinician detection** tab shows accuracy, total estimated cost and failure counts by run. **Per session** shows the human label and each run's predicted labels for that session. When scored repeats agree, the table shows one label. When they differ, it lists the labels in repeat order. A run with no scored repeats for a session shows n/a. **Cost by session** shows each run's mean cost per repeat for that session. Both sections start collapsed. Terminal runs with only failures still show their failure counts and available costs. In run details, click a done unit's row in **Unit progress** to open its **Unit output** popup and see the saved predicted and confirmed speakers. [Clinician detection metrics](metrics.md#clinician-detection)
