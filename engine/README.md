# Onolys engine

`onolys-engine` codes transcripts against MITI 4.2.1. It ships three evaluations:
`miti` (batched behaviour codes, globals, scoring and tips), `oneshot-single`
(one structured model reply per run) and `oneshot-split` (parallel whole-span codes and
globals, then tips from the representative reading). All use the same evidence verification,
scoring, tip validation and report schema. Each evaluation runs from its own `pipeline.yaml`.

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
without a model call. `run()` returns the output, artifacts and provenance.

## Layout

- `src/onolys_engine/engine.py`, `loader.py`, `runner.py`, `state.py`: load and run steps.
- `steps/`: registered operations; `scoring/`: counting, aggregation, quote location and provenance.
- `models/`, `request.py`, `transcript_v1.py`: structured inputs and outputs.
- `llm/`: messages, structured replies, LiteLLM and the shared recording/replay client.
- `constants.py`: shared roles, stages, errors, text and locate limits, env names and defaults.
- `evaluations/<name>/`: one pipeline, prompts, schemas, few-shot examples and fixtures.
- `protocols/miti-4.2.1/`: manual definitions, counting rules, caps and summary formulas.
- `tools/`: `regen_goldens.py`, `live_check.py`; these are not shipped.

Evaluation policy such as duration, word and batch limits and tolerated drop rate lives
in the pipeline. Model capabilities and optional deployment overrides come from
`MODELS_FILE` and `ROUTES_FILE`; defaults live in `constants.py`. `LLM_PROVIDER` and
`LLM_MODEL` select a model together, `LLM_EFFORT` selects effort, `LLM_RESPONSE_FORMAT`
selects structured output and `LLM_RECORD=1` records replies. `DEFAULT_PRESET` selects
a preset. Replay never falls back to the network.

## Public imports

Import caller-facing names from `onolys_engine`. `__init__.py` exports `Engine` and the
names declared in `public.py`. The API boundary is enforced by the import-linter
contract in `api/pyproject.toml`, including all engine submodules.

The engine-facing surface is `Engine`, `RunRequest`, `RunOptions`, `EngineResult`,
`Transcript`, `TranscriptTurn`, `CodedSpan`, `ProtocolInfo`, `Tip`, `PresetInfo`,
`list_presets`, `ProgressCb`, `Stage`, `StageStatus`, `LLMClient`, `make_client`,
`LOG_FIELDS`, `log_event`, the engine and LLM error classes, and `is_transient`.

Also public, because the api builds on them: `LLMConfig`, `FixtureClient`, `MetricsCollector`
(`make_client`, `RunOptions` and the stub client), `SttRun` (a `RunRequest` field) and
`Engine.validate` (output issues for adapters that do not run the engine). `combo_routes`,
`load_models`, `models_path`, `EFFORTS` and `resolve_preset` serve the api's eval-only route
override and go with eval mode.

## Tests and checks

From the repository root:

```bash
uv run --package onolys-engine pytest engine -m 'not live'
uv run --package onolys-engine ruff check engine
(cd api && uv run --package onolys-api lint-imports pyproject.toml)
```

Unit tests mirror source modules under `tests/`, `tests/steps/`, `tests/scoring/`,
`tests/models/` and `tests/llm/`. Evaluation integration tests live under
`tests/evaluations/`, tool tests under `tests/tools/`, and shared builders under
`tests/helpers/`. `test_equivalence.py` replays the recorded provider payload and
report baselines; `test_golden.py` and the one-shot pipeline tests check full reports.
`tests/golden/` and `tests/fixtures/equivalence/` hold the recorded proof artifacts.
Live checks require provider credentials and explicit `-m live`.

Record the single-call payload and report offline with
`uv run --package onolys-engine python engine/tools/regen_goldens.py --evaluation oneshot-single`.
It combines the verified MITI fixture replies; no provider is called.

Record split-call payloads and their report with the same offline tool:
`uv run --package onolys-engine python engine/tools/regen_goldens.py --evaluation oneshot-split`.
Both one-shot variants honour `n_runs`; aggregate statistics cover every successful reading,
and tips use the representative run. Split preserves the shared globals and tips retries;
invalid code output fails without parsing retries, quote-drop retries or batch halving.
