# MITI protocol, evaluations and model combos

Audience: clinicians and contributors.

The walking fixture records protocol version **4.2.1**. Its report gives a Technical Global of 4.0 from Cultivating Change Talk 4 and Softening Sustain Talk 4. The formula comes from the protocol. The production `miti` evaluation determines which steps collect, check and report those values. [Walking report](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/report_no_rating.json), [protocol definition](../../../onolys/engine/src/onolys_engine/config/protocols/miti-4.2.1/protocol.yaml).

| Term | What it identifies |
|---|---|
| Protocol | MITI 4.2.1 item definitions, rules, caps and summary formulas. |
| Evaluation | The ordered pipeline that applies the protocol to a transcript. |
| Allowed pipeline | A segment and coder pair with its required model kind. [Allowed pipelines table](../../../onolys/engine/src/onolys_engine/config/contracts/allowed_pipelines.yaml) |
| Model combo | In eval, a model, tier and effort. The catalog checks which combinations the configured evaluations can use. |
| Engine version | The installed engine release that ran the evaluation. The engine change log records code and protocol changes. |

The product uses `miti`. Its configured preset resolves model routes. Eval can select a compatible combo and pin its route for comparison across engine versions. Keep the protocol version, evaluation name, model combo and engine version together when reading a result. [Product routes](../../../onolys/infra/prod/routes.yaml), [shared model catalog](../../../onolys/infra/models.yaml), [eval combos](../../eval/concepts/combos-and-runs.md), [engine change log](../../../onolys/engine/src/onolys_engine/CHANGELOG.md).

## Shipped evaluations

| Evaluation | How it produces the coding |
|---|---|
| `miti` | Codes batches of clinician volleys and rates globals in parallel. A focused reflection review precedes the rules, scoring and tips. |
| `miti-parts` | Splits clinician turns into smaller text parts, then codes those parts with a chat model. It keeps separate global rating and tips steps. |
| `miti-jev` | Runs a classifier on text parts and global ratings. Its saved classifier output includes probabilities. Global reasons and evidence are empty, and this evaluation omits the global cap and tips steps. |
| `oneshot-single` | Requests codes, globals and tip proposals in one structured reply per repeat. Engine steps still check and assemble the result. |
| `oneshot-split` | Requests whole-span code proposals and global ratings separately, then proposes tips after scoring. |

Each [evaluation pipeline](../../../onolys/engine/src/onolys_engine/config/evaluations/) loads the same [input checks](../../../onolys/engine/src/onolys_engine/config/shared/input_checks.yaml). A **part** is a bounded piece of a clinician turn with offsets into the underlying text. A **volley** groups clinician speech for coding and counting. More than one part can occur within a turn or volley. [Segmentation code](../../../onolys/engine/src/onolys_engine/implementation/steps/segment/segment.py).
