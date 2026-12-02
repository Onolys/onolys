---
status: draft
summary: Part 2 restructure of the Onolys repo (API external/routes/utils, engine config/implementation, web shared split, contracts, tests, infra, bucket rename), proposed as 6 sequential phases 02a-02f
date: 2026-12-02
---

# PRD: 02 Restructure — find any code by its folder name

Repo/branch: `/root/projects/onolys/onolys` · phases branch from `main` after 01 and after the previous phase merges (`chore/restructure-<phase>`).
Depends on: 01-cleanup merged (API-key feature, `addon`, dead tags, eval ffmpeg gone). Do not plan moves of `auth/api_keys.py`, `auth/routes.py`, `addon_path`.
Owns (files): `onolys/api/src/onolys_api/**`, `onolys/engine/src/onolys_engine/**` + engine tests/tools, `onolys/web/src/{shared,styles}`, `docs/contracts/public/**`, `onolys/api/tools/gen_contracts.py`, `scripts/ci/test_*`, `eval/scripts/ci/test_*`, `onolys/infra/**`, `eval/infra/**`, eval import lines (`eval/**/*.py`), `docs/rules/*.md` (rules R4-R8 only).
Shared with other sub-projects: `docs/rules/{coding,core,design,infra}-rules.md` (03 adds R1 into coding rule 12; 04 adds R9 to docs-rules), `.github/path-filters.yml`, `.github/workflows/*` (01 edits `prod-deploy-prod.yml`/`hosting_release.py`), `docs/**` links (04 rewrites prose; 02 only fixes links and paths CI breaks on), `onolys/engine/src/onolys_engine/CHANGELOG.md`.

## TL;DR

Brief Part 2 is 65 engine modules + 85 API modules + 45 eval importers + ~285 API and engine test files in motion, so it ships as **6 sequential PRs**: 02a single-source de-dup, 02b engine, 02c API (+ eval imports + contracts), 02d web + tests location, 02e infra + new buckets, 02f old-bucket delete. Semantic changes go first (small, reviewable); every later phase is `git mv` plus import rewrites, one atomic commit per move group, CI green at each commit. No user-visible behaviour change, except the single-source wording of the eval "session too long" text (owner-delegated, decision 55).

## Problem

[ev: `find onolys/api/src -name '*.py' | wc` → 85 files, 13,065 lines; 13 flat top-level modules + 13 folders]. Outside-service wrappers sit in product folders (`data/blobs.py`, `tasks/queue.py`, `auth/verify.py`, `email/providers.py`, `transcription/google_chirp.py`). Eval imports API internals in 45 files [ev: `grep -rl onolys_api eval --include=*.py` → 45] and keeps its own copies of engine facts [ev: `error_catalog.py:62` "25 minutes or 6000 words"; `eval/core/contracts.py` `TimeSpan|TurnSpan`]. Engine config (YAML/MD/JSON) is mixed with code in one flat package [ev: `ls onolys_engine` → 18 `.py` + `combos/ data/ evaluations/ protocols/`]. Eval infra root lives in `isolated-environment/` with local-only config; the "audio" bucket holds whole sessions.

## Goals / Non-Goals

Goals: every brief Part 2 bullet; each module has one obvious home; eval depends only on engine + `onolys_api.external|utils`; the engine stands alone; CI stays green and under 5 min per job at every commit.
Non-goals: behaviour changes, module-body rewrites, new features, Part 3 comments, Part 4 prose rewrite, Terraform module unification, renaming `ui/`, flattening `src/`, migrating consumers off `protocol.data` dicts (see D9).

## Requirements

| # | Requirement | Phase |
|---|---|---|
| RQ1 | Single source: `SESSION_TOO_LONG_MESSAGE`, `TRANSCRIPT_MAX_TURNS`, `TRANSCRIPT_MAX_TURN_CHARS`, `MODEL_KINDS` defined in the engine, exported from `onolys_engine`; API and eval import them; eval `CodedSpan` replaced by the engine's | 02a |
| RQ2 | Eval reads engine/product facts directly; its config extends, never copies (audit list in Architecture 1) | 02a |
| RQ3 | Engine: `config/` (all YAML/MD/JSON) + `implementation/` (code); `__init__.py`, `public.py`, `support.py`, `CHANGELOG.md` stay at top | 02b |
| RQ4 | Every engine-loaded YAML header names loader + class; every loader docstring names its YAML | 02b |
| RQ5 | `protocol.yaml` parsed into a checked Pydantic model (extra=forbid); `prices.yaml` validated at load | 02b |
| RQ6 | API: only `app.py`, `factory.py` at top; `external/`, `routes/`, `utils/` per path map; layer rules enforced by import-linter | 02c |
| RQ7 | Eval imports updated; ruff `banned-api` in `eval/backend/pyproject.toml` becomes a ban on feature packages | 02c |
| RQ8 | `docs/contracts/public/` grouped; `gen_contracts.py` writes groups; all readers updated | 02c |
| RQ9 | Web `shared/` dissolved per map; `styles/index.css` to `app/index.css` | 02d |
| RQ10 | Every test file lives in a `tests/` folder (CI scripts, infra scripts, firebase rules) | 02d |
| RQ11 | Infra: header line in each `environment` module; eval root flattened + `backend.hcl`/`terraform.tfvars` committed; `tf.sh eval`; secrets `latest`; stale paths fixed | 02e |
| RQ12 | Buckets `onolys-{staging,eval,prod}-sessions`; code/var/env `SESSION_BUCKET`; objects migrated staging then eval then prod; old buckets deleted | 02e, 02f |
| RQ13 | Rules R4-R8 land with their phase; existing rules whose paths moved are re-worded | per phase |
| RQ14 | Engine-touching phases (02a, 02b) bump `pyproject` minor, add `engine-vN` + `[Engine]` line, relock root `uv.lock` (core rule 1) | 02a, 02b |
| RQ15 | Each phase fixes every relative `docs/` link its moves break (`repo-docs-links` is Block) and updates code-adjacent path mentions; prose rewrite stays Part 4 | all |
| RQ16 | Tests follow their module (coding rule 14) in the same commit as the move | all |

