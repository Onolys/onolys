# What eval measures

Audience: eval users and contributors.

In the saved synthetic case [`counts_golden`](../../../eval/fixtures/compare/counts_golden.json), the human reference for item `syn-01` counts 10 Questions. Three repeats of `miti` return 8, 10 and 12. The [worked calculation](metrics.md#worked-example) gives a mean absolute miss of 1.33 Questions. A single repeat would show only one of those results.

Eval is an internal, allowlisted comparison of how closely Onolys MITI 4.2.1 coding matches the available human labels. Use it to choose and track the engine and model settings used in production. The production evaluation is `miti`. Eval runs it alongside other MITI evaluations on the same inputs.

| Source | What it can measure |
|---|---|
| Private reference dataset with counts, globals or line labels | Agreement on the labeled items, including derived scores when the required labels exist |
| Private upload with optional human gold | The same agreement measures wherever the upload supplies labels |
| Session without MITI labels | Saved coding output, repeat agreement where applicable, time, failures and cost |

Read the [dataset coverage](datasets.md) before interpreting agreement. A source marked high or low quality supplies a session label rather than a set of MITI scores. The available labels support comparison against that reference. Official MITI validation and clinical judgment are outside the [Onolys mission](../../mission.md).

Eval also runs **clinician detection** to measure whether a model can identify the clinician from the opening turns. The reference answer is the confirmed clinician speaker for each session. See [clinician detection metrics](metrics.md#clinician-detection).

## From input to comparison

```mermaid
flowchart TD
    Launch["Launch with a task, sessions, models and repeats"]
    Launch -->|"request"| Matrix["Check the task, model and session choices"]
    Matrix -->|"valid combinations"| Pin["Pin inputs, model route and available reference labels"]
    Pin -->|"frozen inputs"| Runs["Save runs for the selected task"]
    Runs -->|"saved runs"| Scheduler["Scheduler queues a cell for each session and repeat"]
    Scheduler -->|"queued cell"| Worker["Cell worker loads pinned inputs"]
    Worker -->|"coding"| Coding["Engine runs the selected MITI evaluation"]
    Worker -->|"detection"| Detect["Engine identifies the clinician and worker checks the answer"]
    Coding --> Output["Save cell output, timing and usage"]
    Detect --> Output
    Output -->|"finished runs"| Compare["Compare finished runs and inspect evidence"]
```
Source: [Launch and run creation](../../../eval/backend/src/onolys_eval_backend/runs/create.py), [matrix](../../../eval/backend/src/onolys_eval_backend/matrix.py), [input pinning](../../../eval/backend/src/onolys_eval_backend/eval_sessions.py), [scheduler](../../../eval/backend/src/onolys_eval_backend/scheduler/tick.py), [cell worker](../../../eval/backend/src/onolys_eval_backend/cell_worker.py), [coding comparison loader](../../../eval/backend/src/onolys_eval_backend/compare/loader.py) and [detection comparison loader](../../../eval/backend/src/onolys_eval_backend/compare/detection.py).

## Who decides what

| Decision | Who decides |
|---|---|
| Reference labels and their coverage | Human annotators and the dataset mapping |
| Task, coding evaluation, model combo and repeats | Eval user, within the compatible options and launch limit |
| Candidate codes, global ratings and the predicted clinician | The selected chat model or classifier |
| Published counts, evidence placement and agreement | Engine and eval code apply rule checks, align saved evidence and compute metrics |

A model can produce several repeats over one transcript. More repeats show how much that model varies. Human-to-human agreement needs a second human reference, which the current [baseline](metrics.md#reliability-and-operations) does not have.
