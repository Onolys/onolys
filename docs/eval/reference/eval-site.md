# Evaluation site

Audience: eval users.

To compare two model settings on the same reference input, open **New run**, select a dataset and set **Sessions to run**. The slider selects the first N sessions available for the task in manifest order. **Preview dataset** opens a sample transcript with available human codes and a player when a recording is published. Select compatible settings for both model combos within the same launch, then compare their saved runs from **History**.

## Access and inputs

Sign in at [the eval site](https://onolys-eval-app.web.app) with a verified, allowlisted account in the separate eval Firebase project. If the site reports an expired session, sign out and sign in again. All allowlisted users can read saved runs and results from both input modes. Only the owner can rerun, cancel or delete a run.

| Mode | What to provide |
|---|---|
| **Dataset** | Select a dataset and session count. The picker shows datasets available for the task, their source media and available labels. It starts on **CASAA MITI 4 coding-training practice sessions (role-plays)** when that dataset is available for the task. |
| **Upload** | Choose a recording, `transcript.v1` JSON, or UTF-8 plain text. Enter the change goal. Supply optional `gold.v1` labels, language and coded span as needed. For plain text, prefix clinician and client lines with `T:` and `C:`. Confirm the clinician when prompted. |

For signed recording uploads, keep the page open through upload and confirmation. This flow supports files up to 300 MiB. Choose **Prepare upload** to start. If you attach gold, keep the transcript selection and the gold's coded span the same. The upload record is accessible only to its owner. Saved run results can include content from the uploaded transcript. See [upload routes and limits](backend-api.md#upload-and-launch-details).

## Launch and manage results

1. Choose a **Task**: **Coding** or **Clinician detection**. Detection has no **Engines** choice and accepts chat and classifier models, including Jev. It runs one run per model combo, with a unit for each session and repeat.
2. For coding, select **Engines**, **Models**, **Tiers** and **Efforts**. Launch chat and classifier evaluations separately when their kinds are incompatible. The catalog marks the production default **(prod)**.
3. Choose **1** or **3** under **Runs per cell**. The preview shows valid and skipped combinations and the planned units. A launch can have up to 499 units.
4. Choose **Start run**. The run appears in **History** as queued while the worker prepares the inputs. If it finds a matching run, the new history entry shows a conflict. Submit the same settings again to open **Duplicate runs**, where you can open an existing match or choose **Run all anyway**.
5. A single saved run opens its details. A multi-run launch returns to **History**. Open a failed run for its error. The worker continues after the page closes.

The button you used shows a spinner while the request is pending. The site gives ordinary API requests 30 seconds. A timeout after sending a request can leave its outcome unknown. Check **History** before retrying a timed-out launch.

**History** loads the complete list of saved runs. **User** starts with **My runs** selected. Clear it to see everyone’s runs, or select individual creators. The filters offer values from the full list and the count at the bottom right shows how many runs match. The columns after the select box are Name, User, Dataset, Engine, Type, Model and Status, followed by the row action menu. Engine shows the saved protocol and short commit SHA. Model stacks the model, tier and effort. Engine version, tier and effort each have a filter. Type in the search box and press Enter or the search button to search saved settings, names and descriptions. Use the filter button to show or hide the multi-select filters. Drag a header edge or use its arrow keys to resize a column within the fixed table width. On small screens the rows stack.

| History action | Result |
|---|---|
| Run row | Click the row or focus it and press Enter to open its details. |
| Row action menu | Opens the run or its comparison when results are available. Owners can also re-run, cancel active runs and delete finished runs when those actions are available. |
| Select box | Picks any run you can compare or delete. A finished coding run needs completed units to be compared. A finished detection run can also be compared if it has failed units. |
| **Compare** | Opens Compare for the selection. Compare and Delete are disabled when the selection is empty. Compare allows up to four finished runs of the same task and source with at least one common session. The toolbar explains invalid comparisons. The same checkboxes can select finished runs across datasets for Delete. |
| **Delete** | Queues deletion for your selected finished runs and retries your failed deletions. The dialog waits for confirmation from the backend. It identifies failed or unconfirmed deletions so you can retry a failure or check the outcome again. Confirmed deletions are removed from the selection. |

Run details show saved configuration, progress, unit outputs and usage. Open **Config** to inspect the saved values. It lists the key facts as compact tiles, every session as a small chip, and the combo (engine, model, tier and effort) as matching chips, with the raw JSON behind a disclosure.

**Unit progress** is a table with the columns Session, Engine, Model, Tier, Effort, Attempt, Status, Stage and Result. Drag a header edge, or focus it and press the left and right arrow keys, to resize a column. The table width stays fixed. Type in the search box and press Enter or the search button to search every column. The filter button shows or hides a row of multi-select filters in the order Status, Engine, Model, Tier, Effort and Session.

| Unit row | Click opens |
|---|---|
| Failed | The error popup with the error meaning, copyable unit, session and error ids, and a link to the unit logs. |
| Done | The unit output popup with codes and globals, and the raw JSON behind a disclosure. |
| Queued, running or cancelled | Unit details with status, attempt, copyable unit and session IDs, and stage and logs when available. |

**Rerun** starts a run with the saved route, sessions and repeats using the installed engine. **Cancel run** stops units that have yet to start. Completed results remain available. **Delete** is available for your finished runs and failed deletions. It queues removal of the run’s saved reports and leaves datasets, gold and sessions in place. The detail page returns to **History** once the backend confirms deletion. History refreshes while deletions are pending and shows **Deletion failed** when the worker exhausts its retries.

## Inspect a comparison

Select up to four runs with finished results in **History** and choose **Compare**. Use the run checkboxes to adjust which runs contribute to results for the shared saved sessions. Unchecked runs stay available to select again. In **Overview**, check pairing, read the leaderboard and choose a line agreement metric. Use the **Confusion matrix** row and column pickers to compare human or run codes, then select a nonzero cell to open **Session view** with a code filter on each of the two lanes. Those filters are the **Human code** and per-run **A code**, **B code** filters, which you can also set by hand.

Use **More analysis** for reliability and a chart of count error against turns, words or cost. In **Session view**, select a transcript row to see the line in context, with saved codes, run reasons and any human note. In **Global view**, select a session to see its four ratings and expand a run's **Reasons** section to see the saved rationale and evidence. The same coded input can give several different answers across repeats.

Detection runs open a **Clinician detection** view with a leaderboard. Open **Per session** to see human and model labels, or **Cost by session** to see each run's average cost per repeat. Both tables start collapsed. Select runs of the same task.

The session transcript table uses a dash for missing or empty codes. Jev supplies classifier probabilities in saved unit output and leaves global reasons, evidence and tips empty. In a multi-version comparison, **Show changes** displays engine and protocol release notes. [Compare guide](../concepts/compare.md), [metrics](../concepts/metrics.md).
