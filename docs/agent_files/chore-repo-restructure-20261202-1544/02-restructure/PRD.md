---
status: approved
summary: Part 2 restructure of the Onolys repo (API external/routes/utils, engine config/implementation, web shared split, contracts, tests, infra, new session buckets with full data wipe), 5 sequential PRs 02a-02e
date: 2026-12-02
---

# PRD: 02 Restructure — find any code by its folder name

Repo/branch: `/root/projects/onolys/onolys` · phases branch from `main` after 01 and after the previous phase merges (`chore/restructure-<phase>`).
Depends on: 01-cleanup merged (API-key feature, `addon`, dead tags, eval ffmpeg gone). Do not plan moves of `auth/api_keys.py`, `auth/routes.py`, `addon_path`.
Owns (files): `onolys/api/src/onolys_api/**`, `onolys/engine/src/onolys_engine/**` + engine tests/tools, `onolys/web/src/{shared,styles}`, `docs/contracts/public/**`, `onolys/api/tools/gen_contracts.py`, `scripts/ci/test_*`, `eval/scripts/ci/test_*`, `onolys/infra/**`, `onolys/firebase/tests/` (renamed from `rules-test/`), `eval/infra/**`, eval import lines (`eval/**/*.py`) and eval's engine-fact lists (`EVALUATION_IDS` etc.), `docs/rules/*.md` (rules R4-R8 only).
Shared with other sub-projects: `docs/rules/{coding,core,design,infra}-rules.md` (03 adds R1 into coding rule 12; 04 rewords docs rule 9 and adds docs rule 10), `.github/path-filters.yml`, `.github/workflows/*` (01 edits `prod-deploy-prod.yml`/`hosting_release.py`), `docs/**` links (04 rewrites prose; 02 only fixes links and paths CI breaks on), `onolys/engine/src/onolys_engine/CHANGELOG.md`.

## TL;DR

Brief Part 2 is 65 engine modules + 85 API modules + 45 eval importers + ~285 API and engine test files in motion, so it ships as **5 sequential PRs** (owner-approved): 02a single-source de-dup, 02b engine, 02c API (+ eval imports + contracts), 02d web + tests location, 02e infra + new buckets + data wipe + old-bucket delete. Semantic changes go first (small, reviewable); every later phase is `git mv` plus import rewrites, one atomic commit per move group, CI green at each commit. No user-visible behaviour change, except the single-source wording of the eval "session too long" text (owner-delegated, decision 55).

## Problem

[ev: `find onolys/api/src -name '*.py' | wc` → 85 files, 13,065 lines; 13 flat top-level modules + 13 folders]. Outside-service wrappers sit in product folders (`data/blobs.py`, `tasks/queue.py`, `auth/verify.py`, `email/providers.py`, `transcription/google_chirp.py`). Eval imports API internals in 45 files [ev: `grep -rl onolys_api eval --include=*.py` → 45] and keeps its own copies of engine facts [ev: `error_catalog.py:62` "25 minutes or 6000 words"; `eval/core/contracts.py` `TimeSpan|TurnSpan`]. Engine config (YAML/MD/JSON) is mixed with code in one flat package [ev: `ls onolys_engine` → 18 `.py` + `combos/ data/ evaluations/ protocols/`]. Eval infra root lives in `isolated-environment/` with local-only config; the "audio" bucket holds whole sessions.

## Goals / Non-Goals

Goals: every brief Part 2 bullet; each module has one obvious home; eval depends only on engine + `onolys_api.external|utils`; the engine stands alone; CI stays green and under 5 min per job at every commit.
Non-goals: behaviour changes, module-body rewrites, new features, Part 3 comments, Part 4 prose rewrite, Terraform module unification, renaming `ui/`, flattening `src/`, migrating consumers off `protocol.data` dicts (see D9).

## Requirements

