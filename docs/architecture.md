# Architecture

**Audience:** clinicians, contributors, and coding agents.

In the shipped walking-session fixture, speaker A is the clinician and the change goal is “walk more during the working week.” The report covers the whole 22-turn transcript. The report marks “Is it all right if we spend our time on that?” in turn `t2` as Seeking Collaboration. It counts six questions, two simple reflections and four complex reflections. The reflection-to-question ratio is `(2 + 4) / 6 = 1.0`. [Transcript fixture](../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/transcript.json) · [Report fixture](../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/report_no_rating.json)

## Product

A product session starts with an uploaded recording or a saved AI practice interview. The API requires a final change goal before completing the upload. The worker validates and transcribes the recording. The standalone clinician detection pipeline configures a separate worker task for transcripts that need a clinician assignment. That task uses TypeSafe Jev and records its result when reserving the coding run. A transcript with a complete role assignment goes straight to scoring. An empty detector step list disables model-based detection. The detector pipeline file is required, and unreadable or invalid configuration fails processing. Completing a regular recording upload charges the coding allowance. At the cap it returns `429 monthly_cap_reached`. The worker saves the report and the browser opens it when it is ready. [Clinician detection model](onolys/reference/infra.md#clinician-detection-model) · [Usage](onolys/concepts/usage.md)

During a practice interview, the browser uses the product API to create and end the interview and upload its recording. The browser exchanges live audio with the voice relay, which uses Firestore directly for interview state.

```mermaid
flowchart TD
    Recording["Upload recording"] -->|"audio file"| Audio["Validate and transcribe recording"]
    Goal["Save change goal"] -->|"required at upload completion"| Audio
    Audio -->|"pipeline calls for detection"| Clinician["Identify the clinician"]
    Clinician -->|"clinician assigned"| Queue["Queue coding run"]
    Audio -->|"roles already assigned"| Queue
    Queue -->|"worker starts the engine"| Prepare["Prepare and segment transcript"]
    Prepare -->|"volleys"| Code["Code, rate and score"]
    Code -->|"codes, ratings, scores"| Assemble["Generate tips and build report"]
    Assemble -->|"report saved"| Ready["Report ready"]
```
Source: [Audio upload and completion](../onolys/api/src/onolys_api/routes/audio.py), [transcription](../onolys/api/src/onolys_api/transcription/transcribe.py), [change goal submission](../onolys/api/src/onolys_api/routes/rating.py), [clinician detection](../onolys/api/src/onolys_api/pipeline/clinician_detection.py), [run reservation](../onolys/api/src/onolys_api/pipeline/reservations.py), [worker dispatch](../onolys/api/src/onolys_api/routes/tasks.py), [clinician detection pipeline](../onolys/engine/src/onolys_engine/config/pipelines/clinician_detection/pipeline.yaml), [MITI pipeline](../onolys/engine/src/onolys_engine/config/evaluations/miti/pipeline.yaml) and [report publication](../onolys/api/src/onolys_api/pipeline/run.py).

The engine marks roles (`prepare.mark_roles`), selects the coded span (`prepare.select_span`), runs input checks and groups turns (`segment.volleys`). It proposes behavior codes and global ratings in parallel (`llm.code_batches` and `llm.rate_globals`), then reviews reflection labels (`llm.judge_reflections`). A client response ends a clinician volley when the preceding clinician turn's final coded utterance is a reflection (`segment.split_on_reflection`). The engine then applies caps and coding rules (`globals.cap` and `rules.apply`) before `score.count` and `score.formulas`. After `aggregate.runs`, `llm.tips` proposes transcript-based tips and `report.build` assembles the report. [Volley splitting](../onolys/engine/src/onolys_engine/implementation/steps/segment/segment.py)

| Component | Responsibility |
| --- | --- |
| [Web](../onolys/web/README.md) | The React app handles uploads and the change goal. It reads a Firestore status record and fetches session and report details through the API. |
| [API and worker](../onolys/api/README.md) | The `/v1` API checks ownership and manages session data, uploads and runs. The worker validates and transcribes recordings and publishes reports. The voice service relays practice interviews. |
| [MITI engine](../onolys/engine/README.md) | The Python package applies the MITI 4.2.1 protocol. Models propose codes, global ratings and tips. The engine checks evidence against the transcript, applies coding rules, computes counts and summary scores, and assembles the report. |
| [Infrastructure](../onolys/infra/README.md) | Firebase Hosting serves the app and routes `/v1` to Cloud Run. Firestore stores records, Cloud Storage holds recordings and larger artifacts, and Cloud Tasks queues work. Terraform defines staging and production resources. |

The API and eval backend share service adapters for Firestore, Cloud Storage, Firebase Authentication, Cloud Tasks and speech-to-text. The API also uses adapters for transactional email and Gemini Live. [Service adapters](../onolys/api/src/onolys_api/external/)

The sessions feature owns Firestore records for sessions, recordings, transcripts and idempotency. The usage feature owns user quota and monthly usage records, and takes and refunds every unit in one place; see [Usage](onolys/concepts/usage.md). [Session documents](../onolys/api/src/onolys_api/sessions/docs.py) · [Usage documents](../onolys/api/src/onolys_api/usage/docs.py)

## Eval

The evaluation site uses the same engine to compare model configurations on saved or uploaded sessions. A coding launch creates one saved run per selected evaluation and compatible model combination. A detection launch creates one saved run per model combination. The backend saves the queued runs with their selected inputs and repeat count. A worker prepares the inputs and updates those same runs before scheduling model calls. Each cell handles one session and one repeat for that run. The Jev evaluation uses native Decisions for behavior coding and global ratings.

Compare uses the matching pinned sessions shared by all selected runs of the same task and input source.

Allowlisted users read the complete saved-run directory, saved outputs and comparison results. History defaults to the caller’s own runs and can show other creators. Upload endpoints remain owner-only, as do run cancellation, reruns and deletion. The API acknowledges deletions with `202` and the browser waits for the run to disappear or report a final worker failure. A final failure allows the owner to retry. Authenticated browser requests have a bounded wait, and the backend checks a client deadline before starting a submitted mutation. [Run access](../eval/backend/src/onolys_eval_backend/access.py), [run directory](../eval/backend/src/onolys_eval_backend/read_runs.py), [deletion worker](../eval/backend/src/onolys_eval_backend/eval_delete.py), [request deadline](eval/reference/backend-api.md#submission-deadline-and-deletion)

Eval and the product share the standalone clinician detection pipeline. Its detector selects opening turns from the two known speakers with the most words and replaces their labels with A and B. Chat models answer in structured JSON. Jev uses native Decisions to pick `clinician` or `client` for speaker A. The eval cell worker scores the answer against the session's pinned clinician. `load_detection_data` validates the selected runs and reads saved verdicts and costs for the detection report. Coding metrics use saved reports and any available human coding labels. [Engine detector](../onolys/engine/src/onolys_engine/implementation/core/engine.py), [eval cell worker](../eval/backend/src/onolys_eval_backend/cell_worker.py), [detection loader](../eval/backend/src/onolys_eval_backend/compare/detection.py), [detection metrics](eval/concepts/metrics.md#clinician-detection)

```mermaid
flowchart TD
    Web["Eval web app"] -->|"launch request"| Api["Eval backend"]
    Api -->|"saves queued runs and queues preparation"| Prepare["Preparation worker"]
    Source["Dataset or uploaded session"] -->|"sessions to pin"| Prepare
    Prepare -->|"pins inputs and queues a scheduling round"| Schedule["Scheduler"]
    Schedule -->|"queues one cell each"| Cell["Session, combination and repeat"]
    Cell -->|"pinned inputs"| Engine["Engine codes MITI or detects the clinician"]
    Engine -->|"coding report or clinician detection"| Saved["Saved cell output"]
    Saved -->|"finished outputs"| Compare["Compare and metrics"]
    Source -->|"Confirmed clinician for detection"| Cell
    Source -->|"Human reference labels for coding"| Compare
    Compare -->|"metrics and evidence"| Web
```
Source: [Run creation](../eval/backend/src/onolys_eval_backend/runs/create.py), [preparation worker](../eval/backend/src/onolys_eval_backend/runs/preparation.py), [scheduler](../eval/backend/src/onolys_eval_backend/scheduler/tick.py), [cell worker](../eval/backend/src/onolys_eval_backend/cell_worker.py), [engine detector](../onolys/engine/src/onolys_engine/implementation/core/engine.py), [coding comparison loader](../eval/backend/src/onolys_eval_backend/compare/loader.py) and [detection comparison loader](../eval/backend/src/onolys_eval_backend/compare/detection.py).

| Component | Responsibility |
| --- | --- |
| [Eval web](eval/reference/eval-site.md) | Select sessions and run configurations, inspect progress, and compare saved results. |
| [Eval backend](eval/reference/backend-api.md) | Serve the eval API, schedule cells, persist outputs, and check that compared runs used compatible pinned inputs. |
| [Eval core](../eval/core/) | Read datasets and compute metrics over saved engine outputs and any compatible human labels. |
| [Datasets](eval/reference/eval-datasets.md) | Manifests identify sessions, task eligibility and available reference labels. The eval backend serves bounded transcript excerpts and signed sample recording URLs. Coverage varies by dataset and metric. |

## Decisions

The [mission](mission.md) defines what the product codes and how readers should use the result. The [public API contracts](contracts/) document the wire format. Eval has its own backend and data store. The eval web app uses the backend for data access, and [eval Firestore rules](../eval/firebase/firestore.rules) deny direct client reads and writes.