## Architecture

### 0. Work order and phases

| Phase | Content | Why this order |
|---|---|---|
| 02a | De-dup + eval single-source; R4; engine bump #1 | Semantic edits on old paths: small diff, then later phases are pure moves |
| 02b | Engine restructure; R5; engine bump #2; web `gen:api` path, path-filters, eval image-scope test path | Engine is leaf; API/eval touch it only via `onolys_engine`/`.support` [ev: `grep onolys_engine\. api eval` → only `.support`, + 2 test imports `llm.litellm_client._usage`, `llm.prices`] |
| 02c | API restructure + eval imports + contracts grouping; R6 | Needs 02a constants in engine |
| 02d | Web shared split + `app/index.css`; tests location; R7, R8 | Disjoint files from 02c; may run parallel to 02c if workflow edits are merged first |
| 02e | Infra: flatten, `tf.sh eval`, secrets, headers, READMEs, new buckets (additive), `SESSION_BUCKET` rename | After 02c (config.py moved) |
| 02f | Old buckets removed from Terraform and deleted | Only after every env runs 02e code |

Rules for every commit: one move group = `git mv` + all reference rewrites (src, tests, tools, pyproject, Dockerfiles, workflows, path-filters, package.json, docs links) in the same commit; `ruff --fix` for import order; no compat shims (rule 16). Gate before each push: `grep -rn '<old path>'` → 0 outside `docs/agent_files/` and `CHANGELOG.md` history. CI runs tests (memory: tests in CI); local = ruff + typecheck only. Docker builds only in CI.

Commit order inside each phase:
- 02a: (1) engine adds constants + exports + bump; (2) API/eval swap to imports; (3) eval `CodedSpan` swap + regen eval web generated types; (4) rules R4.
- 02b: (1) data move to `config/` + `constants.py` dirs + 5 pipelines `../../shared` + `schema_path()` + wheel test + path-filters + web `package.json:18` + `sample.test.ts` + eval scope test; (2) `combos.yaml` rename; (3) py moves leaf-first: `utils` → `llm` (+4 merges) → `scoring` → `report` → `core` → `steps/<stage>`; (4) YAML headers + docstrings; (5) protocol model; (6) prices validation; (7) bump + changelog + `uv.lock` + R5.
- 02c: (1) `utils/` leaves (`constants config errors ids audio_formats paths`) ; (2) `utils/logging`, `utils/http`, `utils/transcript_input`, `utils/api_docs`; (3) `external/firestore`, `external/gcs`, `external/firebase_auth`, `external/cloud_tasks` (queue naming injected, see D5), `external/stt`, `external/email`; (4) `data/models|docs` split into `sessions/{models,docs}` + `usage/docs`; `tasks/claims` into `runner`; (5) `routes/*` one commit per file + `app.py` include list + `gen_contracts.py` imports; (6) contracts grouping + regen + readers; (7) pyproject ruff/import-linter + eval ruff + workflow smoke strings; (8) R6 + rule text.
- 02d: (1) web moves; (2) test-folder moves + workflow paths; (3) R7, R8.
- 02e/02f: see section 6.

### 1. De-dup list (RQ1, RQ2) — engine wording wins

| Item | Copies today | Winner / action |
|---|---|---|
| `SESSION_TOO_LONG_MESSAGE` | API `constants.py:114` ("The coded portion exceeds 25 minutes or 6000 words; supply a narrower coded_span."); engine `spans.py:33` ("coded portion exceeds N words; supply a narrower coded_span") and `checks.py:34` ("session longer than 25 min; ..."); eval `error_catalog.py:62` + generated `eval/web/.../metadata.ts:89`; web `errors.ts:17` (UI copy) | Engine has no single combined sentence, so the API sentence is promoted into `onolys_engine.constants`, built from `MITI_MAX_*`, exported. API `tasks/errors.py:88` and eval catalog import it; engine exceptions keep their diagnostics. Eval web metadata regenerated by `gen_contract.py`. Web UI copy stays [DEFERRED: TypeScript cannot import Python; separate audience] |
| `TRANSCRIPT_MAX_TURNS` (5_000), `TRANSCRIPT_MAX_TURN_CHARS` (20_000) | API `constants.py:200-201` only; no engine copy [ev: grep engine → 0] | Move definitions to engine (it owns the `Transcript` type); API `utils/transcript_input.py` imports. Eval gets them transitively |
| Eval hardcoded "25 minutes or 6000 words" | `eval/backend/.../runs/error_catalog.py:62` | Replace with engine constants (f-string) |
| Eval `CodedSpan = TimeSpan \| TurnSpan \| None` | `eval/core/contracts.py:19-42`; used in `manifest.py:62`, `gold.py:84`, `convert/base.py:203` (`isinstance(span, TimeSpan)`), backend `responses.py`, `uploads/validation.py` | Use `onolys_engine.CodedSpan \| None` (strict, same four fields); `isinstance` becomes `span.start_ms is not None`. Eval OpenAPI loses `TimeSpan/TurnSpan` components, so regenerate `eval/web/src/generated/schema.d.ts` and fix usages (`api.ts:24`) |
| `ModelKind = Literal["chat","classifier"]` | eval `constants.py:5` vs engine `MODEL_KINDS` | `Literal[*MODEL_KINDS]`; export `MODEL_KINDS` |
| `EVALUATION_IDS` tuple + `miti.yaml evaluations:` | eval `core/constants.py:4`, `reports/miti.yaml:1` vs `Engine.evaluations()` | Keep tuple (UI order, default first); add test `set(EVALUATION_IDS) == set(Engine.evaluations())`. [OPEN] O6 |

