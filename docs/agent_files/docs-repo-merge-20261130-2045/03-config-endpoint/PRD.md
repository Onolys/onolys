---
status: draft
summary: All config except eval report YAMLs lives once in onolys/ (models, routes, stt_providers, prices; eval image copies them in); eval keeps only report YAMLs and dataset data. Eval runs get a required `endpoint` field (only `miti`) with a hidden-until-needed selector; existing runs backfilled once by an agent, no compat read path.
date: 2026-11-30
---
# PRD: 03 Config single source + eval endpoint

Repo/branch: Onolys/onolys / `docs/repo-merge` · Depends on: 01 (layout, root build context) · Owns: deletion of `eval/config/` (models, routes, stt) and `eval/backend/prices.yaml`, merge of eval routes into `onolys/infra/staging/routes.yaml`, move of prices to `onolys/infra/prices.yaml`, eval Dockerfile/CI/test config paths for models, `eval/` endpoint field (core, backend, web), report-file registry check · Does NOT own: rule text (05, rule 19), workflows (04), docs pages (07), engine folder layout.

## TL;DR
Both `models.yaml` files are byte-identical today [verified: `diff`], so the eval copy is deleted and eval reads `onolys/infra/models.yaml` (image `COPY` to the path the engine already searches). Owner decision (2026-12-01): eval keeps ONLY report YAML(s) (which metrics/tabs the eval page shows) and dataset manifests/data; every other config file lives once in `onolys/`, even if only eval uses it. Eval runs gain a required `endpoint` (`miti` only). One list of endpoints lives in `eval/core`; a test ties it to the engine's evaluation folders. UI shows a selector only once there are two endpoints. Old runs get one backfill; the code has no "missing endpoint" path.

## Problem
- `eval/config/models.yaml` duplicates `infra/models.yaml` (54 lines, identical) [verified]. 01 leaves the copy for this PRD.
- Eval `config/staging/stt_providers.yaml` equals product staging and prod copies except one comment line [verified: `diff`]; eval copy is deleted.
- Eval `routes.yaml` is a superset of `infra/staging/routes.yaml` (same anchors, plus extra entries) [verified: diff shows `miti_code`, `miti_globals`, `tips`, `oneshot` routes, the `oneshot` claude preset and `test-broken-tiers`/extra broken-route entries only in eval]. Extra entries are merged into the product file; eval copy deleted.
- Runs have no notion of which product endpoint is evaluated. Run field `engine` actually holds an evaluation id (`miti`, `miti-parts`, ...) [verified: `eval_group.py`, `EVALUATION_IDS`].

## Goals / Non-Goals
**Goals:** one copy of every config file (models, routes, stt, prices) in `onolys/`; eval holds only report YAMLs and dataset data; `endpoint` on every run, in API, UI and tests; no compat code.
**Non-Goals:** dedupe of route bodies or engine `constants.py` fallback model ids (audit 06); renaming `engine` to `evaluation` in the run schema; moving engine `evaluations/*` folders; any second endpoint.

## Requirements

