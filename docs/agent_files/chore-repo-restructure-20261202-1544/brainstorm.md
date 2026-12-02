---
status: approved
summary: Onolys repo restructure in 4 parts — cleanup, restructure, comments, docs — no behaviour change
date: 2026-12-02
---

# Onolys repo restructure — brainstorm brief

## TL;DR

Make the repo explain itself. Four parts, one PR each, in order: (1) delete dead code, tags and local leftovers; (2) restructure — outside-service wrappers into `onolys_api/external/`, API `routes/` + `utils/`, engine split into `config/` (YAML) and `implementation/` (code), eval infra flattened and committed, session bucket renamed; (3) a 1–2 line comment on every source function, enforced by lint; (4) docs refreshed with a start-here walkthrough and 5 diagrams. No user-visible behaviour changes.

## Problem

The owner, reading the code, cannot tell where things live or why: many loose top-level files, outside-service wrappers (GCS, Firestore, Firebase auth, Cloud Tasks, email, STT) mixed into product folders, eval importing API internals, misleading names (`combos`, `auth/cache.py`, "audio" bucket, `isolated-environment`), dead code (API keys, tags), ~1,700 uncommented functions, and docs that are stale and lack an end-to-end picture. Eval infra config is local-only.

## Decision log

| Decision | Alternative rejected | Why | By |
|---|---|---|---|
| Order: cleanup → restructure → comments → docs, one PR each | Docs first | Docs describe final layout once | owner |
| Delete API-key feature | Keep | No UI uses it, not planned | owner |
| Delete dead tags/config (engine-v0..v7, iaudit-archive, `v*` triggers, combos add-on, dead path filter, eval ffmpeg) | Keep | Unused | owner |
| Delete local leftovers `engine/ engines/ frontend/ web/ infra/` (repo root, untracked) | Keep root `infra/` | Audit found nothing needed in it | owner |
| Login persistence: verify in browser, fix only if broken | Assume fine | Owner unsure | owner |
| Eval keeps running engine in-process | Eval calls product API over HTTP + feature flags | Eval needs 5 evaluations, any model, batch runs, pre-ship testing; product API stays small | owner |
| Eval metric calculations stay in Python server-side | Client-side TS | One implementation, no drift; Firestore denies browser access | owner |
| `external/` lives inside the API (`onolys_api/external/`) | Separate `onolys/common` package | Owner preference; eval may import `onolys_api.external.*` | owner |
| Merge files only when they belong together | Merge by size | Owner | owner |
| Engine: `config/` + `implementation/` split; `constants.py` etc. into `implementation/utils/` | Keep flat | Readability | owner |
| `combos.yaml` → `config/contracts/allowed_pipelines.yaml` | Keep name | "combo" means two things | owner |
| `protocol.yaml` stays YAML, parsed into a checked Pydantic model | Raw dict | Typos fail at load | owner |
| API `routes/<service>.py` and `utils/`; only `app.py`, `factory.py` at top | Feature folders hold routes | Readability | owner |
| Keep `src/` layout | Flatten | Tests run against installed package | owner |
| Web: keep `ui/` name; `shared/` generic → `design-system/components/`, product-only → owning feature; `styles/index.css` → `app/index.css` | Rename `ui` | Owner | owner |
| `steps/` grouped in stage folders | Flat | Matches pipeline diagram | owner |
| No API-reference doc, no docs site | Generated `api-reference.md`, Starlight | Owner: GitHub markdown enough; nobody reads dumps | owner |
| Do NOT unify product and eval Terraform modules | Unify | Shared parts already shared; rest differs on purpose | owner |
| Flatten `eval/infra/isolated-environment` → `eval/infra/`; commit eval `backend.hcl` + `terraform.tfvars`; `tf.sh` accepts `eval` | Keep local-only | Deployable from any machine | owner |
| Rename bucket everywhere: code `AUDIO_BUCKET`→`SESSION_BUCKET`; buckets `onolys-{prod,staging,eval}-sessions`, prod migrated | Code-only rename | Holds all session files; nobody uses prod yet | owner |
| No GitHub-vars sync script, no Secret Manager check | Add them | Owner: not needed | owner |
| Remove all existing `docs/agent_files/` first | Keep | Owner | owner |
| Rules added: R1, R4, R5, R6, R7, R8, R9 (below); R2, R10 dropped | — | Owner | owner |
| Feature flags noted in `docs/futures.md`, not built | Build now | No current need | mine |
| Coding rule 1 ("never split by layer") rewritten to allow exactly `routes/`, `utils/`, `external/` in the API, merged with R6 into one rule | Two separate rules | No conflicting rules | owner |
| Eval imports may break; just update them | Keep compatibility shims | Owner | owner |
| Remove `v*` triggers/policy without asking (incl. GitHub prod environment `v*` deployment-ref policy, via `gh`) | Ask first | Unused | owner |
| Bucket migration runs without waiting for owner (staging dry run first, then prod) | Owner approves each apply | Owner: nobody uses prod yet | owner |
| Secrets use `latest` everywhere (product + eval); drop `secret_versions` pinning, `TF_VAR_secret_versions` and the pinning/rotation procedure in docs | Pin numbered versions | Solo project; nothing to store; deployable anywhere | owner |
| Eval reads product/engine config and constants directly; where it needs different values its config extends the product one, never copies | Eval keeps own copies | Single source of truth | owner |
| New rules appended as next numbers in each rules file; R1 folded into existing coding rule 12; rule 5 log-path sentence updated | New numbering | Existing numbers are cited | mine |
| Four sequential PRs; Part 1 on this branch, later parts branch from main after the previous merges | Stacked | Smaller reviews | mine |
| Local blob stand-in named `external/gcs/local.py` (not `fake.py`, rule 9); `/v1/_fake_blob` route in `routes/` | `fake.py` | Rule 9 bans test fakes in src | mine |
| `onolys_engine.support` stays importable at the same path | Move under `implementation/` | Stable eval surface | mine |
| De-dup: where copies differ, engine wording wins | Ask per item | Owner delegated | mine |
| API keys: delete leftover `api_keys` Firestore docs and its rules entry | Leave data | Dead feature | mine |
| `tf.sh eval` maps to `eval/infra` root (own `-chdir`) | Separate script | One entry point | mine |
| R1 scope: named functions, methods, React components in package src; lambdas/inline callbacks exempt; tools/scripts excluded | All callables | Useful comments, no noise | mine |
| Docker builds and wheel checks run in CI only | Local | infra-rules | mine |
| Untracked repo-root leftovers deleted by an agent in the primary checkout (not part of a PR) | In PR | Untracked | mine |
| This brief's folder stays as the new agent_files | Delete | Needed | mine |
| Merge-candidate list, stale-docs list, contracts grouping, `shared/` split are decided in each part's PRD | Decide here | Need code-level detail | mine |