Engine public surface additions (`__all__`): `SESSION_TOO_LONG_MESSAGE`, `TRANSCRIPT_MAX_TURNS`, `TRANSCRIPT_MAX_TURN_CHARS`, `MODEL_KINDS`; coding rule 5 sanction list updated.

### 2. API path map (post-01) — `onolys/api/src/onolys_api/`

Layering (import-linter, replaces the 4 current contracts at `pyproject.toml:78-105`): `utils` imports no other layer; `external` imports `utils` only; features import `external` + `utils`; `routes` import features; only `app.py`/`factory.py` import `routes`.

| Current | New | Note |
|---|---|---|
| `app.py`, `factory.py`, `__init__.py` | same | `Healthz` + `/healthz` move to `routes/health.py` |
| `constants.py`, `config.py`, `errors.py`, `ids.py`, `audio_formats.py` | `utils/<same>` | `Settings.audio_bucket` → `session_bucket` in 02e |
| `logs.py` + `log_privacy.py` | `utils/logging.py` (merge) | name clash: both define `make_handler` (`logs.py:90`, `log_privacy.py:148`); rename the privacy one `make_structured_handler` (already the alias at `logs.py:32`); eval `logs.py:6` updated |
| `http.py` + `auth/cache.py` | `utils/http.py` (merge) | `ClientInfo` moves in from `data/models.py` (`http.py:15` imports it, so `utils` must own it) |
| `request_body.py` | `utils/request_body.py` | eval imports `bounded_stream`/`BodyLimitMiddleware`; merge into `http.py` is [OPEN] O2 |
| `api_docs.py` | `utils/api_docs.py` | used only by `app.py` |
| `dev_docs.py`, `static/` | `routes/dev_docs.py`, `routes/static/` | wheel `exclude` at `pyproject.toml:48` updated |
| `data/paths.py` | `utils/paths.py` | 26 importers |
| `data/blobs.py` | `external/gcs/blobs.py` | `BlobStore`, `GcsBlobStore`, `pack/unpack/drop`, `build_blobs` |
| `data/local_blobs.py` | `external/gcs/local.py` | decision 53 |
| `data/routes.py` | `routes/local_blob.py` | URL `/v1/_fake_blob` (`LOCAL_BLOB_ROUTE`) unchanged |
| `data/store.py` + `top_ref child_ref optional_doc` from `data/docs.py` | `external/firestore/store.py` | generic helpers only |
| `Doc`, `BlobPointer`, `utcnow` from `data/models.py` | `external/firestore/doc.py` | brief: "base `Doc`, `BlobPointer`" |
| rest of `data/models.py` (`SessionDoc`, `SessionStatusDoc`, `RecordingDoc`, `TranscriptDoc`, `IdempotencyDoc`, `SttInfo`, `StepRecord`, `UploadInfo`, `SessionError`, `SessionCancel`) | `sessions/models.py` | |
| `UserDoc` + `get_user`, `ensure_user` | `usage/docs.py` | fields are quota state (`limits`, `max_active_runs`, `active_runs`); callers `usage/limits.py:198`, `sessions/sweep.py:43`, `auth/deps.py:155` |
| session/recording/transcript/idempotency ops of `data/docs.py` | `sessions/docs.py` | `rating/docs.py:11` imports `session_ref`, `create_child` from there |
| `auth/verify.py` | `external/firebase_auth/verify.py` | eval `auth.py`, `allowlist.py` |
| `auth/deps.py`, `auth/__init__.py` | same | `__init__` stops re-exporting verifiers |
| `tasks/queue.py` | `external/cloud_tasks/queue.py` | needs naming injection (D5) |
| `tasks/claims.py` | merged into `tasks/runner.py` | brief; importers `pipeline/run.py`, `sessions/publication.py` |
| `tasks/{errors,handlers,runner}.py` | same | |
| `tasks/routes.py` | `routes/tasks.py` | |
| `transcription/__init__.py` (types, `words_to_turns`, `log_submit`, `finish_poll`) | `external/stt/types.py` | `canonical_audio_ref` → `transcription/transcribe.py` (sole caller, `transcribe.py:221`; it needs `RecordingDoc`) |
| `transcription/google_chirp.py`, `providers.py`, `chain.py` | `external/stt/{google_chirp,providers,chain}.py` | eval imports all three |
| `transcription/transcript.py` | pure parts → `utils/transcript_input.py`; `store_transcript` → `sessions/inputs.py` | eval imports `validate_transcript_input`, `parse_transcript_txt`, `speaker_samples`, `inferred_clinician_speaker`, `session_language`, `TranscriptInputError` (5 files); `store_transcript` has one caller (`inputs.py:45`) |
| `transcription/transcribe.py` | same | folder keeps one file |
| `email/providers.py` | `external/email/providers.py` | Resend sender + Firebase links; split into `resend.py`/`firebase_links.py` [OPEN] O5 |
| `email/service.py` | same | `email/routes.py` → `routes/email.py` |
| `audio/{ffmpeg,rules,uploads,validate}.py` | same | `audio/routes.py` → `routes/audio.py` |
| `pipeline/{engine,presets,reservations,run,start}.py` | same | `pipeline/routes.py` → `routes/runs.py` |
| `rating/{cards,docs,validate}.py` | same | `rating/routes.py` → `routes/rating.py` |
| `reports/docs.py`, `runs/docs.py`, `usage/{charge,limits}.py` | same | merge [OPEN] O3 |
| `sessions/{creation,deletion,inputs,lifecycle,publication,state,sweep}.py` | same | `sessions/routes.py` → `routes/sessions.py`; `sessions/input_routes.py` → `routes/transcript.py` |
| `voice/{docs,provider,relay,service}.py` | same | routes (`service.py:337-467` scenarios + interviews, `relay.py:499` websocket) → `routes/voice.py`; Gemini adapter in `provider.py` [OPEN] O1 |
| `usage/routes.py` | `routes/usage.py` | |

