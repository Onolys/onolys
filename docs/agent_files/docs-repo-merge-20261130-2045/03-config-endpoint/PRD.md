---
status: draft
summary: One models.yaml (onolys/infra owns it, eval image copies it in), eval-only config stays under eval/, and eval runs get a required `endpoint` field (only `miti`) with a hidden-until-needed selector; existing runs backfilled once, no compat read path.
date: 2026-11-30
---
# PRD: 03 Config single source + eval endpoint

Repo/branch: Onolys/onolys / `docs/repo-merge` · Depends on: 01 (layout, root build context) · Owns: `eval/config/models.yaml` deletion, eval Dockerfile/CI/test config paths for models, `eval/` endpoint field (core, backend, web), report-file registry check · Does NOT own: rule text (05, rule 19), workflows (04), docs pages (07), engine folder layout.

## TL;DR
Both `models.yaml` files are byte-identical today [verified: `diff`], so the eval copy is deleted and eval reads `onolys/infra/models.yaml` (image `COPY` to the path the engine already searches). Eval keeps only config the product has no use for. Eval runs gain a required `endpoint` (`miti` only). One list of endpoints lives in `eval/core`; a test ties it to the engine's evaluation folders. UI shows a selector only once there are two endpoints. Old runs get one backfill; the code has no "missing endpoint" path.

## Problem
- `eval/config/models.yaml` duplicates `infra/models.yaml` (54 lines, identical) [verified]. 01 leaves the copy for this PRD.
- Eval `config/staging/stt_providers.yaml` equals product staging and prod copies except one comment line [verified: `diff`].
- Eval `routes.yaml` repeats the product's Gemini/Claude route blocks (YAML anchors cannot cross files) and adds eval routes [verified: diff shows `miti_code`, `miti_globals`, `tips`, `oneshot`, `test-broken-*` presets only in eval].
- Runs have no notion of which product endpoint is evaluated. Run field `engine` actually holds an evaluation id (`miti`, `miti-parts`, ...) [verified: `eval_group.py`, `EVALUATION_IDS`].

## Goals / Non-Goals
**Goals:** one `models.yaml`; every eval-only config file listed and under `eval/`; `endpoint` on every run, in API, UI and tests; no compat code.
**Non-Goals:** dedupe of route bodies or engine `constants.py` fallback model ids (audit 06); renaming `engine` to `evaluation` in the run schema; moving engine `evaluations/*` folders; any second endpoint.

## Requirements

### R1 Config inventory and owner
| File / value | Today | Owner after | Other side reads via |
|---|---|---|---|
| `infra/models.yaml` | product + eval copy | `onolys/infra/models.yaml` | eval image: `COPY onolys/infra/models.yaml /app/config/models.yaml` (same as api image) [verified: `api/Dockerfile:29`]; local/tests: `MODELS_FILE` env |
| `config/staging/routes.yaml` | eval-only content (superset) | `eval/config/staging/routes.yaml` | `ROUTES_FILE` |
| `config/staging/stt_providers.yaml` | duplicate of product | `eval/config/staging/` per lock | `Path(ROUTES_FILE).parent` [verified: `services.py:87`] |
| `backend/prices.yaml` | eval-only (no product match) [verified: grep] | `eval/backend/prices.yaml` | package data, as today |
| `backend/.../reports/miti.yaml` (tabs) | eval-only; built in eval PRs #6-#12 | stays `eval/backend/src/onolys_eval_backend/reports/` | `load_reports` |
| `datasets/*/manifest.yaml`, `mapping.yaml` | eval-only | `eval/datasets/` | CLI upload |
| `firestore.*`, `firebase.json` | eval project | `eval/` (01) | firebase CLI |
| `engine/.../evaluations/miti/report.yaml` | product report layout strings, **not** the eval tabs file | `onolys/engine` | engine only (name clash with eval `reports/miti.yaml`; note in docs 07) |
| `engine/constants.py` fallback route ids | duplicates routes values | untouched | audit 06 |
Path resolution: `models_path()` is `MODELS_FILE`, else `<ROUTES_FILE dir>/../models.yaml` [verified: `llm/models.py:55-64`]. In the image `ROUTES_FILE=config/staging/routes.yaml` resolves to `/app/config/models.yaml`: no engine change. Source tree has no `eval/config/models.yaml`, so dev/test code sets `MODELS_FILE=<repo>/onolys/infra/models.yaml`.

