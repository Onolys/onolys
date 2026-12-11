# Evaluation site

Audience: eval users.

To compare two model settings on the same reference input, open **New run**, select a dataset and set **Sessions to run**. The slider selects the first N sessions in manifest order. Select compatible settings for both model combos within the same launch, then compare their saved runs from **History**.

## Access and inputs

Sign in at [the eval site](https://onolys-eval-app.web.app) with a verified, allowlisted account in the separate eval Firebase project. If the site reports an expired session, sign out and sign in again.

| Mode | What to provide |
|---|---|
| **Dataset** | Select a dataset and session count. The picker shows source media and available labels. Use **Share run results with other eval users** only when the reference run should be visible to other allowlisted accounts. |
| **Upload** | Choose a recording, `transcript.v1` JSON, or UTF-8 plain text. Enter the change goal. Supply optional `gold.v1` labels, language and coded span as needed. For plain text, prefix clinician and client lines with `T:` and `C:`. Confirm the clinician when prompted. |

For signed recording uploads, keep the page open through upload and confirmation. This flow supports files up to 300 MiB. Choose **Prepare upload** to start. If you attach gold, keep the transcript selection and the gold's coded span the same. Runs from uploads are private. See [upload routes and limits](backend-api.md#upload-and-launch-details).

## Launch and manage results

1. Choose a **Task**: **Coding** or **Clinician detection**. Detection has no **Engines** choice and accepts chat and classifier models, including Jev. It runs one run per model combo, with a unit for each session and repeat.
2. For coding, select **Engines**, **Models**, **Tiers** and **Efforts**. Launch chat and classifier evaluations separately when their kinds are incompatible. The catalog marks the production default **(prod)**.
3. Choose **1** or **3** under **Runs per cell**. The preview shows valid and skipped combinations and the planned units. A launch can have up to 499 units.
4. Choose **Start run**. If **Duplicate runs** lists saved matches, open an existing run or choose **Run all anyway** to repeat the launch.
5. A single saved run opens its details. A multi-run launch returns to **History**. The worker continues after the page closes.

**History** lists saved runs with the columns Engine, Engine version, Dataset, Eval type, Model, Tier, Effort and Status. Drag a header edge, or focus it and press the left and right arrow keys, to resize a column. The table width stays fixed. Type in the search box and press Enter or the search button to search saved settings, names and descriptions. The filter button shows or hides a row of multi-select filters in the order Engine, Engine version, Dataset, Eval, Model, Tier, Effort and Status. The count of runs shown sits at the bottom right.

| History action | Result |
|---|---|
| Click a row | Opens Compare when the finished run has completed units or when a finished detection run has failed units. Otherwise opens run details. |
| Select box | Picks up to four finished runs to compare. |

Run details show saved configuration, progress, unit outputs and usage. Open **Config** or **View JSON** to inspect saved values. **Re-run** starts a private run with the saved route, sessions and repeats using the installed engine. **Cancel run** stops units that have yet to start. Completed results remain available.

## Inspect a comparison

Select up to four eligible runs in **History** and choose **Compare**. In **Overview**, check pairing and the count-error verdict. Use **Deep dive** for line, slot and global evidence, and **More analysis** for cost, reliability and the human baseline. Switch the **Globals** chips or select a turn in **Line view** for individual evidence and any available human notes. The same coded input can give several different answers across repeats.

Detection runs open a **Clinician detection** view with a leaderboard, a correct-over-scored grid and cost by session. Select runs of the same task.

The line table displays n/a with a reason when an output cannot be scored. Jev supplies classifier probabilities in saved unit output and leaves global reasons, evidence and tips empty. In a multi-version comparison, **Show changes** displays engine release notes. [Compare guide](../concepts/compare.md), [metrics](../concepts/metrics.md).