## Design

### Part 1 — Cleanup
- API keys: remove `auth/api_keys.py`, `auth/routes.py`, the `X-API-Key` path in `auth/deps.py` (`_from_api_key`, `new_key`, `parse_key`, `issue_api_key`, `rotate_api_key`, `revoke_*`), `current_user_token_only` if unused after, key constants (`constants.py:45,138-141`), quickstart + `EXTRA` key entries in `api_docs.py`, `tools/test_quickstart.py`, tests `tests/auth/test_keys.py`, `test_key_routes.py`, `test_key_activity.py`, key parts of `test_deps.py`, web `Settings.test.tsx` no-key assertion. Regenerate `openapi.json`, `docs/contracts`, web `schema.d.ts`.
- Tags: delete `engine-v0..v7`, `iaudit-archive`; remove `push: tags: 'v*'` (`prod-deploy-prod.yml:38-39`) and `("tag","v*")` (`scripts/ci/hosting_release.py:62`). Keep `engine-vN` changelog headings and `prod-YYYY-MM-DD.N` tags. Also remove the prod GitHub environment's `v*` deployment-ref policy via `gh` so `hosting_release.py` stays consistent.
- Remove combos add-on path (`addon` field, `addon_path`, `ctx.addon_*`, `with_addon`, `addon` param in `steps/llm_code.py`).
- Remove dead `onolys/infra/modules/hosting-publisher/` from `.github/path-filters.yml:17`; ffmpeg from `eval/backend/Dockerfile`; fix `tokens:generate` comment in `tokens.ts`/`tokens.css`.
- Delete untracked repo-root `engine/ engines/ frontend/ web/ infra/`.
- Browser check that login survives closing the tab (onolys web + eval web); fix only if it fails.