`routes/` files: `health sessions transcript audio rating runs usage voice email tasks` (brief) + `local_blob dev_docs` (my additions, endpoints). Pydantic request/response models stay with their route file; logic stays in features.

Tests move with the code (rule 14): `tests/data/*` → `tests/external/{firestore,gcs}/`; `tests/auth/test_verify.py` → `tests/external/firebase_auth/`; `tests/tasks/test_queue.py` → `tests/external/cloud_tasks/`; STT files of `tests/transcription/` → `tests/external/stt/`; `tests/emails/{test_providers,test_links}.py` → `tests/external/email/`; `tests/<feature>/test_routes.py` etc. → `tests/routes/test_<service>.py`; `tests/test_{config,errors,ids,logs,http}.py` → `tests/utils/`. API-key tests are gone via 01. Eval `tests/` stay in place.

### 3. Engine path map — `onolys/engine/src/onolys_engine/`

Config (`config/`; wheel ships them: hatch packages whole dir [ev: `test_wheel_contents.py` rglob over `PACKAGE_DIR`]):

| Current | New |
|---|---|
| `evaluations/{miti,miti-jev,miti-parts,oneshot-single,oneshot-split}/pipeline.yaml` + `prompts/*.md` | `config/evaluations/<same>/` (pipeline refs `../shared/` → `../../shared/`, 5 files) |
| `evaluations/miti/fixtures/evaluation/{transcript,miti_result,report_no_rating}.json` | `config/evaluations/miti/fixtures/evaluation/` |
| `evaluations/shared/{input_checks,report}.yaml`, `prompts/*.md` (4) | `config/shared/` |
| `evaluations/shared/schemas/{report,miti-result}.schema.json`, `data/transcript.v1.schema.json` | `config/shared/schemas/` (readers: `report/model.py:161`, `scoring/result.py:247`, `test_transcript_v1.py:77`, API `test_stt.py:137`, web `package.json:18`, `sample.test.ts:132,139`, `path-filters.yml:73-74`) |
| `protocols/miti-4.2.1/**` | `config/protocols/miti-4.2.1/**` |
| `combos/combos.yaml` | `config/contracts/allowed_pipelines.yaml` |

Code (`implementation/`):

| Current | New |
|---|---|
| `engine loader runner state request protocol transcript_v1 spans presets fixtures` | `implementation/core/` |
| `combos/__init__.py` (`Combo`, `load_combos`) | `implementation/core/allowed_pipelines.py` (`COMBOS_*` → `ALLOWED_PIPELINES_*`; class `Combo` and `Engine.combo` keep their names, eval `catalog.py:131` uses it) |
| `constants errors safe_log text_limits validate` | `implementation/utils/` |
| `llm/{decisions,fixture_client,litellm_client,models,prices,routes,schema}.py`, `__init__` | `implementation/llm/` |
| `llm/quiet` | merged into `litellm_client.py` (sole importer) |
| `llm/config` (`LLMConfig`) | merged into `types.py` (importers `litellm_client`, `llm/__init__`) |
| `llm/warm` + `llm/send` | `llm/calls.py` (importers `steps/llm_code.py:41`, `llm/__init__.py:13`) |
| `llm/provider_errors` | merged into `llm/errors.py` (importers `litellm_client`, `decisions`; no cycle: `errors` gains imports of `routes`, `types`, neither imports `llm.errors`) |
| `scoring/*` (10), `report/*` (4) | `implementation/scoring/`, `implementation/report/` |
| `steps/{prepare,checks}.py` | `steps/prepare/` |
| `steps/segment.py` | `steps/segment/` |
| `steps/{llm_code,jev,oneshot,llm_globals,llm_reflections,part_prompt}.py` | `steps/code/` |
| `steps/{score,aggregate}.py` | `steps/score/` (`globals.cap rules.apply score.count score.formulas aggregate.runs`) |
| `steps/{report,llm_tips}.py` | `steps/report/` |
| `steps/{prompt,replies}.py` | `steps/common/` (used by code, score and report stages [ev: `grep steps.prompt` → `llm_tips.py:63`, `score.py:12`]) |
| `__init__.py`, `public.py`, `support.py`, `CHANGELOG.md` | stay at top (decision 54 beats the design bullet that lists `support` under `core`) |

