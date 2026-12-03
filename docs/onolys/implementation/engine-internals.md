# Engine internals

**Audience:** contributors changing or testing a MITI evaluation.

`Engine.load("miti")` opens the bundled [MITI pipeline](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/pipeline.yaml). Its `use: segment.volleys` entry runs the Python step that groups clinician turns into volleys. The YAML picks the steps, their order and their settings. Python implements the steps and checks how they are wired.

```mermaid
flowchart LR
    PipelineYaml["pipeline.yaml"] --> Pipeline["load_pipeline → Pipeline"]
    AllowedYaml["allowed_pipelines.yaml"] --> Allowed["load_allowed_pipelines → AllowedPipeline"]
    Allowed --> Pipeline
    ProtocolYaml["protocol.yaml"] --> Protocol["load_protocol → ProtocolInfo"]
    Pipeline --> Engine["Engine → runner → State"]
    Protocol --> Engine
    InfraYaml["routes.yaml, models.yaml, prices.yaml"] --> Llm["load_registry, load_models, PriceBook.from_yaml"]
    Llm -->|"client and usage"| Engine
```
Source: YAML loader headers in [pipeline.yaml](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/pipeline.yaml), [allowed_pipelines.yaml](../../../onolys/engine/src/onolys_engine/config/contracts/allowed_pipelines.yaml), [protocol.yaml](../../../onolys/engine/src/onolys_engine/config/protocols/miti-4.2.1/protocol.yaml), [routes.yaml](../../../onolys/infra/prod/routes.yaml), [models.yaml](../../../onolys/infra/models.yaml) and [prices.yaml](../../../onolys/infra/prices.yaml), and loader docstrings in [loader.py](../../../onolys/engine/src/onolys_engine/implementation/core/loader.py), [allowed_pipelines.py](../../../onolys/engine/src/onolys_engine/implementation/core/allowed_pipelines.py), [protocol.py](../../../onolys/engine/src/onolys_engine/implementation/core/protocol.py), [engine.py](../../../onolys/engine/src/onolys_engine/implementation/core/engine.py), [routes.py](../../../onolys/engine/src/onolys_engine/implementation/llm/routes.py), [models.py](../../../onolys/engine/src/onolys_engine/implementation/llm/models.py) and [prices.py](../../../onolys/engine/src/onolys_engine/implementation/llm/prices.py).

## How the engine runs a pipeline

1. The loader imports the step library to populate the `@step` registry, expands `include` paths relative to the evaluation folder, and resolves each `use` name to a callable. It checks the `with` arguments against that callable's signature and checks that earlier steps provide its required state slots. A coding pipeline must match a segmenter and coder in the allowed-pipeline table, which also supplies the required model kind. [Loader](../../../onolys/engine/src/onolys_engine/implementation/core/loader.py) · [Step registration](../../../onolys/engine/src/onolys_engine/implementation/steps/__init__.py)
2. The engine loads the protocol named in the pipeline and creates a fresh `State` for each attempt. State carries the transcript, intermediate results and warnings. Its `RunCtx` holds shared services and settings such as the model client and protocol. The runner executes entries in order. `parallel` branches work on shallow copies and merge their declared writes. `repeat` resets per-run slots and collects successful readings. A `stage` marks a progress boundary. [Engine](../../../onolys/engine/src/onolys_engine/implementation/core/engine.py) · [Runner](../../../onolys/engine/src/onolys_engine/implementation/core/runner.py) · [State](../../../onolys/engine/src/onolys_engine/implementation/core/state.py)
3. The engine validates the report if the pipeline names an output schema. It returns the report, artifacts and run information, including usage across output validation attempts. `Engine.check_input()` runs the early steps to select the coded span and check it before a model call. All five evaluations use the same input-check block. It checks the 6,000-word limit first, then the 25-minute limit when duration is known. It warns for a known duration below 10 minutes. The full readiness check requires a change goal, five clinician turns and three client turns. It warns when the language code does not start with `en`, ignoring case. [Engine](../../../onolys/engine/src/onolys_engine/implementation/core/engine.py) · [Input checks](../../../onolys/engine/src/onolys_engine/config/shared/input_checks.yaml) · [Readiness check](../../../onolys/engine/src/onolys_engine/implementation/steps/prepare/checks.py) · [Limits](../../../onolys/engine/src/onolys_engine/implementation/utils/constants.py)

## Where to make changes