### Part 2 — Restructure
**API (`onolys/api/src/onolys_api/`)**
- `external/`: `gcs/` (`GcsBlobStore`, `BlobStore`, `pack/unpack/drop`; `fake.py` from `local_blobs.py` + `/v1/_fake_blob` route), `firestore/` (`store.py`, base `Doc`, `BlobPointer`), `firebase_auth/` (`verify.py`), `cloud_tasks/` (`tasks/queue.py`), `email/` (Resend sender, Firebase action links), `stt/` (provider-neutral types + `google_chirp.py`; one file per future provider).
- `routes/`: `sessions, transcript, audio, rating, runs, usage, voice, email, tasks, health`.py. Logic stays in feature folders.
- `utils/`: `constants, config, errors, ids, audio_formats`, `logging` (merge `logs.py` + `log_privacy.py`), HTTP middleware (`http.py` absorbs `auth/cache.py`; consider `request_body.py`).
- Merges where they belong: `auth/cache.py`→`http.py`, `tasks/claims.py`→`tasks/runner.py`, `logs`+`log_privacy`. Further merge candidates listed for owner review before doing them.
- Update eval imports and `eval/backend/pyproject.toml` ruff `banned-api`; Dockerfiles; `.github/path-filters.yml`.
- De-duplicate into the engine: `SESSION_TOO_LONG_MESSAGE`, `TRANSCRIPT_MAX_TURNS/_TURN_CHARS`, eval's own `CodedSpan`, eval's hardcoded "25 minutes or 6000 words".
- Eval takes product/engine facts directly: e.g. the 'session too long' text in `eval/backend` error catalog and `eval/web/src/generated/metadata.ts` is built from engine constants/messages. Audit eval's own config (e.g. `eval/backend/src/onolys_eval_backend/reports/miti.yaml`) for values copied from product/engine; replace with extension of the product config.

**Engine (`onolys/engine/src/onolys_engine/`)**
- `config/{evaluations, protocols, shared, contracts/allowed_pipelines.yaml}`.
- `implementation/{core (engine, loader, runner, state, request, protocol, transcript_v1, spans, presets, fixtures, support), llm, steps/<stage>, scoring, report, utils (constants, errors, safe_log, text_limits, validate)}`; `__init__.py`, `public.py`, `CHANGELOG.md` stay at top.
- `llm/` merges: `quiet`→`litellm_client`, `config`→`types`, `warm`+`send`→`calls.py`, `provider_errors`→`errors`.
- `steps/` stage folders: prepare (incl. checks), segment, code (llm + jev coders, globals), score (rules, counts, formulas, aggregate), report (report, tips).
- Every YAML header names its loader and class; every loader docstring names its YAML.
- `protocol.yaml` → checked Pydantic model; `prices.yaml` validated at load.
- Update `constants.py` dirs, `../shared/` paths in 5 pipelines, `schema_path()`, web `package.json:18` + report sample test, path filters, doc links, `eval/scripts/ci/test_check_image_scope.py`.