Dependents to update: `constants.py` dirs (`PACKAGE_DIR/EVALUATIONS_DIR/SHARED_DIR/PROTOCOLS_DIR/COMBOS_DIR`), `Engine.load` folder resolution, `fixtures.py:20`, `tools/{write_schemas,regen_goldens,live_check}.py`, `README.md`, `test_wheel_contents.py` `RUNTIME_FIXTURES`, API `tests/helpers/engine_data.py`, `eval/scripts/ci/test_check_image_scope.py:19`, `check_image_scope.py` (package folders must not be named `docs`/`web` [ev: regex line 22]). Engine tests move under `tests/implementation/<same layout>/`; `tests/evaluations/*`, `tests/fixtures`, `tests/golden` stay; tests using `Path(__file__).parents[n]` need the extra level. Protocol hash is content-only [ev: `hash_files` reads bytes, `provenance.py:92`], so moves do not change run identity.

YAML headers (RQ4), scope = YAML with a code loader: engine `config/**` 8 files, and the infra YAML loaded by engine/API (`models`, `prices`, `routes-base`, `{prod,staging}/routes`, `stt_providers`, `voice_providers`), and eval `reports/miti.yaml`. Dataset manifests/mappings/overrides are data, excluded. JSON has no comments: its loader docstring names it.

`protocol.yaml` (D9): Pydantic model for `pack_format id version source speaker_roles groups levels items rules summaries`, `extra="forbid"`, built in `core/protocol.py`; `ProtocolInfo.data` stays a dict from `model_dump` (25 dict-access sites in steps, 2 in eval stay valid [ev: `grep protocol.data` → 25 src, `formulas.py:10`, `reports_routes.py:74`]).
`prices.yaml` (D10): `PriceFile` model (non-negative finite rates, `rate_as_of` required with rates, extra=forbid) used by `PriceBook.from_yaml`; `ConfigError` on bad file; engine test loads the committed `onolys/infra/prices.yaml`.

### 4. Contracts grouping (RQ8) — `docs/contracts/public/<group>/`

| Group | Files (22 total) |
|---|---|
| `sessions/` | `create-session-request`, `create-session-response`, `session-detail`, `session-list` |
| `audio/` | `audio-upload-request`, `audio-upload-response`, `upload-limits` |
| `rating/` | `rating-card`, `rating-request`, `rating-saved`, `rating-view` |
| `transcript/` | `speakers-view`, `confirm-request`, `confirm-response`, `transcript-view` |
| `runs/` | `run-request`, `run-started`, `run-view`, `run-list`, `report-view`, `report-list` |
| `errors/` | `public-error-response` (hand-maintained; `git mv`, not generated) |

`gen_contracts.py`: `MODELS` keyed `"<group>/<stem>"`, output path `OUT_DIR/<group>/<stem>.schema.json`, `$id` stays `<stem>.schema.json`. The generator never deletes, so old flat files are `git mv`'d. Readers: `api/tests/conftest.py:15`, `test_public_contract.py:126,143,154`, `rating/test_validate.py:218`, `web/tests/api/errors.test.ts:20,199`, `utils/errors.py:20,108` docstrings (flow into `openapi.json:639` and `web/src/api/schema.d.ts:720`: regenerate), `api_docs.py:72`, `api/README.md:12`, `docs/contracts/README.md`, `prod-ci.yml:118`; `path-filters.yml:66` glob is recursive already.

### 5. Web (`onolys/web/src/`) — `shared/` split (RQ9)

Boundary: design-system may not import `@/`, `app/`, `api/`, `features/` [ev: `boundary.test.ts:13-17`]; eval/web imports `@ds` only and uses none of the `shared/` items [ev: `grep -rn shared eval/web/src` → 0]. So by R8 nothing is design-system except possibly `codepoints`.

| Item | Importers (evidence) | Destination | Why |
|---|---|---|---|
| `ErrorCard.tsx` | 11 files in 7 features | `src/api/ErrorCard.tsx` | imports `@/api/errors` (`messageForCode`), so cannot be `@ds`; no single feature owns it |
| `codedSpan.ts` (+ test) | `NewSessionPage.tsx:15` | `features/upload/` | imports `@/api/*`; one owner |
| `CodedSpanFields.tsx` | `NewSessionPage.tsx:14` | `features/upload/` | one owner |
| `goal.ts` (+ test) | `SetupFields`, `SetupFallback` (session), `InterviewPage` (interview), `NewSessionPage` (upload) | `features/session/` | rating-card goal of a session; cross-feature relative imports already exist (`../usage/useUsage`) |
| `SetupFields.tsx` | `InterviewPage:35`, `NewSessionPage:13`, `SetupFallback:11` | `features/session/` | same |
| `codepoints.ts` (+ test) | `session/SessionPage:16`, `report/sample.ts:7`, `report/codedRows.ts:3` | `features/report/` | report offsets are code points; eval does not use it. [OPEN] O4 |

`tests/shared/*` follow to `tests/features/<owner>/`. `styles/index.css` → `app/index.css` (`main.tsx:10`, `README.md:23`; only `@ds` alias imports inside, so no relative fixes). `src/shared/` and `src/styles/` deleted.

### 6. Infra and buckets (RQ10-12)