### R2 Eval-side edits for models
- Delete `eval/config/models.yaml`; eval Dockerfile (01 R4 `COPY eval/config`) adds the models `COPY`.
- `eval/scripts/ci/check_config.sh`: drop `config/models.yaml` from its file list; check `onolys/infra/models.yaml` instead.
- `backend/tests/helpers/runs.py` (`REPO_CONFIG / "models.yaml"`), `test_catalog.py:199`, `helpers/native.py` point to one constant for the product file.
- Test: eval `routes.yaml` presets only use `litellm_id`s that exist in `models.yaml` tiers (catches drift between the two files).

### R3 Endpoint model
- `core/constants.py`: `ENDPOINTS = {"miti": EVALUATION_IDS}` is the single list (endpoint to its evaluations). Type `Endpoint = Literal["miti"]`.
- Evaluation ids that belong to no endpoint, or to two, fail a core test. Test also asserts `EVALUATION_IDS == set(Engine.evaluations())` [verified: `engine.py:71`], so engine folders and the constant cannot drift.
- `reports.py`: report file stem must be a key of `ENDPOINTS` and its `evaluations:` equal that endpoint's list (replaces the ad hoc "claimed once" loop). Report YAML stays in `eval/`.
- Run doc `eval_runs/{id}`: new required `endpoint` (set in `build_run_doc`, from the requested endpoint). `SUMMARY_FIELDS` gains `endpoint`; `RunSummary` (web) gains `endpoint: Endpoint`.
- `POST /v1/runs`: required `endpoint`; every `engines[]` must belong to it, else 422 `Invalid run selection`. `rerun` copies the stored value. `dedupe_key` unchanged (the evaluation id implies the endpoint).
- `GET /v1/runs`, `/v1/options`, `/v1/datasets`: optional `endpoint` query. Runs: Firestore query filter plus ordering, so `firestore.indexes.json` adds composite `eval_runs (endpoint ASC, created_at DESC)`. Absent param = all endpoints. Options response gains `endpoints: list[str]` and `EngineOption.endpoint`.
- Datasets: manifest gains required `endpoint: miti` (9 manifests, one line each) and `DatasetMetadata.endpoint`. No existing `products` grouping exists in manifests [verified: grep]. Uploads take their endpoint from the run being created.
- Compare: runs from different endpoints cannot be compared; the compare request rejects the mix with 422.
- Core CLI (`eval run/compare`) is local-only and hardwired to `DEFAULT_EVALUATION`; no flag added.

### R4 Web
- `api.ts`: `Endpoint` type, `endpoint` on `RunSummary`/`RunInput`, `endpoint` param on `options`/`datasets`/`runs`.
- `NewRun` and `Runs`: endpoint selector rendered only when `options.endpoints.length > 1`. With one endpoint nothing changes visually; requests still send `endpoint=miti`. Selector scopes engines, datasets and run history shown.
- Selection state lives in the URL query (`?endpoint=`) so history links survive reload.

### R5 Existing data
One-off backfill of `eval_runs`: set `endpoint="miti"` where absent. The script is run once by the owner and is not committed (a committed migration is legacy code). Required field, no read-time default. Runs that fail validation after deploy are deleted by owner (precedent).

