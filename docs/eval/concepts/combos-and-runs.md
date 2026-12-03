# Model combos, launches and runs

Audience: eval users and contributors.

The saved [`counts_golden`](../../../eval/fixtures/compare/counts_golden.json) scenario uses two session items and three repeats. For the `miti` evaluation and synthetic model combo `claude/synthetic-large/low`, that is one saved run with six planned units. Each unit pairs one session and one repeat with that evaluation and model combo.

| Term | Meaning |
|---|---|
| Evaluation | The engine pipeline for one kind of MITI coding, such as `miti` or `miti-jev`. |
| Model combo | A compatible model, tier and effort, expressed as `model/tier/effort`. The catalog derives model combos from the [model configuration](../../../onolys/infra/models.yaml). |
| Launch | One request that expands each selected evaluation and valid model combo into a saved run. |
| Run | One evaluation and model combo over the pinned sessions and repeat count, with a saved route and engine identity. |
| Unit or cell | One session and repeat within a run. A worker may need another attempt to finish it. |

A launch uses one or three repeats. Multiply sessions × evaluations × compatible model combos × repeats to count planned units. The backend rejects a launch above 499 units. MITI, MITI Parts and both oneshot evaluations require chat models. Jev requires a classifier. All five apply the same input checks. The coded portion can cover up to 25 minutes and contain up to 6,000 words. The catalog labels the production default using the production route settings. Eval execution resolves the run route from the eval execution configuration.

The run record stores the evaluation, protocol version, engine version and source commit, pinned inputs, and model route. A protocol version identifies the coding rules. The engine version identifies the installed implementation. The model combo identifies the model settings. A rerun checks its saved inputs and model kind and uses the installed engine with the saved route.

The scheduler records run progress and cell status in Firestore. The backend pins the transcript and gold in content-addressed blobs. It keeps short cell outputs inline and stores larger reports in the artifact bucket. Cancellation stops units that have yet to start while claimed units may finish. [Run creation](../../../eval/backend/src/onolys_eval_backend/runs/create.py), [session storage](../../../eval/backend/src/onolys_eval_backend/eval_sessions.py), [cell worker](../../../eval/backend/src/onolys_eval_backend/cell_worker.py).