| Location | What it holds |
|---|---|
| [Evaluation config](../../../onolys/engine/src/onolys_engine/config/evaluations/) | One `pipeline.yaml` per evaluation, with step arguments such as batch limits and tolerated drop rate, plus evaluation-specific prompts and any packaged fixtures. |
| [Shared config](../../../onolys/engine/src/onolys_engine/config/shared/) | Framing prompts, report layout, output schemas and input checks. Prompt paths are relative to the evaluation folder. |
| [MITI protocol](../../../onolys/engine/src/onolys_engine/config/protocols/miti-4.2.1/) | MITI definitions, instructions, few-shot sources, counting rules, caps and summary formulas. The protocol loader reads the definitions, instructions and examples. Steps combine these with prompt templates. JSON examples for codes and globals are lists of records with `input` and `output` objects. |
| [Config contracts](../../../onolys/engine/src/onolys_engine/config/contracts/) | The supported segmenter and coder pairs and their required model kinds. |
| [Runtime core](../../../onolys/engine/src/onolys_engine/implementation/core/) | Pipeline and protocol loaders, runner and state, request and transcript models, and runtime fixtures. |
| [Step modules](../../../onolys/engine/src/onolys_engine/implementation/steps/) | `prepare`, `segment`, `code`, `score` and `report` steps, with common prompt and reply helpers. |
| [Scoring](../../../onolys/engine/src/onolys_engine/implementation/scoring/) and [report](../../../onolys/engine/src/onolys_engine/implementation/report/) | Counts, aggregation, quote location, result models, provenance, report models and layout loading. |
| [Model clients](../../../onolys/engine/src/onolys_engine/implementation/llm/) and [utilities](../../../onolys/engine/src/onolys_engine/implementation/utils/) | Model routes, messages, structured replies, LiteLLM and fixture clients, plus shared constants, errors, validation, text and logging helpers. |
| [Tools](../../../onolys/engine/tools/) and [test fixtures](../../../onolys/engine/tests/fixtures/) | Local tools for recording goldens, running live checks and writing schemas. The runtime stub uses the three JSON fixtures under the [MITI evaluation](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/). |

The model client reads the route file selected by `ROUTES_FILE`. The staging and production files extend the shared settings, which include presets. The [model catalog](../../../onolys/infra/models.yaml) describes capabilities, tiers and supported efforts. The loader uses `MODELS_FILE` when set and otherwise looks one directory above the selected routes folder. `PRICES_FILE` can point to the [fallback price catalog](../../../onolys/infra/prices.yaml). The resolver prefers LiteLLM's reported cost and leaves usage unpriced when neither source supplies a rate. [Staging routes](../../../onolys/infra/staging/routes.yaml) · [Production routes](../../../onolys/infra/prod/routes.yaml) · [Shared routes](../../../onolys/infra/routes-base.yaml) · [LLM client and route overrides](llm-client.md)

## Add a step or evaluation

1. Put a new step in the appropriate step module. Register it with `@step("group.name", ...)` and write the callable as `fn(state, **settings) -> State`. Declare required earlier outputs with `needs` and outputs with `writes`. The runner uses `writes` to merge parallel branches. For a new module, import it in the step library so registration runs when the loader imports the library. [Decorator](../../../onolys/engine/src/onolys_engine/implementation/core/runner.py) · [Step library](../../../onolys/engine/src/onolys_engine/implementation/steps/__init__.py)
2. Reference the step by its registered name using `use`, and pass its settings with `with`. For a new evaluation, add a folder under [evaluation config](../../../onolys/engine/src/onolys_engine/config/evaluations/) with its own `pipeline.yaml`. Use the shared input checks and point it to the MITI protocol and applicable output schema. Apply the [allowed-pipeline contract](../concepts/miti-protocol-and-allowed-pipelines.md) when selecting its segmenter and coder. `Engine.evaluations()` finds the new folder by its pipeline file.
3. Check that `Engine.load()` accepts the wiring. Cover the step in the corresponding [implementation tests](../../../onolys/engine/tests/implementation/) and the evaluation in the [evaluation tests](../../../onolys/engine/tests/evaluations/). Use the fixture client to validate structured replies locally. [Engine test commands](../../../onolys/engine/README.md#tests-and-checks) · [Fixture client](../../../onolys/engine/src/onolys_engine/implementation/llm/fixture_client.py)

## Public imports

Import `Engine`, caller-facing types such as `RunRequest`, `RunOptions` and `Transcript`, errors and client helpers from `onolys_engine`. The package entry point exports `Engine` and the names listed in `public.py`. The product API enforces this boundary through import-linter. Eval can also import the named helpers in `onolys_engine.support` for volleys, merged codes, turn selection, formulas, routes and model catalogs. [Package exports](../../../onolys/engine/src/onolys_engine/__init__.py) · [Public names](../../../onolys/engine/src/onolys_engine/public.py) · [API import contract](../../../onolys/api/pyproject.toml) · [Eval support](../../../onolys/engine/src/onolys_engine/support.py)
