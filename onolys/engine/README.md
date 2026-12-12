# Onolys engine

`onolys-engine` codes transcripts against MITI 4.2.1. It ships five evaluations:
`miti` (batched behaviour codes, globals, scoring and tips), `miti-parts` (codes parts
within volleys), `miti-jev` (Jev classifier for codes and globals), `oneshot-single`
(one structured model reply per run) and `oneshot-split` (parallel whole-span codes and
globals, then tips from the representative reading). Each evaluation runs from its own
`pipeline.yaml`.

```python
from onolys_engine import Engine, RunOptions, RunRequest, Transcript

engine = Engine.load("miti")
transcript = Transcript.model_validate(transcript_data)
result = await engine.run(
    RunRequest(transcript=transcript, speaker_map={"subject": "A"}, change_goal="Walk more"),
    RunOptions(),
)
```

`Engine.evaluations()` lists the shipped evaluations. `Engine.load()` also accepts an
evaluation folder. `output_schema()` returns its output contract; `protocol()` returns
manual metadata; `check_input(transcript, coded_span)` runs the pipeline's early checks
without a model call. `Engine.line_comparison` reads the pipeline's support for comparing
coded transcript lines. Its values are `with_reasons`, `quote_only`, and `none`. A pipeline
that omits `line_comparison` defaults to `none`. `run()` returns the output, artifacts and
provenance. Eval reads `Engine.allowed_pipeline` to find the model kind required by the
loaded evaluation.

The [MITI pipeline](src/onolys_engine/config/evaluations/miti/pipeline.yaml) runs
`prepare.detect_clinician` with Jev when no clinician speaker is assigned. A caller can
use `should_detect_clinician(speaker)` to check for that condition and
`detect_clinician(turns, llm=client)` to run only the declared detector. Eval loads the
[standalone pipeline](src/onolys_engine/config/pipelines/clinician_detection/pipeline.yaml)
with `Engine.load(CLINICIAN_DETECTION_PIPELINE)` and can pin a detection model.
For a direct MITI `Engine.run()` call without a clinician speaker, supply a client in
`RunOptions(llm=...)` with both the configured detection route and the scoring routes.

See [CHANGELOG](src/onolys_engine/CHANGELOG.md) for engine releases.

See [engine internals](../../docs/onolys/implementation/engine-internals.md) for the package layout, pipeline loader and public imports.

## Tests and checks

From the repository root:

```bash
uv run --package onolys-engine pytest onolys/engine -m 'not live'
uv run --package onolys-engine ruff check onolys/engine
(cd onolys/api && uv run --package onolys-api lint-imports pyproject.toml)
```

Unit tests for the engine internals mirror source modules under `tests/implementation/`.
Evaluation integration tests live under
`tests/evaluations/`, tool tests under `tests/tools/`, and shared builders under
`tests/helpers/`. `test_equivalence.py` replays the recorded provider payload and
report baselines; `test_golden.py` and the one-shot pipeline tests check full reports.
`tests/golden/` and `tests/fixtures/equivalence/` hold the recorded proof artifacts.
Live checks require provider credentials and explicit `-m live`.

Record the single-call payload and report offline with
`uv run --package onolys-engine python onolys/engine/tools/regen_goldens.py --evaluation oneshot-single`.
It combines the verified MITI fixture replies; no provider is called.

Record split-call payloads and their report with the same offline tool:
`uv run --package onolys-engine python onolys/engine/tools/regen_goldens.py --evaluation oneshot-split`.
Both one-shot variants honour `n_runs`; aggregate statistics cover every successful reading,
and tips use the representative run. Split preserves the shared globals and tips retries;
invalid code output fails without parsing retries, quote-drop retries or batch halving.
