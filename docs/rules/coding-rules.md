# Coding rules

**Audience:** contributors and coding agents.

Apply to all code in this repo (`onolys/` and `eval/`; Python and TypeScript). Read before changing code. Numbers are stable; PRDs and reviews cite "rule N".

Enforcement: the reviewer reads these rules against the diff. Detected duplicates under rule 18 also block CI. **Block** = structural, must be fixed; **Flag** = style or convention, raise it; **Defer** = stated, not applied yet. Task specs say "follow `docs/rules/coding-rules.md`".

## Structure

1. **Group code by feature and use three shared folders in the API.** (Block)
   - Keep feature logic and its models and storage operations in the owning package, such as `sessions/models.py`, `sessions/docs.py` and `sessions/inputs.py`. API feature packages can import one another.
   - Use `routes/` for FastAPI endpoints and their request and response models, such as those in `routes/sessions.py`. Call features from endpoints to carry out the work.
   - Use `external/<service>/` as the API's entry point to outside services, such as Firestore, Cloud Tasks, and speech-to-text providers.
   - Use `utils/` for shared helpers such as configuration, logging, and HTTP handling.
   - Keep app assembly in `app.py` and `factory.py` at the API package root alongside `__init__.py`. Only assembly and tests can import `routes/`.
   - Imports within the API go from `app.py` / `factory.py` → `routes/` → feature packages → `external/` → `utils/`. Imports may skip layers.

2. **Keep what belongs together in one file; split by feature, never by size.** (Flag)
   - Do: put one feature in one file. Split when the file holds two features, not when it gets long. `audio/validate.py` stays one file as long as it only validates audio.
   - Don't: split a file because of its length, or add a line-count limit or CI gate.

3. **Libraries plus YAML; the runner loops the list.** (Block)
   - Do: write steps as library functions, list them in YAML, resolve by `@step` name.
   - Don't: branch with `if/elif` on step kinds in the runner.
   ```yaml
   - use: rules.max_per_volley
     with: {n: 1}
   ```

4. **One folder per evaluation type; one pipeline YAML per evaluation.** (Block)
   - Do: in `onolys_engine/config/`, give each evaluation a folder such as `evaluations/miti/` with one `pipeline.yaml`. Put prompts, report layout and schemas used by several evaluations in `shared/`, and shared protocols in `protocols/`.
   - Do: place standalone pipelines outside the evaluation catalog under `config/pipelines/<name>/pipeline.yaml`.
   - Don't: use a base pipeline plus override files.