Tests location (RQ10): `scripts/ci/test_*.py` (6) + `test_path_filters.cjs` + `path_filters_cases.json` → `scripts/ci/tests/`; `eval/scripts/ci/test_*.py` (2) → `eval/scripts/ci/tests/`; `onolys/infra/scripts/test_*.py` (3) → `onolys/infra/scripts/tests/`; `onolys/firebase/rules-test/` → `onolys/firebase/tests/` [OPEN] O7. Test files that locate siblings by `Path(__file__).with_name` or `parents[2]` (`test_required_gate.py:11`, `test_hosting_release.py:16`, `test_seed_secrets.py:6`, `test_check_image_scope.py:7`, `test_path_filters.cjs:11,13`) get the extra level. Workflow edits: `prod-ci.yml:56,206,208,431,434`, `eval-ci.yml:61-62,64`, `repo-checks.yml:26,130,138,149`, `scripts/ci/package.json`.

Eval infra: `eval/infra/isolated-environment/*` → `eval/infra/` (`../modules/environment` becomes `./modules/environment`); `examples/*` replaced by committed `eval/infra/eval/backend.hcl` (`bucket="onolys-eval-tfstate" prefix="environment"`) + `terraform.tfvars` (example values, `session_bucket_name = "onolys-eval-sessions"`); drop `terraform.tfvars` from `eval/infra/.gitignore`. `tf.sh eval`: `-chdir=../../eval/infra`, `env_dir=eval/infra/eval`; skip `-var=environment=…` for eval (the eval root declares no `environment` variable [ev: `variables.tf` lists none; `tf.sh:30`]). `eval-ci.yml:73,79` working dir and `fmt -recursive ..` → `.`. Header line (RQ11) on `onolys/infra/modules/environment/main.tf` and `eval/infra/modules/environment/main.tf`. Stale paths: `onolys/infra/README.md` (`infra/tf.sh` → `onolys/infra/tf.sh`, `infra/scripts`, `infra/*.yaml`), both `services.tf:4` + `identity.tf:3` + workflow comments (`docs/reference/infra.md` → `docs/onolys/reference/infra.md`), `api/constants.py:18`.

Secrets → `latest`: remove `secret_versions` from `variables.tf` (product root, product module, eval root, eval module), `main.tf`, `services.tf`/`voice.tf` refs (`version = "latest"`), the validations, `required_secret_versions` locals, tftest cases (`environment.tftest.hcl` 73,381,423,542,584,634,645; eval `runtime.tftest.hcl`, `isolation.tftest.hcl`), `TF_VAR_secret_versions` text in both READMEs and the "Pinning and rotating" section of `docs/onolys/reference/infra.md` (replace with: update Secret Manager, then redeploy/restart). Live services keep numbered refs because Terraform ignores container env [ev: `services.tf:138-140,256-259`]; see O8.

Bucket migration plan (per env, order staging, eval, prod):

| Step | Action | Check |
|---|---|---|
| 1 | Commit E1 on branch: new var `session_bucket_name`, `google_storage_bucket.sessions` (same CORS, `uploads/` 1-day lifecycle, no versioning, soft-delete 0) + same IAM (`runtime-core/main.tf:152,205` equivalents incl. STT-agent prefix condition); old `audio` resource kept, marked temporary; `SESSION_BUCKET` added next to `AUDIO_BUCKET` in seed env | `tf.sh <env> plan`: additions only |
| 2 | `tf.sh <env> apply` (additive) | `gcloud storage buckets describe` shows CORS, IAM |
| 3 | `gcloud storage rsync --recursive gs://old gs://new` (server-side copy, no egress, re-runnable) | listing diff (name, size, crc32c) empty; object count and bytes equal |
| 4 | `gcloud run services update --update-env-vars SESSION_BUCKET=<new>` on every live service of that env (api, worker, voice; eval backend, worker) **keeping** `AUDIO_BUCKET`; old code ignores the extra var | required: new code needs the var at boot (`config.py:182`) and staging deploys on every push to `main` |
| 5 | Merge 02e (code renames `AUDIO_BUCKET`/`audio_bucket` → `SESSION_BUCKET`/`session_bucket` incl. `eval-deploy.yml:147`, `.env.example`, tests); staging deploy then eval deploy run | smoke upload → transcribe → report; browser signed PUT (CORS); read a pre-migration session transcript and report (read paths use `key`, not stored `uri` [ev: `blobs.py:unpack` uses `pointer.key`]) |
| 6 | Prod: repeat 1-4 before the release that carries new code; prod release via normal `prod-deploy-prod`; final `rsync` delta after traffic switches | same smoke on prod |
| 7 | 02f: remove old bucket resource, IAM, `audio_bucket_name`, `AUDIO_BUCKET` env on live services; empty then delete old bucket | `plan` shows only that removal; deletion last (versioning and soft delete are off, so it is irreversible) |

Rollback: until step 7, route traffic to the previous revision (`update-traffic`; revisions are immutable and still carry `AUDIO_BUCKET=old`); first `rsync new→old` if the new bucket received writes. After step 7 there is no data rollback, so step 7 waits for a clean smoke on all three envs.

### 7. Rules landing

| Rule | File and number | Phase |
|---|---|---|
| R4 | coding-rules 20 + core-rules 3 | 02a |
| R5 | coding-rules 21 + core-rules 4; coding rule 4 and 11 path text re-worded | 02b |
| R6 | coding-rules 1 rewritten (three API layer folders; merged with brief R6); rule 5 log-path sentence (`onolys_api.logs.emit` → `onolys_api.utils.logging.emit`); rule 10 (`utils/constants.py`, `implementation/utils/constants.py`) | 02c |
| R7 | infra-rules 3 | 02d |
| R8 | design-rules 7 | 02d |
| R1, R9 | not in 02 (03, 04) | — |