## Architecture
```
onolys/infra/models.yaml --(image COPY / MODELS_FILE)--> eval backend (load_models)
eval/config/staging/{routes,stt}.yaml, eval/backend/prices.yaml  (eval-owned)
eval/core ENDPOINTS --> backend create_run / options / datasets / runs filter --> web selector
engine evaluations/* ----(test: ids match)----> ENDPOINTS
reports/<endpoint>.yaml (tabs) ----(stem + evaluations validated against)----> ENDPOINTS
```
Seam with 01: 01 keeps the eval copy and the `COPY eval/config` line; 03 removes the copy file and adds the models `COPY`. Seam with 04: eval deploy trigger already includes `onolys/infra` only if 04 adds it; models.yaml change must redeploy eval, so 04 must treat `onolys/infra/models.yaml` as an eval trigger path (brief locks `infra` out) [OPEN-1].

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | models.yaml owner | `onolys/infra/` | `eval/` owns; move to root `config/` | Brief default; product prod needs it first |
| 2 | How eval finds it | Image `COPY` to `/app/config/models.yaml`; `MODELS_FILE` locally | Symlink; set `MODELS_FILE` in terraform | Mirrors api image; zero engine/tf change |
| 3 | Endpoint list | `ENDPOINTS` constant in `eval/core`, tested against engine folders | Derive from engine folders; derive from report files | Core CLI cannot import backend; test gives drift safety; engine folders are flat evaluation ids, not endpoints |
| 4 | Run field | New `endpoint`, keep `engine` as evaluation id | Rename `engine`; endpoint derived from engine | Rename touches stored docs, cells, web; derived value cannot filter in Firestore |
| 5 | Existing runs | One-off backfill, required field | Read-time default `miti` | No compat path; only miti exists |
| 6 | Datasets | Manifest `endpoint` field | No tag; derive from `miti_version` | Needed to scope list; `miti_version` is null for HLQC |
| 7 | Selector | Hidden while one endpoint | Always shown | No visible change per brief |
| 8 | stt file | Keep eval copy (lock) | Dedupe with product file | Owner lock; flagged [OPEN-2] |

## Manual steps (owner)
1. Before deploying merged eval: run the backfill (`eval_runs`, add `endpoint="miti"` where missing). Old code tolerates the extra field [verify at build: `_Record` model allows extras].
2. Deploy the composite index (`firebase deploy --only firestore:indexes`) before the new backend serves `?endpoint=`.
3. Re-upload dataset manifests (`eval upload <id>`) so bucket `manifest.json` carries `endpoint`; or delete non-conforming bucket manifests and re-upload.
4. Delete any run that still errors on load.

## Risks / Open Questions
- [OPEN-1] Eval must redeploy when `onolys/infra/models.yaml` changes (the file is baked into the image). Default: 04 adds that single file to the eval deploy path filter.
- [OPEN-2] Eval `stt_providers.yaml` equals product's. Default: keep eval-owned per lock; revisit if it stays identical (dedupe via the same `COPY`).
- [OPEN-3] Brief says engine pattern `evaluations/<endpoint>/`; reality is flat evaluation ids under `evaluations/`. Default: leave folders, endpoint is eval-side mapping. Restructure deferred.
- [OPEN-4] `PROD_ENGINE` (default selection) is one value; per-endpoint defaults need a map. [DEFERRED: second endpoint.]
- Risk: backfill missed, then run list errors. Mitigation: step 1 ordering; deletion fallback.
- Risk: route-body duplication (anchors) stays. Mitigation: R2 test checks ids exist; real dedupe in audit.

## Acceptance Criteria
- `eval/config/models.yaml` absent; eval image has `/app/config/models.yaml` equal to `onolys/infra/models.yaml`; `check_config.sh` passes.
- Backend tests: create run requires `endpoint`; wrong endpoint/evaluation pair 422; run summary and rerun carry it; `?endpoint=` filters runs, options, datasets; compare rejects mixed endpoints.
- Core tests: every evaluation in exactly one endpoint; `EVALUATION_IDS` equals engine folders; manifests carry `endpoint`.
- Reports test: stem and `evaluations` match `ENDPOINTS`.
- Web tests: no selector with one endpoint; selector scopes `NewRun` and `Runs` with two (fixture); requests send `endpoint`.
- Index file includes the new composite; `docs/eval/reference/backend-api.md` rows updated (07 may reword).
- Grep: no code path reads a run without `endpoint`.