### R1 Config inventory and owner
| File / value | Today | Owner after | Other side reads via |
|---|---|---|---|
| `infra/models.yaml` | product + eval copy | `onolys/infra/models.yaml` | eval image: `COPY onolys/infra/models.yaml /app/config/models.yaml` (same as api image) [verified: `api/Dockerfile:29`]; local/tests: `MODELS_FILE` env |
| `config/staging/routes.yaml` | eval copy = superset of product `infra/staging/routes.yaml` | `onolys/infra/staging/routes.yaml` (eval's extra entries merged in; eval copy deleted) | eval image `COPY onolys/infra/staging/routes.yaml /app/config/staging/routes.yaml`; `ROUTES_FILE` locally |
| `config/staging/stt_providers.yaml` | duplicate of product | `onolys/infra/staging/stt_providers.yaml` (eval copy deleted) | image `COPY` next to routes (`Path(ROUTES_FILE).parent` [verified: `services.py:87`]); `ROUTES_FILE` dir locally |
| `backend/prices.yaml` | eval-only (no product match) [verified: grep: only `costs.py`, `backend/Dockerfile:19`, `pyproject.toml:37`] | `onolys/infra/prices.yaml` (beside `models.yaml`; eval-only use, lives in onolys/ per owner) | image `COPY onolys/infra/prices.yaml`; `costs.py` reads a path env var (`PRICES_FILE`) instead of package data; tests set it |
| `backend/.../reports/miti.yaml` (tabs) | eval-only; built in eval PRs #6-#12 | stays `eval/backend/src/onolys_eval_backend/reports/` | `load_reports` |
| `datasets/*/manifest.yaml`, `mapping.yaml` | eval-only data, not config | `eval/datasets/` (kept) | CLI upload |
| `firestore.indexes.json`, `firestore.rules`, `firebase.json` | eval Firebase project deploy files (not runtime config; product has its own under `onolys/firebase`) | `eval/` (01, kept) | firebase CLI [judgement call, see Risks] |
| `engine/.../evaluations/miti/report.yaml` | product report layout strings, **not** the eval tabs file | `onolys/engine` | engine only (name clash with eval `reports/miti.yaml`; note in docs 07) |
| `engine/constants.py` fallback route ids | duplicates routes values | untouched | audit 06 |
Path resolution: `models_path()` is `MODELS_FILE`, else `<ROUTES_FILE dir>/../models.yaml` [verified: `llm/models.py:55-64`]. In the image `ROUTES_FILE=config/staging/routes.yaml` resolves to `/app/config/models.yaml`: no engine change. Source tree has no `eval/config/` directory, so dev/test code sets `MODELS_FILE=<repo>/onolys/infra/models.yaml`, `ROUTES_FILE=<repo>/onolys/infra/staging/routes.yaml`, `PRICES_FILE=<repo>/onolys/infra/prices.yaml`. Same COPY-into-image + env-path pattern for all four files.

### R2 Eval-side edits for config
- Delete `eval/config/` (models, routes, stt_providers) and `eval/backend/prices.yaml`; eval Dockerfile (01 R4 `COPY eval/config`, `COPY backend/prices.yaml`) replaced by `COPY` of the four `onolys/infra` files above (models, staging routes, staging stt, prices). Drop the `prices.yaml` package-data entry in `eval/backend/pyproject.toml`.
- Merge eval's extra entries into `onolys/infra/staging/routes.yaml` (routes `miti_code`, `miti_globals`, `tips`, `oneshot`; the `claude` preset `oneshot` override; `test-broken-*` presets). Comment header text is taken from eval where it describes added entries; the Claude-default header stays.
- `eval/scripts/ci/check_config.sh`: drop eval `config/*` from its file list; check the four `onolys/infra` files instead.
- `backend/tests/helpers/runs.py` (`REPO_CONFIG / "models.yaml"`), `test_catalog.py:199`, `helpers/native.py` point to one constant for the `onolys/infra` files.
- Product impact check: no product code change needed. Engine reads route keys by name; added `miti_code`/`miti_globals`/`tips` map to `alias: mid` and `oneshot` to a Gemini route, staging-only (prod routes untouched; test-broken presets are staging-only already). Product CI must stay green with the merged staging routes (existing route-schema tests run on `infra/staging/routes.yaml`). `prices.yaml` is read only by eval code; it sits in `onolys/infra/` per owner, product must not start reading it (import guard in 04 covers code, not data; reviewers check).
- Test: eval `routes.yaml` presets only use `litellm_id`s that exist in `models.yaml` tiers (catches drift between the two files).

### R3 Endpoint model
- `core/constants.py`: `ENDPOINTS = {"miti": EVALUATION_IDS}` is the single list (endpoint to its evaluations). Type `Endpoint = Literal["miti"]`.
- Evaluation ids that belong to no endpoint, or to two, fail a core test. Test also asserts `EVALUATION_IDS == set(Engine.evaluations())` [verified: `engine.py:71`], so engine folders and the constant cannot drift.
- `reports.py`: report file stem must be a key of `ENDPOINTS` and its `evaluations:` equal that endpoint's list (replaces the ad hoc "claimed once" loop). Report YAML stays in `eval/` (the only config eval owns).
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
One-off backfill of `eval_runs`: set `endpoint="miti"` where absent. The script is run once by the implementing agent (with available gcloud/Firestore credentials) and is not committed (a committed migration is legacy code). Required field, no read-time default. Runs that fail validation after deploy are deleted by the agent.

## Architecture
```
onolys/infra/models.yaml --(image COPY / MODELS_FILE)--> eval backend (load_models)
onolys/infra/staging/{routes,stt_providers}.yaml, onolys/infra/prices.yaml --(image COPY / ROUTES_FILE, PRICES_FILE)--> eval backend
eval keeps only reports/<endpoint>.yaml + datasets/ (data)
eval/core ENDPOINTS --> backend create_run / options / datasets / runs filter --> web selector
engine evaluations/* ----(test: ids match)----> ENDPOINTS
reports/<endpoint>.yaml (tabs) ----(stem + evaluations validated against)----> ENDPOINTS
```
Seam with 01: 01 keeps the eval copy and the `COPY eval/config` line; 03 removes the copy file and adds the models `COPY`. Seam with 04: every config file moved into `onolys/` is baked into the eval image, so 04 must treat all of these as eval deploy trigger paths: `onolys/infra/models.yaml`, `onolys/infra/prices.yaml`, `onolys/infra/staging/routes.yaml`, `onolys/infra/staging/stt_providers.yaml` (brief locks other `onolys/infra` out) [RESOLVED: all four are eval triggers (owner 2026-12-01)].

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
| 8 | stt file (and routes, prices) | Single copy in `onolys/infra`; eval copies via image `COPY`; eval keeps only report YAMLs (owner 2026-12-01) | Keep eval copies | Owner decision supersedes the earlier lock; one source for all config |
| 9 | Eval Firebase deploy files | Stay in `eval/` (owner 2026-12-01; eval files in `eval/`, onolys files in `onolys/`) | Move to `onolys/` | Owner principle |

## Agent steps (owner decision 2026-12-01: run by implementing agents with available credentials, gcloud and gh; not the owner)
1. Before deploying merged eval: run the backfill (`eval_runs`, add `endpoint="miti"` where missing). Old code tolerates the extra field [verify at build: `_Record` model allows extras].
2. Deploy the composite index (`firebase deploy --only firestore:indexes`, `--project` explicit for the eval project) before the new backend serves `?endpoint=`.
3. Re-upload dataset manifests (`eval upload <id>`) so bucket `manifest.json` carries `endpoint`; or delete non-conforming bucket manifests and re-upload.
4. Delete any run that still errors on load.

## Risks / Open Questions
- OPEN-1 Eval must redeploy when `onolys/infra/models.yaml` changes (the file is baked into the image). Default: 04 adds that single file to the eval deploy path filter. [RESOLVED: all four moved config files are eval deploy trigger paths (owner 2026-12-01)]
- OPEN-2 [RESOLVED: eval `stt_providers.yaml` copy deleted; routes and prices also move to `onolys/`; eval keeps only report YAMLs (owner 2026-12-01)]
- [RESOLVED: owner 2026-12-01] eval `firebase.json`, `firestore.indexes.json`, `firestore.rules` stay in `eval/` (eval-project deploy files). Principle: eval files live in `eval/`, onolys files in `onolys/`.
- Routes merge conflicts: none clashing by key (eval only adds entries) but headers/comments differ and prod keeps Gemini defaults while staging/eval use Claude; merge touches `infra/staging/routes.yaml` only.
- [RESOLVED: default - leave folders, endpoint is eval-side mapping, restructure deferred (owner 2026-12-01)] Brief says engine pattern `evaluations/<endpoint>/`; reality is flat evaluation ids under `evaluations/`. Default: leave folders, endpoint is eval-side mapping. Restructure deferred.
- [RESOLVED: default - single value now, per-endpoint map deferred to second endpoint (owner 2026-12-01)] `PROD_ENGINE` (default selection) is one value; per-endpoint defaults need a map. [DEFERRED: second endpoint.]
- Risk: backfill missed, then run list errors. Mitigation: step 1 ordering; deletion fallback.
- Risk: route-body duplication (anchors) stays. Mitigation: R2 test checks ids exist; real dedupe in audit.

## Acceptance Criteria
- `eval/config/` and `eval/backend/prices.yaml` absent; eval image has `/app/config/models.yaml`, `/app/config/staging/{routes,stt_providers}.yaml` and prices equal to the `onolys/infra` files; `check_config.sh` passes; `onolys/infra/staging/routes.yaml` contains the merged eval entries.
- Backend tests: create run requires `endpoint`; wrong endpoint/evaluation pair 422; run summary and rerun carry it; `?endpoint=` filters runs, options, datasets; compare rejects mixed endpoints.
- Core tests: every evaluation in exactly one endpoint; `EVALUATION_IDS` equals engine folders; manifests carry `endpoint`.
- Reports test: stem and `evaluations` match `ENDPOINTS`.
- Web tests: no selector with one endpoint; selector scopes `NewRun` and `Runs` with two (fixture); requests send `endpoint`.
- Index file includes the new composite; `docs/eval/reference/backend-api.md` rows updated (07 may reword).
- Grep: no code path reads a run without `endpoint`.