## Decisions

| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| D1 | Split 02 into phases | 6 PRs 02a-02f | One PR | ~500 moved files cannot be reviewed; semantic edits isolated from mechanical moves |
| D2 | De-dup before moves | 02a first | Dedup after moves | Smaller semantic diff; later phases are pure moves |
| D3 | `support.py` location | Top level, not `core/` | Move under `implementation/core` (brief design bullet) | Locked decision 54: stable eval import path |
| D4 | Data/doc models | `Doc`+`BlobPointer` to `external/firestore`; session docs to `sessions/`; `UserDoc` to `usage/docs.py`; `ClientInfo` to `utils/http.py` | Keep a `data/` folder (violates R6) | Layers: utils/external never import features; `UserDoc` holds quota fields |
| D5 | Queue naming | `external/cloud_tasks/queue.py` takes the task-name function as a constructor arg; `tasks/handlers.py` supplies it, wired in `app.py` | Leave `queue.py` importing `tasks.handlers` (`queue.py:29`) | External must not import features; keeps import-linter contract true |
| D6 | `transcript.py` split | Pure helpers to `utils/transcript_input.py`; `store_transcript` to `sessions/inputs.py` | Whole file to `external/` or features | Goal "eval depends on external/utils only"; eval imports six of its names |
| D7 | Voice-provider adapter | Stays in `voice/provider.py` for now | Move to `external/voice/` | Brief list omits it; file mixes types, clock, prompts, fixtures, adapter (O1) |
| D8 | Eval import guard | ruff `banned-api` bans feature packages (`sessions pipeline audio rating reports runs usage voice email tasks transcription auth app factory routes`) | Allow-list (ruff cannot) | Replaces the 21 stale entries at `eval/backend/pyproject.toml:52-72` |
| D9 | `protocol.yaml` model | Validate into Pydantic; keep `ProtocolInfo.data` dict | Migrate 25+ consumers to attributes | Typos fail at load now; consumer migration is churn with no new safety [DEFERRED] |
| D10 | `prices.yaml` | Pydantic `PriceFile`, `ConfigError` at load, committed-file test | Silent default (current `resolve_cost` swallows errors) | Typos must fail loud |
| D11 | Engine `Combo` naming | Keep `Combo`/`Engine.combo`; rename only YAML + loader module | Rename the class | Public property used by eval catalog; low value |
| D12 | Step helper home | `steps/common/{prompt,replies}` | Duplicate per stage; leave in `steps/` | Used by three stages |
| D13 | Web `ErrorCard` | `src/api/ErrorCard.tsx` | Generic DS card + 11 call-site edits | Smallest change; R8 satisfied (product-only) |
| D14 | Bucket old/new overlap | Additive bucket first, delete in 02f | In-place rename (replace) | Replace of a non-empty bucket fails or loses data; overlap gives rollback |
| D15 | Phase PR docs | Fix breaking links/paths per phase | Leave all to Part 4 | `repo-docs-links` blocks CI (docs rule 8) |

## Manual steps

- Owner reviews and merges each phase PR (agents never merge).
- Owner triggers the prod release that carries 02e code (step 6); agents run the migration commands.

## Risks / Open Questions

- [OPEN] O1 Gemini Live adapter (`voice/provider.py`, 494 lines: types, clock, personas, fixture audio, adapter) is an outside service not in the brief's `external/` list. Default: leave and note as R6 exception; alternative: split to `external/voice/` in 02c. Owner decides.
- [OPEN] O2 `request_body.py` into `utils/http.py`? Default: keep separate (eval imports its helpers alone; used directly by `routes/local_blob.py`, `routes/transcript.py`).
- [OPEN] O3 Merge candidates beyond the brief, all default NOT merged until owner OKs: `runs/docs.py` + `reports/docs.py` into one `pipeline/docs.py` (a report is a run's output, both persist under `sessions/{sid}`); engine `scoring/normalize.py` into `scoring/locate.py` (sole importer, exists only to normalize for locating); engine `spans.py` into `scoring/span.py` (both coded-span selection; `spans.py` is 35 lines, importers `prepare.py`, `checks.py`); `sessions/models.py` into `sessions/docs.py` (matches the other features' `docs.py` pattern). Rejected: `audio/rules.py` + `audio_formats.py` (`rules.py` imports config/presets, `audio_formats` is a deliberate leaf for eval); `steps/aggregate.py` + `score.py` (aggregate is its own step).
- [OPEN] O4 `codepoints.ts`: `features/report/` (default, R8-literal) vs `design-system/lib/` (generic, zero imports). Also `goal.ts`/`SetupFields.tsx` owner `features/session/` vs a new `features/setup/`.
- [OPEN] O5 Split `external/email/providers.py` into one file per service. Default: no.
- [OPEN] O6 Eval `EVALUATION_IDS`/`LINE_EVALUATIONS`/`EVALUATIONS_WITHOUT_REASONS` encode engine facts; default adds a drift test only; deriving them from the engine changes UI order.
- [OPEN] O7 Rename `onolys/firebase/rules-test/` to `tests/` so R7 has no exception (default yes; referenced at `prod-ci.yml:206,208`, `repo-checks.yml:149`).
- [OPEN] O8 Are live Cloud Run secret refs numbered today? Terraform edits cannot change them (env is deploy-owned). Cheapest test: `gcloud run services describe` on all five services, read-only. If numbered, one `gcloud run services update --update-secrets KEY=name:latest` per service per env (agent action, brief decision 49).
- [OPEN] O9 Object count and size of the three old buckets unknown (picks `rsync` vs Storage Transfer). Test: `gcloud storage du -s gs://<bucket>`.
- [OPEN] O10 Stored Firestore strings `BlobPointer.uri` and run `artifacts_prefix` embed the old bucket name; reads use `key`, so harmless, but verify one pre-migration report loads (step 5). Rewriting them is not planned.
- [OPEN] O11 Logging module name: brief says `utils/logging.py`; it shadows nothing under absolute imports but reads like stdlib in `utils/http.py` (`import logging` + the module). Default: follow the brief.
- [OPEN] O12 YAML-header scope: default includes `onolys/infra/*.yaml` and eval `miti.yaml`, excludes dataset YAML.
- [RESOLVED: auto-neutral] Message wording in 02a: API sentence promoted (engine has no combined sentence); eval "25 minutes or 6000 words" text changes slightly in the eval UI (accepted by decision 55).
- [RESOLVED: grep] Engine imports nothing from API/eval [ev: `grep onolys_api|onolys_eval onolys/engine/src` → 0], so R4's "stands alone" already holds.
- [RESOLVED: ev] Protocol/run hashes unaffected by moves (content hash).
- Risk: missed non-Python path (Dockerfile, workflow, `package.json`, docs). Mitigation: grep-old-path gate per commit, docker build + wheel test in CI. Known spots: `eval-ci.yml:192`, `eval-deploy.yml:196` smoke strings `from onolys_api import data, auth, tasks, transcription`.
- Risk: new `jscpd` clones after merges/moves (`repo-duplicates` blocks). Mitigation: read CI report per phase.
- Risk: `check_image_scope.py` forbids any package folder named `docs` or `web`; none is introduced.
- [DEFERRED] Web `errors.ts` "session too long" UI copy; consumer migration off `protocol.data`; stale API README prose beyond moved paths (Part 4).

