# Architecture

**Audience:** clinicians, contributors, and coding agents.

In the shipped walking-session fixture, speaker A is the clinician and the change goal is “walk more during the working week.” The report covers the whole 22-turn transcript. The report marks “Is it all right if we spend our time on that?” in turn `t2` as Seeking Collaboration. It counts six questions, two simple reflections and four complex reflections. The reflection-to-question ratio is `(2 + 4) / 6 = 1.0`. [Transcript fixture](../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/transcript.json) · [Report fixture](../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/report_no_rating.json)

## Product

A session starts with a recording, a transcript, or an AI practice interview. A recording goes through upload checks and speech-to-text. A transcript can go directly to the speaker-confirmation step. The API starts the first run when the transcript, clinician selection and change goal are ready. The worker runs the engine and saves the report. The browser shows progress and opens the report when it is ready. During a practice interview, the browser uses the product API to create and end the interview and upload the recording. It exchanges live audio with the voice relay, which uses Firestore directly for interview state.

```mermaid
flowchart TD
    Web["Product web app"] --> Api["Product API"]
    Web -->|Live audio| Voice["Practice interview relay"]
    Voice --> State["Interview state in Firestore"]
    Api --> State
    Api -->|Recording| Stt["Validate and transcribe"]
    Api -->|Transcript upload| Gate["Transcript, speaker and goal ready"]
    Stt --> Gate
    Gate --> Worker["Queue and worker"]
    Worker --> Engine["MITI engine"]
    Engine --> Report["Saved report and evidence"]
    Report --> Web
```

| Component | Responsibility |
| --- | --- |
| [Web](../onolys/web/README.md) | The React app handles uploads and speaker selection. It reads a Firestore status record and fetches session and report details through the API. |
| [API and worker](../onolys/api/README.md) | The `/v1` API checks ownership and manages session data, uploads and runs. The worker validates and transcribes recordings and publishes reports. The voice service relays practice interviews. |
| [MITI engine](../onolys/engine/README.md) | The Python package applies the MITI 4.2.1 protocol. Models propose codes, global ratings and tips. The engine checks evidence against the transcript, applies coding rules, computes counts and summary scores, and assembles the report. |
| [Infrastructure](../onolys/infra/README.md) | Firebase Hosting serves the app and routes `/v1` to Cloud Run. Firestore stores records, Cloud Storage holds recordings and larger artifacts, and Cloud Tasks queues work. Terraform defines staging and production resources. |

The API and eval backend share service adapters for Firestore, Cloud Storage, Firebase Authentication, Cloud Tasks and speech-to-text. The API also uses adapters for transactional email and Gemini Live. [Service adapters](../onolys/api/src/onolys_api/external/)

The sessions feature owns Firestore records for sessions, recordings, transcripts and idempotency. The usage feature owns user quota and daily usage records. [Session documents](../onolys/api/src/onolys_api/sessions/docs.py) · [Usage documents](../onolys/api/src/onolys_api/usage/docs.py)

## Eval

The evaluation site uses the same engine to compare model configurations on saved or uploaded sessions. A launch creates one saved run per selected evaluation and compatible model combination. A run records the pinned inputs and repeat count. Each cell handles one session and one repeat for that run. Compare reads saved outputs and, when available, human reference labels. The walking fixture illustrates what a coded output looks like. In an eval comparison, the presence of that type of output and the available human labels determine which metrics can be shown.

```mermaid
flowchart TD
    Web["Eval web app"] --> Api["Eval backend"]
    Source["Dataset or uploaded session"] --> Api
    Api --> Schedule["Scheduler"]
    Schedule --> Cell["Session, combination and repeat"]
    Cell --> Engine["MITI engine"]
    Engine --> Saved["Saved cell output"]
    Saved --> Compare["Compare and metrics"]
    Source -->|Human labels| Compare
    Compare --> Web
```

| Component | Responsibility |
| --- | --- |
| [Eval web](eval/reference/eval-site.md) | Select sessions and run configurations, inspect progress, and compare saved results. |
| [Eval backend](eval/reference/backend-api.md) | Serve the eval API, schedule cells, persist outputs, and check that compared runs used compatible pinned inputs. |
| [Eval core](../eval/core/) | Read datasets and compute metrics over saved engine outputs and any compatible human labels. |
| [Datasets](eval/reference/eval-datasets.md) | Manifests identify sessions and available reference labels. Coverage varies by dataset and metric. |

## Decisions

The [mission](mission.md) defines what the product codes and how readers should use the result. The [public API contracts](contracts/) document the wire format. Eval has its own backend and data store. The eval web app uses the backend for data access, and [eval Firestore rules](../eval/firebase/firestore.rules) deny direct client reads and writes.