| # | Requirement | Phase |
|---|---|---|
| RQ1 | Single source: `SESSION_TOO_LONG_MESSAGE`, `TRANSCRIPT_MAX_TURNS`, `TRANSCRIPT_MAX_TURN_CHARS`, `MODEL_KINDS` defined in the engine, exported from `onolys_engine`; API and eval import them; eval `CodedSpan` replaced by the engine's | 02a |
| RQ2 | Eval reads engine/product facts directly (incl. `EVALUATION_IDS`, `LINE_EVALUATIONS`, `EVALUATIONS_WITHOUT_REASONS`: eval's copies removed, no drift test); its config extends, never copies (audit list in Architecture 1) | 02a |
| RQ3 | Engine: `config/` (all YAML/MD/JSON) + `implementation/` (code); `__init__.py`, `public.py`, `support.py`, `CHANGELOG.md` stay at top | 02b |
| RQ4 | Every engine-loaded YAML header names loader + class; every loader docstring names its YAML. Scope: engine `config/**` YAML, `onolys/infra/*.yaml`, eval `miti.yaml`; dataset YAML excluded | 02b |
| RQ5 | `protocol.yaml` parsed into a checked Pydantic model (extra=forbid); `prices.yaml` validated at load | 02b |
| RQ6 | API: only `app.py`, `factory.py` at top; `external/` (incl. `external/voice/`), `routes/`, `utils/` per path map; layer rules enforced by import-linter | 02c |
| RQ7 | Eval imports updated; ruff `banned-api` in `eval/backend/pyproject.toml` becomes a ban on feature packages | 02c |
| RQ8 | `docs/contracts/public/` grouped; `gen_contracts.py` writes groups; all readers updated | 02c |
| RQ9 | Web `shared/` dissolved per map; `styles/index.css` to `app/index.css` | 02d |
| RQ10 | Every test file lives in a `tests/` folder (CI scripts, infra scripts, `onolys/firebase/rules-test/` renamed to `tests/`) | 02d |
| RQ11 | Infra: header line in each `environment` module; eval root flattened + `backend.hcl`/`terraform.tfvars` committed; `tf.sh eval`; secrets `latest` (Terraform only; no live-service checks); stale paths fixed | 02e |
| RQ12 | New buckets `onolys-{staging,eval,prod}-sessions`; code/var/env `SESSION_BUCKET`; nothing copied: ALL session data and reports (GCS objects + Firestore session/run/report/related docs) wiped in every env; old buckets deleted | 02e |
| RQ13 | Rules R4-R8 land with their phase; existing rules whose paths moved are re-worded | per phase |
| RQ14 | Engine-touching phases (02a, 02b) bump `pyproject` minor, add `engine-vN` + `[Engine]` line, relock root `uv.lock` (core rule 1) | 02a, 02b |
| RQ15 | Each phase fixes every relative `docs/` link its moves break (`repo-docs-links` is Block) and updates code-adjacent path mentions; prose rewrite stays Part 4 | all |
| RQ16 | Tests follow their module (coding rule 14) in the same commit as the move | all |
| RQ17 | "combo" disappears from code: class `Combo` -> `AllowedPipeline`, `Engine.combo` -> `Engine.allowed_pipeline`, `ResolvedCombo` -> `ResolvedAllowedPipeline`, `load_combos` -> `load_allowed_pipelines`, `COMBOS_*` -> `ALLOWED_PIPELINES_*`, with `combos.yaml` -> `allowed_pipelines.yaml` | 02b (eval `catalog.py` caller in the same commit) |

## Architecture

### 0. Work order and phases

| Phase | Content | Why this order |
|---|---|---|
| 02a | De-dup + eval single-source; R4; engine bump #1 | Semantic edits on old paths: small diff, then later phases are pure moves |
| 02b | Engine restructure; R5; engine bump #2; web `gen:api` path, path-filters, eval image-scope test path | Engine is leaf; API/eval touch it only via `onolys_engine`/`.support` [ev: `grep onolys_engine\. api eval` → only `.support`, + 2 test imports `llm.litellm_client._usage`, `llm.prices`] |
| 02c | API restructure + eval imports + contracts grouping; R6 | Needs 02a constants in engine |
| 02d | Web shared split + `app/index.css`; tests location; R7, R8 | Disjoint files from 02c; may run parallel to 02c if workflow edits are merged first |
| 02e | Infra: flatten, `tf.sh eval`, secrets `latest`, headers, READMEs, new buckets, `SESSION_BUCKET` rename, data wipe, old buckets removed and deleted (one PR; section 6) | After 02c (config.py moved). Nothing is copied, so no separate old-bucket PR |

Rules for every commit: one move group = `git mv` + all reference rewrites (src, tests, tools, pyproject, Dockerfiles, workflows, path-filters, package.json, docs links) in the same commit; `ruff --fix` for import order; no compat shims (rule 16). Gate before each push: `grep -rn '<old path>'` → 0 outside `docs/agent_files/` and `CHANGELOG.md` history. CI runs tests (memory: tests in CI); local = ruff + typecheck only. Docker builds only in CI.

Commit order inside each phase:
- 02a: (1) engine adds constants + exports + bump; (2) API/eval swap to imports; (3) eval `CodedSpan` swap + regen eval web generated types; (4) rules R4.
- 02b: (1) data move to `config/` + `constants.py` dirs + 5 pipelines `../../shared` + `schema_path()` + wheel test + path-filters + web `package.json:18` + `sample.test.ts` + eval scope test; (2) `combos.yaml` -> `allowed_pipelines.yaml` rename + class/attribute/loader renames (RQ17) incl. eval `catalog.py:131` and every `.combo` caller; (3) py moves leaf-first: `utils` → `llm` (+4 merges) → `scoring` → `report` → `core` → `steps/<stage>`; (4) YAML headers + docstrings; (5) protocol model; (6) prices validation; (7) bump + changelog + `uv.lock` + R5.
- 02c: (1) `utils/` leaves (`constants config errors ids audio_formats paths`) ; (2) `utils/log`, `utils/http`, `utils/request_body`, `utils/transcript_input`, `utils/api_docs`; (3) `external/firestore`, `external/gcs`, `external/firebase_auth`, `external/cloud_tasks` (queue naming injected, see D5), `external/stt`, `external/email` (split `resend.py` + `firebase_links.py`), `external/voice` (Gemini adapter); (4) `data/models|docs` split into `sessions/{models,docs}` + `usage/docs`; `tasks/claims` into `runner`; (5) `routes/*` one commit per file + `app.py` include list + `gen_contracts.py` imports; (6) contracts grouping + regen + readers; (7) pyproject ruff/import-linter + eval ruff + workflow smoke strings; (8) R6 + rule text.
- 02d: (1) web moves; (2) test-folder moves + workflow paths; (3) R7, R8.
- 02e: see section 6.

### 1. De-dup list (RQ1, RQ2) — engine wording wins

| Item | Copies today | Winner / action |
|---|---|---|
| `SESSION_TOO_LONG_MESSAGE` | API `constants.py:114` ("The coded portion exceeds 25 minutes or 6000 words; supply a narrower coded_span."); engine `spans.py:33` ("coded portion exceeds N words; supply a narrower coded_span") and `checks.py:34` ("session longer than 25 min; ..."); eval `error_catalog.py:62` + generated `eval/web/.../metadata.ts:89`; web `errors.ts:17` (UI copy) | Engine has no single combined sentence, so the API sentence is promoted into `onolys_engine.constants`, built from `MITI_MAX_*`, exported. API `tasks/errors.py:88` and eval catalog import it; engine exceptions keep their diagnostics. Eval web metadata regenerated by `gen_contract.py`. Web UI copy stays [DEFERRED: TypeScript cannot import Python; separate audience] |
| `TRANSCRIPT_MAX_TURNS` (5_000), `TRANSCRIPT_MAX_TURN_CHARS` (20_000) | API `constants.py:200-201` only; no engine copy [ev: grep engine → 0] | Move definitions to engine (it owns the `Transcript` type); API `utils/transcript_input.py` imports. Eval gets them transitively |
| Eval hardcoded "25 minutes or 6000 words" | `eval/backend/.../runs/error_catalog.py:62` | Replace with engine constants (f-string) |
| Eval `CodedSpan = TimeSpan \| TurnSpan \| None` | `eval/core/contracts.py:19-42`; used in `manifest.py:62`, `gold.py:84`, `convert/base.py:203` (`isinstance(span, TimeSpan)`), backend `responses.py`, `uploads/validation.py` | Use `onolys_engine.CodedSpan \| None` (strict, same four fields); `isinstance` becomes `span.start_ms is not None`. Eval OpenAPI loses `TimeSpan/TurnSpan` components, so regenerate `eval/web/src/generated/schema.d.ts` and fix usages (`api.ts:24`) |
| `ModelKind = Literal["chat","classifier"]` | eval `constants.py:5` vs engine `MODEL_KINDS` | `Literal[*MODEL_KINDS]`; export `MODEL_KINDS` |
| `EVALUATION_IDS`, `LINE_EVALUATIONS`, `EVALUATIONS_WITHOUT_REASONS` (+ `miti.yaml evaluations:` key) | eval `core/constants.py:4`, `reports/miti.yaml:1` vs `Engine.evaluations()` | [RESOLVED: eval reads them from the engine directly; eval's copies are removed, no drift test] UI order now follows `Engine.evaluations()`; at 02a check `miti` still comes first and, if the UI needs a fixed order, sort in eval by a key derived from the engine, never a copied list |

Engine public surface additions (`__all__`): `SESSION_TOO_LONG_MESSAGE`, `TRANSCRIPT_MAX_TURNS`, `TRANSCRIPT_MAX_TURN_CHARS`, `MODEL_KINDS`, plus whatever accessor eval needs to read the evaluation lists (an existing `Engine.evaluations()` and per-evaluation facts if already exposed; add the smallest public accessor only where one is missing); coding rule 5 sanction list updated.

### 2. API path map (post-01) — `onolys/api/src/onolys_api/`

Layering (import-linter, replaces the 4 current contracts at `pyproject.toml:78-105`): `utils` imports no other layer; `external` imports `utils` only; features import `external` + `utils`; `routes` import features; only `app.py`/`factory.py` import `routes`.

| Current | New | Note |
|---|---|---|
| `app.py`, `factory.py`, `__init__.py` | same | `Healthz` + `/healthz` move to `routes/health.py` |
| `constants.py`, `config.py`, `errors.py`, `ids.py`, `audio_formats.py` | `utils/<same>` | `Settings.audio_bucket` → `session_bucket` in 02e |
| `logs.py` + `log_privacy.py` | `utils/log.py` (merge; owner chose `log`, not `logging`, so it never reads like stdlib) | name clash: both define `make_handler` (`logs.py:90`, `log_privacy.py:148`); rename the privacy one `make_structured_handler` (already the alias at `logs.py:32`); eval `logs.py:6` updated |
| `http.py` + `auth/cache.py` | `utils/http.py` (merge) | `ClientInfo` moves in from `data/models.py` (`http.py:15` imports it, so `utils` must own it) |
| `request_body.py` | `utils/request_body.py` | eval imports `bounded_stream`/`BodyLimitMiddleware`; stays separate from `http.py` (owner: default) |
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
| `email/providers.py` | `external/email/{resend,firebase_links}.py` | split per service: Resend sender -> `resend.py`, Firebase Auth action links -> `firebase_links.py` (owner decision; `providers.py` is not kept) |
| `email/service.py` | same | `email/routes.py` → `routes/email.py` |
| `audio/{ffmpeg,rules,uploads,validate}.py` | same | `audio/routes.py` → `routes/audio.py` |
| `pipeline/{engine,presets,reservations,run,start}.py` | same | `pipeline/routes.py` → `routes/runs.py` |
| `rating/{cards,docs,validate}.py` | same | `rating/routes.py` → `routes/rating.py` |
| `reports/docs.py`, `runs/docs.py`, `usage/{charge,limits}.py` | same | no extra merges (owner: none) |
| `sessions/{creation,deletion,inputs,lifecycle,publication,state,sweep}.py` | same | `sessions/routes.py` → `routes/sessions.py`; `sessions/input_routes.py` → `routes/transcript.py` |
| `voice/{docs,relay,service}.py` | same | routes (`service.py:337-467` scenarios + interviews, `relay.py:499` websocket) → `routes/voice.py` |
| `voice/provider.py` (Gemini Live adapter) | `external/voice/provider.py` | owner: move to `external/`, no R6 exception. Whole file moves (types, clock, personas, fixture audio, adapter); any import of a feature module inside it is inverted or injected like D5 so `external` imports `utils` only; if a piece (e.g. personas) cannot be inverted it moves to `voice/` and `external/voice` imports nothing from it |
| `usage/routes.py` | `routes/usage.py` | |

`routes/` files: `health sessions transcript audio rating runs usage voice email tasks` (brief) + `local_blob dev_docs` (additions, they are endpoints). Pydantic request/response models stay with their route file; logic stays in features.

Tests move with the code (rule 14): `tests/data/*` → `tests/external/{firestore,gcs}/`; `tests/auth/test_verify.py` → `tests/external/firebase_auth/`; `tests/tasks/test_queue.py` → `tests/external/cloud_tasks/`; STT files of `tests/transcription/` → `tests/external/stt/`; `tests/emails/{test_providers,test_links}.py` → `tests/external/email/{test_resend,test_firebase_links}.py`; voice provider tests → `tests/external/voice/`; `tests/<feature>/test_routes.py` etc. → `tests/routes/test_<service>.py`; `tests/test_{config,errors,ids,logs,http}.py` → `tests/utils/` (`test_logs.py` -> `test_log.py`). API-key tests are gone via 01. Eval `tests/` stay in place.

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
| `combos/__init__.py` (`Combo`, `load_combos`) | `implementation/core/allowed_pipelines.py` (`Combo` → `AllowedPipeline`, `Engine.combo` → `Engine.allowed_pipeline`, `ResolvedCombo` → `ResolvedAllowedPipeline`, `load_combos` → `load_allowed_pipelines`, `COMBOS_*` → `ALLOWED_PIPELINES_*`; eval `catalog.py:131` and every other `.combo` caller updated in the same commit; no alias kept, rule 16) |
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

YAML headers (RQ4), scope (owner-confirmed) = YAML with a code loader: engine `config/**` 8 files, and the infra YAML loaded by engine/API (`onolys/infra/*.yaml`: `models`, `prices`, `routes-base`, `{prod,staging}/routes`, `stt_providers`, `voice_providers`), and eval `reports/miti.yaml`. Dataset manifests/mappings/overrides are data, excluded. JSON has no comments: its loader docstring names it.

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
| `codepoints.ts` (+ test) | `session/SessionPage:16`, `report/sample.ts:7`, `report/codedRows.ts:3` | `features/report/` | report offsets are code points; eval does not use it (owner: default over `design-system/lib/`). `goal.ts`/`SetupFields.tsx` stay in `features/session/` (not a new `features/setup/`) |

`tests/shared/*` follow to `tests/features/<owner>/`. `styles/index.css` → `app/index.css` (`main.tsx:10`, `README.md:23`; only `@ds` alias imports inside, so no relative fixes). `src/shared/` and `src/styles/` deleted.

### 6. Infra and buckets (RQ10-12)

Tests location (RQ10): `scripts/ci/test_*.py` (6) + `test_path_filters.cjs` + `path_filters_cases.json` → `scripts/ci/tests/`; `eval/scripts/ci/test_*.py` (2) → `eval/scripts/ci/tests/`; `onolys/infra/scripts/test_*.py` (3) → `onolys/infra/scripts/tests/`; `onolys/firebase/rules-test/` → `onolys/firebase/tests/` (owner: yes; no R7 exception). Test files that locate siblings by `Path(__file__).with_name` or `parents[2]` (`test_required_gate.py:11`, `test_hosting_release.py:16`, `test_seed_secrets.py:6`, `test_check_image_scope.py:7`, `test_path_filters.cjs:11,13`) get the extra level. Workflow edits: `prod-ci.yml:56,206,208,431,434`, `eval-ci.yml:61-62,64`, `repo-checks.yml:26,130,138,149`, `scripts/ci/package.json`.

Eval infra: `eval/infra/isolated-environment/*` → `eval/infra/` (`../modules/environment` becomes `./modules/environment`); `examples/*` replaced by committed `eval/infra/eval/backend.hcl` (`bucket="onolys-eval-tfstate" prefix="environment"`) + `terraform.tfvars` (example values, `session_bucket_name = "onolys-eval-sessions"`); drop `terraform.tfvars` from `eval/infra/.gitignore`. `tf.sh eval`: `-chdir=../../eval/infra`, `env_dir=eval/infra/eval`; skip `-var=environment=…` for eval (the eval root declares no `environment` variable [ev: `variables.tf` lists none; `tf.sh:30`]). `eval-ci.yml:73,79` working dir and `fmt -recursive ..` → `.`. Header line (RQ11) on `onolys/infra/modules/environment/main.tf` and `eval/infra/modules/environment/main.tf`. Stale paths: `onolys/infra/README.md` (`infra/tf.sh` → `onolys/infra/tf.sh`, `infra/scripts`, `infra/*.yaml`), both `services.tf:4` + `identity.tf:3` + workflow comments (`docs/reference/infra.md` → `docs/onolys/reference/infra.md`), `api/constants.py:18`.

Secrets → `latest`: remove `secret_versions` from `variables.tf` (product root, product module, eval root, eval module), `main.tf`, `services.tf`/`voice.tf` refs (`version = "latest"`), the validations, `required_secret_versions` locals, tftest cases (`environment.tftest.hcl` 73,381,423,542,584,634,645; eval `runtime.tftest.hcl`, `isolation.tftest.hcl`), `TF_VAR_secret_versions` text in both READMEs and the "Pinning and rotating" section of `docs/onolys/reference/infra.md` (replace with: update Secret Manager, then redeploy/restart). Live Cloud Run services may keep numbered secret refs (Terraform ignores container env [ev: `services.tf:138-140,256-259`]); owner decision: no live check and no `gcloud run services update --update-secrets` step. Terraform switches to `latest`, and the owner redeploys all envs later to pick it up.

Buckets and data wipe (02e, one PR; owner decision: copy nothing, wipe everything, delete old buckets).

New buckets `onolys-staging-sessions`, `onolys-eval-sessions`, `onolys-prod-sessions` (var `session_bucket_name`; same CORS, `uploads/` 1-day lifecycle, no versioning, soft-delete 0, same IAM as the old `audio` bucket incl. the STT-agent prefix condition, `runtime-core/main.tf:152,205` equivalents). Old buckets (`onolys-*-audio`, `onolys-audio-prod`) are removed from Terraform and deleted in the same PR. No `rsync`/Storage Transfer, no object-count survey, no `BlobPointer.uri`/`artifacts_prefix` rewrite or "old report loads" check: every old session doc is deleted, so no stored string can point at an old bucket.

Eval datasets (verified, no migration): `eval/datasets/` holds only manifests, mappings and overrides (29 tracked YAML files). Converted dataset content (`transcript.json`, `gold.json`, `raw/`) lives in the separate `DATASETS_BUCKET` (`<project>-datasets`, own Terraform resource `google_storage_bucket.datasets`, read via `services.datasets`), not in the audio/sessions bucket; it is regenerable with `fetch` -> `convert` -> `upload`. The wipe must exclude the datasets bucket and the dataset-related Terraform. Before wiping eval, the agent greps the eval Firestore collection constants (`uploads runs slots sessions cells` + leases) and `db.collections()` to confirm none holds dataset content; if one does, migrate that content first, otherwise skip.

What is wiped, per env (staging, eval, prod): (a) all GCS objects of the old bucket (deleted with the bucket) and of the new bucket (cutover-window objects only); (b) Firestore session/run/report/related docs: the agent enumerates collection-group ids from the code constants and `db.collections()` on that env (expected: `sessions` and every subcollection under it, i.e. recordings, transcripts, runs, reports, ratings, idempotency, status; eval: `uploads runs slots sessions cells` + leases), runs `gcloud firestore bulk-delete --collection-ids=<ids>` per project, then verifies each is empty. Kept: `users` profiles and allowlist/config docs, but the agent resets quota counters that wiped runs leave stale (`UserDoc.active_runs` and daily usage counters), otherwise users stay blocked by `max_active_runs`. The collection list and the counter reset are written in the PR body.

Order (gotcha kept: new code needs `SESSION_BUCKET` at boot (`config.py:182`) and staging deploys on every push to `main`, so the var must exist on every live service before the code merges):

| Step | Action | Check |
|---|---|---|
| 1 | Commit E1 on the branch (additive): `session_bucket_name`, `google_storage_bucket.sessions` + IAM; old `audio` resource kept, marked temporary; `SESSION_BUCKET` next to `AUDIO_BUCKET` in seed env | `tf.sh <env> plan`: additions only |
| 2 | Agent applies E1 for staging, eval, then prod (`tf.sh <env> apply`) | `gcloud storage buckets describe` shows CORS, IAM |
| 3 | `gcloud run services update --update-env-vars SESSION_BUCKET=<new>` on every live service of all three envs (api, worker, voice; eval backend, worker), **keeping** `AUDIO_BUCKET`; old code ignores the extra var | required before merge |
| 4 | Branch finishes: code renames `AUDIO_BUCKET`/`audio_bucket` -> `SESSION_BUCKET`/`session_bucket` (incl. `eval-deploy.yml:147`, `.env.example`, tests), the old `audio` resource/IAM/`audio_bucket_name` are removed from Terraform. Owner merges; staging then eval deploy | smoke upload -> transcribe -> report; browser signed PUT (CORS) |
| 5 | Staging and eval, after the smoke is clean: agent runs the data wipe (above), `--remove-env-vars AUDIO_BUCKET` on live services, empties and deletes the old bucket, then `tf.sh <env> apply` of the merged state | `plan` shows no changes; Firestore collections empty; old bucket gone |
| 6 | Prod: owner triggers the normal `prod-deploy-prod` release carrying 02e code. Until then nobody applies prod Terraform from `main` (it would try to delete the still-used old bucket). After the release and a clean prod smoke, repeat step 5 for prod immediately (the wipe also removes anything created since cutover; accepted) | same smoke on prod |

Rollback: until step 5 of an env, route traffic to the previous revision (`update-traffic`; revisions are immutable and carry `AUDIO_BUCKET=old`). Step 5 (wipe + bucket delete) is irreversible by design and runs per env only after that env's smoke is clean.

### 7. Rules landing

| Rule | File and number | Phase |
|---|---|---|
| R4 | coding-rules 20 + core-rules 3 | 02a |
| R5 | coding-rules 21 + core-rules 4; coding rule 4 and 11 path text re-worded | 02b |
| R6 | coding-rules 1 rewritten (three API layer folders; merged with brief R6); rule 5 log-path sentence (`onolys_api.logs.emit` → `onolys_api.utils.log.emit`); rule 10 (`utils/constants.py`, `implementation/utils/constants.py`) | 02c |
| R7 | infra-rules 3 | 02d |
| R8 | design-rules 7 | 02d |
| R1, R9 | not in 02 (03, 04) | — |

## Decisions

| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| D1 | Split 02 into phases | 5 PRs 02a-02e (owner-approved) | One PR | ~500 moved files cannot be reviewed; semantic edits isolated from mechanical moves |
| D2 | De-dup before moves | 02a first | Dedup after moves | Smaller semantic diff; later phases are pure moves |
| D3 | `support.py` location | Top level, not `core/` | Move under `implementation/core` (brief design bullet) | Locked decision 54: stable eval import path |
| D4 | Data/doc models | `Doc`+`BlobPointer` to `external/firestore`; session docs to `sessions/`; `UserDoc` to `usage/docs.py`; `ClientInfo` to `utils/http.py` | Keep a `data/` folder (violates R6) | Layers: utils/external never import features; `UserDoc` holds quota fields |
| D5 | Queue naming | `external/cloud_tasks/queue.py` takes the task-name function as a constructor arg; `tasks/handlers.py` supplies it, wired in `app.py` | Leave `queue.py` importing `tasks.handlers` (`queue.py:29`) | External must not import features; keeps import-linter contract true |
| D6 | `transcript.py` split | Pure helpers to `utils/transcript_input.py`; `store_transcript` to `sessions/inputs.py` | Whole file to `external/` or features | Goal "eval depends on external/utils only"; eval imports six of its names |
| D7 | Voice-provider adapter | Moves to `external/voice/provider.py` (owner) | Stay in `voice/` as R6 exception | Outside-service wrapper belongs in `external/`; features import it, never the reverse |
| D8 | Eval import guard | ruff `banned-api` bans feature packages (`sessions pipeline audio rating reports runs usage voice email tasks transcription auth app factory routes`) | Allow-list (ruff cannot) | Replaces the 21 stale entries at `eval/backend/pyproject.toml:52-72` |
| D9 | `protocol.yaml` model | Validate into Pydantic; keep `ProtocolInfo.data` dict | Migrate 25+ consumers to attributes | Typos fail at load now; consumer migration is churn with no new safety [DEFERRED] |
| D10 | `prices.yaml` | Pydantic `PriceFile`, `ConfigError` at load, committed-file test | Silent default (current `resolve_cost` swallows errors) | Typos must fail loud |
| D11 | Engine `Combo` naming | Rename to `AllowedPipeline` / `Engine.allowed_pipeline` along with YAML + loader module (owner) | Keep class name | "combo" must disappear from code; eval catalog caller updated in the same commit |
| D12 | Step helper home | `steps/common/{prompt,replies}` | Duplicate per stage; leave in `steps/` | Used by three stages |
| D13 | Web `ErrorCard` | `src/api/ErrorCard.tsx` | Generic DS card + 11 call-site edits | Smallest change; R8 satisfied (product-only) |
| D14 | Buckets and data | New `onolys-{staging,eval,prod}-sessions`; copy nothing; wipe all session data/reports; delete old buckets (owner) | rsync/Storage Transfer migration; in-place rename | Owner wants no old reports; removes `BlobPointer` URI and object-count concerns |
| D15 | Phase PR docs | Fix breaking links/paths per phase; package READMEs only where CI requires (04 sweeps the rest) | Leave all to Part 4 | `repo-docs-links` blocks CI (docs rule 8) |
| D16 | Logging module name | `utils/log.py` | `utils/logging.py` (brief) | Never reads like stdlib `logging` (owner) |
| D17 | Eval engine-fact lists | Eval reads `EVALUATION_IDS` etc. from the engine; copies removed | Keep copy + drift test | One source of truth (owner) |
| D18 | Email provider file | Split per service: `resend.py`, `firebase_links.py` | One `providers.py` | Each file wraps one outside service (owner) |

## Manual steps

- Owner reviews and merges each phase PR (agents never merge).
- Owner triggers the prod release that carries 02e code; the agent runs all Terraform, `gcloud` and wipe commands (section 6).
- Owner redeploys all envs later so services pick up secrets `latest` (no agent step).

## Risks / Open Questions

- [RESOLVED: O1 Gemini Live adapter `voice/provider.py` moves to `external/voice/`; no R6 exception]
- [RESOLVED: O2 `request_body.py` stays separate from `utils/http.py` (default)]
- [RESOLVED: O3 no extra merges: `runs/docs`+`reports/docs`, `scoring/normalize`->`locate`, `spans`->`scoring/span`, `sessions/models`->`docs` all stay separate (default). Rejected earlier: `audio/rules.py` + `audio_formats.py`, `steps/aggregate.py` + `score.py`]
- [RESOLVED: O4 `codepoints.ts` -> `features/report/`; `goal.ts`/`SetupFields.tsx` -> `features/session/`]
- [RESOLVED: O5 `external/email/providers.py` split per service: `resend.py` + `firebase_links.py`]
- [RESOLVED: O6 eval reads `EVALUATION_IDS` and similar lists from the engine directly; eval's copies removed; no drift test]
- [RESOLVED: O7 `onolys/firebase/rules-test/` renamed to `tests/` (refs `prod-ci.yml:206,208`, `repo-checks.yml:149` updated)]
- [RESOLVED: O8 no live Cloud Run secret-ref checks; Terraform switches to `latest`, all envs redeployed later by the owner; the `gcloud run services describe`/`update-secrets` step is dropped]
- [RESOLVED: O9 old-bucket object counts irrelevant; nothing is copied, old buckets deleted]
- [RESOLVED: O10 `BlobPointer.uri`/`artifacts_prefix` old-bucket strings: moot, all session docs wiped]
- [RESOLVED: O11 logging module is named `utils/log.py`]
- [RESOLVED: O12 YAML headers cover engine YAML + `onolys/infra/*.yaml` + eval `miti.yaml`; dataset YAML excluded]
- [RESOLVED: auto-neutral] Message wording in 02a: API sentence promoted (engine has no combined sentence); eval "25 minutes or 6000 words" text changes slightly in the eval UI (accepted by decision 55).
- [RESOLVED: grep] Engine imports nothing from API/eval [ev: `grep onolys_api|onolys_eval onolys/engine/src` → 0], so R4's "stands alone" already holds.
- [RESOLVED: ev] Protocol/run hashes unaffected by moves (content hash).
- Risk: missed non-Python path (Dockerfile, workflow, `package.json`, docs). Mitigation: grep-old-path gate per commit, docker build + wheel test in CI. Known spots: `eval-ci.yml:192`, `eval-deploy.yml:196` smoke strings `from onolys_api import data, auth, tasks, transcription`.
- Risk: data wipe leaves stale quota counters (`active_runs`) that block users; mitigation: counter reset is part of the wipe step (section 6). Risk: a wipe hits `DATASETS_BUCKET`; mitigation: wipe lists exact bucket/collection names in the PR body and excludes datasets.
- Risk: new `jscpd` clones after merges/moves (`repo-duplicates` blocks). Mitigation: read CI report per phase.
- Risk: `check_image_scope.py` forbids any package folder named `docs` or `web`; none is introduced.
- [DEFERRED] Web `errors.ts` "session too long" UI copy; consumer migration off `protocol.data`; stale API README prose beyond moved paths (Part 4).

## Acceptance Criteria

1. `ls onolys/api/src/onolys_api` shows only `__init__.py app.py factory.py external/ routes/ utils/` (`external/` holds `firestore gcs firebase_auth cloud_tasks stt email voice`; `utils/log.py` exists, no `logging.py`) plus feature folders `audio auth email pipeline rating reports runs sessions tasks transcription usage voice`; no `data/`, no `static/`, no loose module besides the two.
2. `lint-imports` passes with the layer contracts; ruff passes in `onolys/api` and `eval/backend`; `grep -rn "onolys_api\.\(data\|logs\|log_privacy\|http\|request_body\|config\|constants\|errors\|ids\|audio_formats\|auth\.cache\|tasks\.queue\|transcription\.\(chain\|providers\|google_chirp\|transcript\)\)\b"` outside `docs/agent_files` → 0.
3. Every `eval/` import of `onolys_api` is under `external` or `utils`; eval `banned-api` list lists feature packages.
3b. `external/email/` has `resend.py` and `firebase_links.py`, no `providers.py`; `external/voice/provider.py` exists, no `voice/provider.py`.
4. `ls onolys/engine/src/onolys_engine` shows `__init__.py public.py support.py CHANGELOG.md config/ implementation/`; `config/` holds all YAML/MD/JSON; `from onolys_engine.support import evaluate` works; `Engine.load("miti")` from the built wheel works (`test_wheel_contents.py`).
5. `Engine.evaluations()` returns the same five names; protocol and report hashes in goldens unchanged. `grep -rIiw 'combos\?\|Combo\|ResolvedCombo\|load_combos' onolys eval --include='*.py' --include='*.yaml' --include='*.ts*'` -> 0 (an eval-only "model combo" wording, if any, is reviewed at 02b: renamed only if it names the engine concept); `AllowedPipeline` and `Engine.allowed_pipeline` exist.
6. Each engine YAML under `config/` and the listed infra YAML opens with a header naming loader and class; each loader docstring names its YAML (a test greps both directions).
7. A typo key in `protocol.yaml` or a negative rate in `prices.yaml` fails load in a unit test; committed files pass.
8. `SESSION_TOO_LONG_MESSAGE`, `TRANSCRIPT_MAX_TURNS`, `TRANSCRIPT_MAX_TURN_CHARS`, `MODEL_KINDS` defined once (`grep -rn "= 5_000\|exceeds {MITI" onolys eval` → engine only); eval has no `class TimeSpan`/`TurnSpan`; `grep "25 minutes or 6000" eval` → 0; `grep -rn 'EVALUATION_IDS\|LINE_EVALUATIONS\|EVALUATIONS_WITHOUT_REASONS' eval` shows no literal list (reads from the engine); no drift test added.
9. Engine `pyproject` version rises one minor in each of 02a and 02b (on top of 01's bump), each with its own `engine-vN` heading and `[Engine]` line; `uv lock --check` clean.
10. `docs/contracts/public/` has exactly the six group folders with the 22 files listed; `gen_contracts.py --check` clean; `git diff --exit-code onolys/api/openapi.json docs/contracts/public` clean in CI.
11. `onolys/web/src/shared` and `src/styles` do not exist; `app/index.css` is imported by `main.tsx`; `npm run typecheck`, lint and the design-system boundary test pass.
12. `onolys/firebase/tests/` exists, `rules-test/` does not. No `test_*` file outside a `tests/` folder (`git ls-files | grep -E 'test_|\.test\.' | grep -v '/tests/'` → 0); CI workflows run the moved tests.
13. `eval/infra` has `backend.hcl` and `terraform.tfvars` in `eval/infra/eval/`, no `isolated-environment/`; `tf.sh eval plan` runs; `grep -rn "secret_versions\|TF_VAR_secret_versions"` → 0.
14. After 02e: `grep -rIn "AUDIO_BUCKET\|audio_bucket\|onolys-.*-audio\|onolys-audio-prod" . --exclude-dir=agent_files` → 0; buckets `onolys-staging-sessions`, `onolys-eval-sessions`, `onolys-prod-sessions` exist with the old CORS/IAM; old buckets gone (`gcloud storage buckets list`); per env `terraform plan` shows no changes; Firestore session/run/report collections empty in all envs and `users` counters reset; `DATASETS_BUCKET` untouched; smoke upload → transcribe → report passes on staging, eval and prod.
15. Docs: `repo-docs-links` green; rules R4-R8 present with the numbers in section 7; all required CI jobs green on every phase PR, each job under 5 minutes.