## Acceptance Criteria

1. `ls onolys/api/src/onolys_api` shows only `__init__.py app.py factory.py external/ routes/ utils/` plus feature folders `audio auth email pipeline rating reports runs sessions tasks transcription usage voice`; no `data/`, no `static/`, no loose module besides the two.
2. `lint-imports` passes with the layer contracts; ruff passes in `onolys/api` and `eval/backend`; `grep -rn "onolys_api\.\(data\|logs\|log_privacy\|http\|request_body\|config\|constants\|errors\|ids\|audio_formats\|auth\.cache\|tasks\.queue\|transcription\.\(chain\|providers\|google_chirp\|transcript\)\)\b"` outside `docs/agent_files` → 0.
3. Every `eval/` import of `onolys_api` is under `external` or `utils`; eval `banned-api` list lists feature packages.
4. `ls onolys/engine/src/onolys_engine` shows `__init__.py public.py support.py CHANGELOG.md config/ implementation/`; `config/` holds all YAML/MD/JSON; `from onolys_engine.support import evaluate` works; `Engine.load("miti")` from the built wheel works (`test_wheel_contents.py`).
5. `Engine.evaluations()` returns the same five names; protocol and report hashes in goldens unchanged.
6. Each engine YAML under `config/` and the listed infra YAML opens with a header naming loader and class; each loader docstring names its YAML (a test greps both directions).
7. A typo key in `protocol.yaml` or a negative rate in `prices.yaml` fails load in a unit test; committed files pass.
8. `SESSION_TOO_LONG_MESSAGE`, `TRANSCRIPT_MAX_TURNS`, `TRANSCRIPT_MAX_TURN_CHARS`, `MODEL_KINDS` defined once (`grep -rn "= 5_000\|exceeds {MITI" onolys eval` → engine only); eval has no `class TimeSpan`/`TurnSpan`; `grep "25 minutes or 6000" eval` → 0.
9. Engine `pyproject` version rises one minor in each of 02a and 02b (on top of 01's bump), each with its own `engine-vN` heading and `[Engine]` line; `uv lock --check` clean.
10. `docs/contracts/public/` has exactly the six group folders with the 22 files listed; `gen_contracts.py --check` clean; `git diff --exit-code onolys/api/openapi.json docs/contracts/public` clean in CI.
11. `onolys/web/src/shared` and `src/styles` do not exist; `app/index.css` is imported by `main.tsx`; `npm run typecheck`, lint and the design-system boundary test pass.
12. No `test_*` file outside a `tests/` folder (`git ls-files | grep -E 'test_|\.test\.' | grep -v '/tests/'` → 0); CI workflows run the moved tests.
13. `eval/infra` has `backend.hcl` and `terraform.tfvars` in `eval/infra/eval/`, no `isolated-environment/`; `tf.sh eval plan` runs; `grep -rn "secret_versions\|TF_VAR_secret_versions"` → 0.
14. After 02e+02f: `grep -rIn "AUDIO_BUCKET\|audio_bucket\|onolys-.*-audio\|onolys-audio-prod" . --exclude-dir=agent_files` → 0; buckets `onolys-staging-sessions`, `onolys-eval-sessions`, `onolys-prod-sessions` exist with the old CORS/IAM; old buckets gone; per env `terraform plan` shows no changes; smoke upload → transcribe → report passes on staging, eval and prod; a pre-migration report still opens.
15. Docs: `repo-docs-links` green; rules R4-R8 present with the numbers in section 7; all required CI jobs green on every phase PR, each job under 5 minutes.
