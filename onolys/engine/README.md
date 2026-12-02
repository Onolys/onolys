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

See [CHANGELOG](src/onolys_engine/CHANGELOG.md) for engine releases.

## Layout

- `src/onolys_engine/implementation/core/` holds the runner, pipeline and protocol loaders, request and transcript models, and runtime fixtures.
- `implementation/steps/` groups registered operations under `prepare/`, `segment/`, `code/`, `score/`, and `report/`, with shared helpers in `common/`.
- `implementation/scoring/` holds counts, aggregation, quote location, result models, and provenance. `implementation/report/` holds the report models and layout loader.
- `implementation/llm/` holds messages, structured replies, the LiteLLM client, and the fixture client.
- `implementation/utils/` holds shared constants, errors, output validation, and text and logging helpers.
- `config/evaluations/<name>/` holds each evaluation pipeline and its own prompts and fixtures.
- `config/shared/` holds shared prompts, checks, report layout and schemas.
- `config/contracts/allowed_pipelines.yaml` lists the allowed segment and coder pairs and their required model kinds.
- `config/protocols/miti-4.2.1/` holds manual definitions, instructions, few-shot examples, counting rules, caps and summary formulas.
- `tools/`: `regen_goldens.py`, `live_check.py`, `write_schemas.py`; these are not shipped. Only `config/evaluations/miti/fixtures/evaluation/{transcript,miti_result,report_no_rating}.json` ship as fixtures; test data lives in `tests/fixtures/`.

Every pipeline pulls in one input-check block, `config/shared/input_checks.yaml`
(`- include: ../../shared/input_checks.yaml`), so a session passes or fails identically in all five
evaluations. It caps the selected portion at 6,000 words and 25 minutes (words checked first),
warns below 10 minutes, requires a change goal, at least five clinician and three client turns,
and warns for language codes outside the `en` prefix (case-insensitive). Preflight selects the
span and runs the duration and word checks without requiring a change goal or speaker roles.
`miti-jev` keeps no `globals.cap` and no tips step: its globals come from the classifier's
probabilities and carry no reason or evidence text.

Batch limits and tolerated drop rate live in the pipeline. Model capabilities and optional
deployment overrides come from
`MODELS_FILE` and `ROUTES_FILE` (required; the engine has no built-in routes). The default
`segment.volleys` policy lives in `implementation/utils/constants.py`. A pipeline can override it. `LLM_PROVIDER` and
`LLM_MODEL` select a model together and `LLM_EFFORT` selects effort. `DEFAULT_PRESET`
selects a preset. Tests build `FixtureClient` directly. It validates replies locally and records
`fixture` as the route's model and provider. Few-shot prompt examples must be JSON objects with
`input` and `output` objects. Malformed files raise configuration errors with the file name and
the example number or JSON location when available.

Usage uses LiteLLM's calculated cost when available. If LiteLLM cannot map the model to a price,
the shared price resolver checks `PRICES_FILE`. Usage stays unpriced if neither source has a rate.

## Public imports

Import caller-facing names from `onolys_engine`. `__init__.py` exports `Engine` and the
names declared in `public.py`. The API boundary is enforced by the import-linter
contract in `onolys/api/pyproject.toml`, including all engine submodules.

The engine-facing surface is `Engine`, `RunRequest`, `RunOptions`, `EngineResult`,
`Transcript`, `TranscriptTurn`, `CodedSpan`, `Tip`, `PresetInfo`,
`list_presets`, `ProgressCb`, `Stage`, `make_client`,
`LOG_FIELDS`, `log_event`, the engine and LLM error classes, and `is_transient`.

Also public, because the api builds on them: `LLMConfig`, `FixtureClient`, `MetricsCollector`
(`make_client`, `RunOptions` and the stub client), and `SttRun` (a `RunRequest` field).

Eval alone also imports the named helper set in `onolys_engine.support` (volleys, merged codes,
turn selection, formulas, route and model catalog loaders); its `__all__` is the one list.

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