**Web (`onolys/web/src/`)**: `shared/` split per above (check each item's importers first); `styles/index.css` → `app/index.css`.

**Contracts**: group `docs/contracts/public/` into `sessions/ audio/ rating/ transcript/ runs/ errors/`; update `gen_contracts.py` `OUT_DIR`, tests, CI diff path.

**Tests location**: move tests to `tests/` subfolders in `scripts/ci/`, `eval/scripts/ci/`, `onolys/infra/scripts/`; update workflow paths.

**Infra**
- No module unification; one header line in each `environment` module stating deliberate differences.
- Flatten eval root to `eval/infra/`; commit `eval/infra/eval/backend.hcl` + `terraform.tfvars` (values = current examples); `onolys/infra/tf.sh` accepts `eval`.
- Switch all secret references (product + eval) to `latest`; remove `secret_versions` variable, `TF_VAR_secret_versions` usage and the pinning/rotation procedure from `docs/onolys/reference/infra.md` and eval infra README. Changing a key = update Secret Manager, then redeploy/restart.
- Bucket rename: code/var/env rename to `session_bucket` / `SESSION_BUCKET`; new buckets `onolys-staging-sessions`, `onolys-eval-sessions`, `onolys-prod-sessions` with same CORS/IAM/STT-agent grants; staging dry run first; copy prod objects; switch; delete old. `terraform plan` reviewed per env: only the bucket swap, nothing else. Runs without waiting for the owner: staging dry run first, then prod.
- Fix stale paths in infra READMEs.

### Part 3 — Comments
Rule R1. Ruff docstring rules (D10x) on src only; eslint jsdoc-require on src only. Backfill ~1,700 functions with plain-words 1–2 line comments.

### Part 4 — Docs (GitHub markdown only)
- `docs/README.md`: start-here walkthrough (what Onolys does → how a session flows → where each part lives) + index of every page.
- Diagrams (mermaid): end-to-end pipeline; engine config graph (YAML → loader → class); session state machine; deploy/release flow; eval flow.
- Glossary; engine internals page; short hand-written endpoint table; troubleshooting.
- Fix ~12 known stale items and every path changed by Parts 1–3. Skip ADRs, specs, examples, docs site.

### Rules to add
- R1 (coding-rules, folded into existing rule 12): every named source function/method/React component has a 1–2 line plain-words comment; tests, lambdas, inline callbacks exempt; lint-enforced.
- R4 (coding-rules + core-rules): engine stands alone, never imports API or eval. Shared limits/types/messages defined once in the engine; API and eval import them. Eval reads product/engine config directly; where it needs different values its config extends the product one, never copies.
- R5 (coding-rules + core-rules): engine YAML/MD/JSON in `config/`, code in `implementation/`; each YAML header names its loader, each loader names its YAML.
- R6 (rewrites existing coding rule 1): code is grouped by feature, except exactly three API layer folders — `routes/<service>.py` (endpoints), `utils/` (helpers), `external/<service>` (only way to reach outside services). Only `app.py`, `factory.py` at the API top.
- R7 (infra-rules): every test lives in a `tests/` folder, incl. CI and infra script tests.
- R8 (design-rules): `design-system/` holds only pieces usable by both web and eval; product-only UI in its feature.
- R9 (docs-rules): a PR changing behaviour, paths or the pipeline updates affected docs and diagrams; every page listed in `docs/README.md`.

## Goals, non-goals, anti-goals
- Goals: find any code by its folder name; eval depends on engine + `onolys_api.external/utils` only; everything needed to deploy is in git; docs give a full understanding from one entry page.
- Non-goals: infra module unification; feature flags; docs site; eval over HTTP; client-side metrics; flattening `src/`; renaming `ui/`.
- Anti-goals: any user-visible behaviour change; prod data loss in the bucket move; broken or slower CI; broken eval runs.

## Open risks
| Risk | Cheapest test |
|---|---|
| A moved path missed outside Python imports (Dockerfiles, path filters, workflows, package.json, docs) | grep old paths = 0; docker build api + eval; CI green |
| Bucket move breaks signed uploads (CORS), STT read grant, or IAM | Staging dry run: upload → transcribe → report |
| Comment backfill produces filler | Owner reviews a 20-function sample before the full backfill |
| Engine `config/` move breaks package data in the wheel | `test_wheel_contents.py` + `Engine.load("miti")` from built wheel |