5. **Package boundary: engine = `Engine.run` plus one public types module.** (Block)
   - Do: keep product features (STT, voice, rating, scenarios) in the product; import only the public surface: `from onolys_engine import Engine, EngineError`.
   - Don't: reach into internals such as `onolys_engine.implementation.steps.prepare.prepare`.
   - Sanctioned helpers beyond `Engine.run`, all exported from the package root: `make_client`, `make_model_client`, `LLMConfig`, `fixture_client` (build the engine's model client), `list_presets`, `PresetInfo` (preset catalog), `fixture_transcript` (fixture STT), `CLINICIAN_DETECTION_PIPELINE`, `Engine.detect_clinician`, `Engine.clinician_detection_model`, `Engine.should_detect_clinician` and `ClinicianDetection` (clinician detection), `TranscriptTurn`, `InputError`, `LLMError`, `LLMCreditsExhausted` (types and errors the API maps), `fixture_reply` (scripted fixture replies in tests), `is_transient` (retry classification), `LOG_FIELDS`, `LITELLM_LOGGERS` (log privacy), `MODEL_KINDS` (model kinds), `Engine.tips_show` (how many tips the product displays), `check_coded_span`, `SESSION_TOO_LONG_MESSAGE`, `MITI_MAX_CODED_MINUTES`, `TRANSCRIPT_MAX_TURNS`, `TRANSCRIPT_MAX_TURN_CHARS` (coded-portion and transcript limits). Eval alone may also read `Engine.evaluations()`, `Engine.allowed_pipeline`, and `Engine.line_comparison` and import the named helper set in `onolys_engine.support` (`__all__` lists it). Anything else, including `log_event`, is not imported: the product logs through `onolys_api.utils.log.emit`.
   - Allowed exception: eval-only optional fields in the shared report contract (e.g. `classifier`), which must be null in the product.

6. **Dev tools live in `tools/` and are not shipped.** (Flag)
   - Do: put them in `onolys/engine/tools/`.
   - Don't: mix them into the shipped package.

## Code shape

7. **Classes for major concepts; functions otherwise.** (Flag)
   - Do: use a class for a major concept even if only one variant exists today (more are likely): a converter base plus one small class per dataset. Use plain or static functions for everything else. Apply judgment and the code principles.
   - Don't: over-engineer, or nest inheritance deeper than one level (base plus subclass, no more).

8. **Generic base function plus thin named wrappers.** (Flag)
   - Do: `get_doc(path, Model, uid)` with `get_session(uid, sid)` only filling its parameters.
   - Don't: put logic in the wrappers.

9. **One implementation per piece of logic; inject a stub client at the lowest layer.** (Block)
   - Do: tests and dev use an LLM fixture client, a local-folder blob client, an in-process queue, an email recorder. The Firestore stub is the Firestore emulator.
   - Don't: write parallel fake classes or an in-memory Firestore.

10. **Constants: one `constants.py` per package.** (Block)
    - Put engine constants in [`onolys_engine/implementation/utils/constants.py`](../../onolys/engine/src/onolys_engine/implementation/utils/constants.py) and API constants in [`onolys_api/utils/constants.py`](../../onolys/api/src/onolys_api/utils/constants.py). Eval keeps its constants under `eval/`. Use `constants.ts` per TypeScript app or package.
    - Put collection names, storage paths, limits, model IDs, and state names in these modules. Put per-environment values in env YAML or env vars.
    - Don't: scatter literals elsewhere.

11. **One source per instruction.** (Block)
    - Do: generate shared prompt or rule text from one file. Render MITI definitions from `onolys_engine/config/protocols/miti-4.2.1/definitions/*.md` into every evaluation's prompt.
    - Don't: copy the text into several places.

## Docs and tests

12. **Plain-words comment on every named function and class.** (Flag) Every named function, method, class and React component in a package's `src/` has a 1-2 line comment: Python docstring, TS `/** ... */`. Say what it does, and why if not obvious. Don't restate the name, reference spec or planning ids (`PRD R6`, `SP09`, `FX46`), or describe types the signature already shows. Exempt: lambdas, inline callbacks, nested helpers, `__init__`/dunders, tests, `tools/`, `scripts/`, generated files. Lint enforces public Python functions, methods and classes and all top-level TS functions and classes.

13. **One `architecture.md`, kept current, instead of ADRs.** (Flag)
    - Do: update it when the design changes.
    - Don't: add new ADRs.

14. **Tests mirror source; behaviour-named files.** (Flag)
    - Mirror `onolys/api/src/onolys_api/audio/validate.py` with `onolys/api/tests/audio/test_validate.py` and `onolys/web/src/features/session/` with `onolys/web/tests/features/session/`. Keep shared helpers in `tests/helpers/`.
    - Don't: scatter helpers or name files after implementation details.

## UI and clean-up

15. **`onolys/web` shared UI is the design system.** (Block)
    - Do: themes, tokens, reusable components, shell pieces (header, footer, account menu, theme toggle, sign-in) and generic helpers (`format`) live in `onolys/web/src/design-system/`. `eval/web` imports them through its alias. A feature keeps only what is specific to it.
    - Don't: re-implement shared UI inside a feature or in `eval/web`.

16. **No legacy or compat code before launch.** (Block)
    - Do: delete old setups, shims, migration and guard tests, legacy CSS layers. Git history is the archive.
    - Don't: keep dead code "just in case".


## Dependencies

17. **Use the library; don't rebuild it.** (Block)
    - Do: use the vendor or library's built-in feature and its documented test hooks. Before writing infrastructure code, look up the documented way and follow it. Examples: Firebase Admin `verify_id_token`, with `FIREBASE_AUTH_EMULATOR_HOST` set only in tests and local dev; Firebase emulators for Auth and Firestore; `google.oauth2.id_token` for Google OIDC tokens; `@firebase/rules-unit-testing` for rules.
    - Don't: write custom versions of what a dependency already does (token verifiers, cert caches, retry/backoff wrappers, fake auth modes). Don't hand-roll mocks of a vendor SDK when the vendor ships an emulator. Don't add guards or branches for settings prod never sets, or keep setup that exists only for history.
    - Tests: prefer the vendor emulator or the library's test utilities over custom fakes. A fake is allowed only when no official emulator or test utility exists, and then at the lowest layer (rule 9). Turn test settings on for tests only; never affect prod.

## Duplication and config

18. **No duplicated code.** (Block)
    - Do: when logic or UI repeats with small changes, make one shared function or component that takes parameters. Applies to Python and TypeScript, and across `onolys/` and `eval/`: eval imports `onolys/` code, it never copies it.
    - Don't: copy a block and tweak it, or keep two near-identical components or functions.
    - Enforcement: `repo-duplicates` fails CI when `jscpd` finds a clone under the policy in `.jscpd.json`. Reviewers also apply this rule during code review.

19. **One source of truth for config.** (Block)
    - Do: each config value lives in one file. All config lives under `onolys/` (for example `onolys/infra/{models,prices}.yaml`). `eval/` keeps only its report YAMLs and dataset data. Eval reads config from `onolys/`.
    - Don't: keep a config file or value under `eval/`, or the same value in two files.

20. **The engine stands alone.** (Block)
    - Keep the product API and eval downstream of the engine. Engine code imports only engine modules, the standard library, and its own third-party dependencies.
    - Define shared limits, types, and messages once in the engine. The API and eval import them from its public interface under rule 5.
    - Read product and engine config directly in eval. When eval needs different settings, extend the product config with only the differences. See [core rule 3](core-rules.md).

21. **Separate shipped engine configuration from internal code.** (Block)
    - Keep the engine package's YAML, Markdown and JSON configuration in `onolys_engine/config/`, and its internal Python code in `onolys_engine/implementation/`. Keep `__init__.py`, `public.py`, `support.py` and `CHANGELOG.md` at the package root.
    - Document the connection between each configuration file and its loader. See [core rule 4](core-rules.md).

22. **Product web features carry their analytics.** (Block)
    - Do: when adding or changing a product feature in `onolys/web/`, read [`analytics-rules.md`](analytics-rules.md) and apply it in the same diff.
    - Don't: treat a feature diff that lacks the analytics those rules require as complete.

23. **Error codes live in one registry, one doc page and one web module.** (Block)
    - Do: when adding or changing an error code, edit all three in the same diff: the `ErrorCode` member in [`utils/error_codes.py`](../../onolys/api/src/onolys_api/utils/error_codes.py) (code, HTTP status, category, message, refund, `job_only`, `eval_error`, `log_only`), the table in [`error-codes.md`](../onolys/reference/error-codes.md), and the web's message and flags in [`errorCodes.ts`](../../onolys/web/src/api/errorCodes.ts). In code, raise with an `ErrorCode` member only: `raise ApiError(ErrorCode.X, detail=..., exc=...)`. The status and the user-facing message come from the registry, and every code, including adapter codes that only reach logs, is an `ErrorCode` member. The response has no `field`. Eval (backend and web) follows the same rule: raise only with `error(ErrorCode.X, detail=..., exc=...)` from [`errors.py`](../../eval/backend/src/onolys_eval_backend/errors.py), and store failures with `failed_update(ErrorCode.X)`. Instance facts go in `detail=`: a message built with the real values (`f"recording size {size} exceeds limit {limit}"`), never fixed text and never PHI (no transcript text, filenames, emails or raw uids; ids, sizes, types, limits and states are fine). `detail=` and `exc=` are internal, logged together in one event and never in the response.
    - Don't: write a bare code string (`"no_speech"`) in API code, write a user-facing message or status at a raise site, or keep a second message, status, category or refund table.

24. **One function per operation; no stacked wrappers.** (Block)
    - Do: give each operation one function. When it needs more, extend that function with a parameter or a return field. Example: `detect_clinician` returns the record, so there is no `detect_clinician_record` on top of it.
    - Don't: add a function whose only job is to call another wrapper. This is stricter than rule 8: a thin wrapper must call the generic base function, never another wrapper. Reviewers apply this with rule 18.

25. **Write each message, description, or prose string as one literal.** (Flag)
    - Keep the literal on one source line, even when it exceeds the usual line length.
    - Use a single multiline literal when the output requires line breaks. Preserve the intended line breaks and indentation.
    - Keep independent fields, markup nodes, and other structured values separate.
