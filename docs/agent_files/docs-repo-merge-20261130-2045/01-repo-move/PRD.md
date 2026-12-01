---
status: draft
summary: One move commit puts product code under onolys/, copies eval fresh into eval/, merges both Python workspaces into one uv workspace and one lock, re-roots Dockerfiles at repo root, and fixes every non-workflow path the move breaks.
date: 2026-11-30
---
# PRD: 01 Repo move

Repo/branch: Onolys/onolys / `docs/repo-merge` · Depends on: none (02, 03, 04 depend on this) · Owns: top-level layout; root `pyproject.toml`, `uv.lock`, `.dockerignore`, `.gitignore`; both Dockerfiles; `AGENTS.md` / `CLAUDE.md` / `README.md`; path fixes in code, tests, scripts, `package.json`, firebase files, docs links. Does NOT own: `.github/workflows/**` (04), rule text (05), config merge and `endpoint` (03), common-lib removal (02), docs restructure (07).

## TL;DR
Mechanical move, no behaviour change except one forced fix (`engine_identity`, below). Product folders go under `onolys/` with `git mv` (history kept for product). Eval is copied fresh into `eval/` (no history, no `docs/agent_files/`, no `docs/rules/`). One root uv workspace of 4 members, one `uv.lock`, eval sees api and engine as workspace members. Build contexts are the repo root. Rule: **keep every path relative to `onolys/` or `eval/` unchanged**, so only references that cross the new boundary (docs, .github, root pyproject) need edits.

## Problem
- Eval pins `onolys-api`/`onolys-engine` by git `rev` [verified: `onolys-eval/pyproject.toml` `[tool.uv.sources]` rev b40cf8a8…]; engine edits need push + bump.
- Two lockfiles, two Dockerfiles with different contexts, two firebase configs, duplicated scripts.
- Moving blindly breaks: tests that resolve the repo root via `parents[N]`, Dockerfile COPY paths, `.dockerignore`, `docs/` links, and eval's engine identity (reads git SHA from the pinned install).

## Goals / Non-Goals
**Goals:** layout below; `uv sync` at root gives one env; `uv run --package <x> pytest` works for all 4 members; both images build from root; every non-workflow path reference resolves.
**Non-Goals:** workflows (04); `@onolys/common` removal and eval web alias (02, eval web keeps `#v0.5.0` tag dep until then); config dedupe (03: `eval/config/models.yaml` stays a copy for now); rules text (05); docs restructure (07); dead-code removal (audit).

## Requirements

### R1 Final layout
```
.github/  .claude/  docs/  scripts/  AGENTS.md  CLAUDE.md  README.md
.gitignore  .dockerignore  pyproject.toml  uv.lock
onolys/  api/ engine/ web/ infra/ firebase/
eval/    core/ backend/ web/ config/ datasets/ fixtures/ infra/ tools/ scripts/
         firebase.json .firebaserc firestore.rules firestore.indexes.json .gitignore
```
| Item | Where | Why [evidence] |
|---|---|---|
| `api engine web infra firebase` | `onolys/` | product code |
| `scripts/ci/*` (product) | stays root `scripts/` | workflows are root and call `scripts/ci/…`; some read `.github/workflows` [verified: `check_no_llm_keys_in_pr_workflows.py` scans `.github/workflows`] |
| eval `scripts/ci/*` | `eval/scripts/ci/` | name clash: both repos have `check_config.sh`, `release_target.py` [verified: ls both] |
| `.github/` | root | GitHub requirement |
| `docs/` | root, product pages stay where they are | restructure is 07; moving now breaks code refs `docs/contracts/public/...` [verified: `api/tools/gen_contracts.py:45`, `web/tests/api/errors.test.ts:180`] |
| `.claude/settings.json` | root | only plugin marketplace, no paths [verified: read] |
| root `pyproject.toml`, `uv.lock` | root | uv workspace root |
| `.gitignore` | root keeps; eval's becomes `eval/.gitignore` (raw/, `*.cache`, terraform, tfplan) | nested gitignore is anchored to its folder, no merge conflicts |
| firebase | product: `onolys/firebase/`, `onolys/web/firebase.json`+`.firebaserc`; eval: `eval/firebase.json`, `.firebaserc`, `firestore.*` | two different Firebase projects (R6); no root firebase.json |

**Name collision `eval/` stub:** in git there is nothing to delete. `git ls-files eval` is empty in the worktree [verified]. The "stub" is untracked local debris in the primary checkout only (`eval/.venv`, `eval/core/.ruff_cache`, `eval/datasets/{synthetic,tofueval}`, plus `engines/`, `frontend/`) [verified: `ls /root/projects/onolys/onolys/eval`]. Never copy them into `eval/`. Cleanup is agent work (R8). Git history still has the old `eval/` tracked content (`git log -- eval` shows #82/#84/#86); irrelevant, none exists at the branch base.

### R2 Move commit
One commit: `git mv` product folders into `onolys/`, then copy eval (`rsync -a --exclude .git --exclude docs --exclude node_modules --exclude .venv --exclude dist --exclude '.*_cache' --exclude __pycache__ --exclude uv.lock --exclude pyproject.toml --exclude AGENTS.md --exclude CLAUDE.md --exclude .github`). Path-fix edits go in a **second** commit so `git log --follow` / rename detection stays clean. Eval docs: `docs/{reference,implementation}/*` -> `docs/eval/{reference,implementation}/` (3 + 1 files). Eval `docs/rules/` and `docs/agent_files/` not copied. Eval's old root `.github/`, `pyproject.toml`, `uv.lock`, `AGENTS.md` are inputs to 04 / R3 / R7, not copied.

### R3 One uv workspace
Root `pyproject.toml`: `members = ["onolys/engine", "onolys/api", "eval/core", "eval/backend"]`; delete eval's root `[tool.uv.sources]` git pins. Add `[tool.uv.sources]` to `eval/core` (`onolys-engine = { workspace = true }`) and `eval/backend` (`onolys-api`, `onolys-engine`, `onolys-eval` = workspace). Re-lock with `uv lock` seeded from the product `uv.lock` so prod pins do not move.
- Names: dists `onolys-api`, `onolys-engine`, `onolys-eval`, `onolys-eval-backend`; imports `onolys_api`, `onolys_engine`, `onolys_eval`, `onolys_eval_backend`. No collision [verified: pyprojects].
- `requires-python`: all four `>=3.12,<3.13`; both locks `==3.12.*` [verified]. No conflict.
- Dependency versions: 15 of 119 packages differ between locks, all patch/minor bumps (e.g. litellm 1.111.1 vs 1.111.0, openai 3.57.0 vs 3.60.0, pyyaml 6.0.3 vs 6.0.4) [verified: tomllib diff]. Eval-only adds: pdfplumber (extra `convert`), pillow, python-multipart, syrupy. Declared ranges overlap (firebase-admin `>=7.8` vs `>=6.5`, etc.), so a single resolution exists. Expect eval to move to newer versions where product is newer; only litellm/openai would differ in direction, and `uv lock` decides.
- Tests: `conftest.py` exists in `api/tests`, `core/tests`, `backend/tests`, `backend/conftest.py` and no `__init__.py`; running pytest across packages in one session would clash. Keep per-package invocation (`uv run --package X pytest <dir>`), as both CIs do today.
- Per-package ruff/importlinter/pytest config stays in each member pyproject. Fix `pytest pythonpath = ["src", "../fixtures"]` in `eval/backend/pyproject.toml`: still valid (`eval/fixtures`).

### R4 Dockerfiles (context = repo root, `docker build -f <path> .`)
| Dockerfile | Becomes | COPYs |
|---|---|---|
| `api/Dockerfile` | `onolys/api/Dockerfile` | manifests: `pyproject.toml uv.lock` + 4 member `pyproject.toml` (all workspace members must exist for uv); source: `onolys/engine`, `onolys/api/src`; runtime: `onolys/infra/models.yaml`, `onolys/infra/{prod,staging}/*.yaml`, `onolys/api/docker-entrypoint.sh` |
| `backend/Dockerfile` | `eval/backend/Dockerfile` | manifests: same 5; source: `onolys/engine`, `onolys/api/src`, `eval/core/src`, `eval/backend/src`, `eval/backend/prices.yaml`; runtime: `eval/config` -> `/app/config`; drops `apt git` (no git dep any more) |
- `uv sync --frozen --no-dev --package <x>` keeps `--no-editable`; the api image installs without the eval members' source but needs their manifests.
- `.dockerignore`: root file stays the allow-list style for the api image, re-pathed (`onolys/infra/**` with the same `!` exceptions, `eval`, `onolys/web`, `docs`, `.github`, `onolys/firebase`, tests, datasets). `eval/backend/Dockerfile.dockerignore` is kept and re-pathed; BuildKit prefers `<Dockerfile>.dockerignore` over the root file [verified: eval already relies on it]. The two images need opposite allow-lists, so one file would be fragile. [RESOLVED: default - two files; revisit only if BuildKit is not used in CI (owner 2026-12-01)]
- `api/tests/scripts/test_dev_script_and_image.py` parses root `pyproject.toml` members and `.dockerignore` and asserts the Dockerfile copies each member; update member globs and `REPO` to repo root [verified: lines 17-22, 160-164].

### R5 Path-breakage inventory (all outside `.github/workflows`)
Rule of thumb: `parents[N]` that stops inside `onolys/` or `eval/` is unaffected; a ref to repo-root things (`docs/`, `.github/`, root `pyproject.toml`, `.dockerignore`, `uv.lock`) needs `+1`.
| Where | Break | Fix |
|---|---|---|
| `onolys/api/tests/{conftest,test_public_contract,…}.py`, `onolys/api/tools/gen_contracts.py:43-45`, `rating/test_validate.py:220` | `ROOT/"docs/contracts/public/…"` via `parents[2]` | `parents[3]` (repo root); `gen_contracts` `DEFAULT_OUT` -> `onolys/api/openapi.json` |
| `api/tests/test_config.py:121`, `test_logs.py:314`, `voice/test_provider.py:48`, `audio/test_upload_failure.py:24`, `helpers/config.py`, `engine/tests/helpers/config.py`, `constants.py:21` (`infra/staging`) | refs `scripts/ci`, `api/Dockerfile`, `infra/…` | `infra/`, `api/` now under `onolys/` = old `parents[N]` lands on `onolys/` (valid); `scripts/ci` is root, so use `parents[3]` for it |
| `scripts/ci/check_config.sh`, `pr_preview.sh`, `check_no_llm_keys…py`, `release_target.py`, `verify_staging_release.cjs` | `infra/…`, `api/…`, `web/…` literals | prefix `onolys/`; root-relative `.github` unchanged |
| `onolys/api/scripts/dev.sh:11` | `ROOT=../..` then uv/infra | uv runs from repo root; infra path `onolys/infra` |
| `onolys/web/tests/features/rating/miti-items.test.ts:3`, `web/tests/api/errors.test.ts:180` | `../../../../docs/…` / `../docs/…` | add one `../` level |
| `onolys/web/package.json` `gen:api`, `test` | `../api/openapi.json`, `../engine/src/…`, `--config ../firebase/firebase.json` | unchanged (all inside `onolys/`) [verified: package.json] |
| `onolys/web/vite.config.ts`, `tests/helpers/csp.ts` | read `web/firebase.json` | unchanged |
| `.github/actions/setup-emulators`, docs referencing `firebase/` | path | 04 (action) / link fix pass (docs) |
| eval `backend/tests/test_app.py:17` | `parents[2]/"docs/reference/backend-api.md"` | `parents[3]/"docs/eval/reference/backend-api.md"` |
| eval `backend/tests/runs/test_versions.py:22` | reads root `pyproject` rev pin | rewrite with `engine_identity` (below) |
| eval `core/tests/test_repo_guard.py` | `git ls-files` with `cwd=parents[2]` (= `eval/`) | works unchanged: relative names, 200 KB cap and dataset rules still apply to `eval/` subtree; drop the `"uv.lock"` exemption entry (no eval lock) [verified: read] |
| eval `parents[3]/"config/…"`, `datasets`, `fixtures`, `firestore.indexes.json` | all inside `eval/` | unchanged |
| eval `scripts/ci/check_config.sh` | `config/models.yaml` default ROOT | ROOT -> `eval/` |
| eval docs (4 files) | `../../core/…`, `../../infra/…` | `../../../eval/…` |
| product docs (10 files, 16 links) + `AGENTS.md`, `README.md` | `engine/README.md`, `web/`, `api/README.md` | mechanical sed to `onolys/…`; content rewrite is 07 [verified: grep count] |
Verification grep after the move: `grep -rnE "(^|[^a-z/])(api|engine|web|infra|firebase)/" --exclude-dir=agent_files --exclude-dir=node_modules` outside workflows must return only in-folder refs.

**Forced code fix: `engine_identity()`** (`eval/backend/src/onolys_eval_backend/runs/versions.py:13-22`) reads `vcs_info.commit_id` from the engine's `direct_url.json`; a workspace install has none, so it raises `RuntimeError` at startup. Replace `engine_git_sha` with the repo commit: env `GIT_SHA` (already a Docker `ARG`/`ENV` in both images), fallback `git rev-parse HEAD` locally; keep the 40-hex check. Update `test_versions.py` to assert the same source.

### R6 Firebase / GCP
Eval keeps its project: `.firebaserc` `default: onolys-eval`, hosting target `eval` -> site `onolys-eval-app`; `firebase.json` hosting `public: web/dist`, Firestore rules deny-all, emulators auth 9099 / firestore 8080 [verified: read]. Product: project `onolys`, targets `app`/`app-staging` in `onolys/web/.firebaserc`; `onolys/firebase/firebase.json` is emulator+rules only. Both emulators use port 8080/9099: never run both at once (document). Relative `public` is resolved against the config file's directory, so eval deploy must run with cwd `eval/` or `--config eval/firebase.json` (04).

### R7 Instruction files
Root `AGENTS.md` keeps product content, adds an Eval section absorbing eval's AGENTS.md (scope line, "read core rules before changing dataset items", eval reference links, firestore deny-all note) and drops the "pinned to commit SHA / config copies synced by hand" bullets. Layout table paths prefixed (`onolys/engine/README.md`). `CLAUDE.md` stays `@AGENTS.md`. Eval's AGENTS/CLAUDE not copied. Rule-file references stay `docs/rules/*` (05 edits text).

### R8 Local cleanup (agent work, owner decision 2026-12-01)
After merge, the implementing agent: deletes untracked debris in the primary checkout `/root/projects/onolys/onolys` (`eval/.venv`, `engines/`, `frontend/`, old `eval/*`), runs `uv sync` at root, then `npm ci` in `onolys/web` and `eval/web`.

## Architecture
```mermaid
flowchart LR
  R[root pyproject + uv.lock] --> E1[onolys/engine]
  R --> A[onolys/api]
  R --> C[eval/core]
  R --> B[eval/backend]
  A --> E1
  C --> E1
  B --> A
  B --> C
```
Import direction is one-way: `eval/` -> `onolys/`. Nothing in `onolys/` imports `eval/` (guard is 04). Dockerfiles `COPY` whole `onolys/engine` for the wheel's bundled protocol/fixtures, `onolys/api/src` only.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Product placement | `git mv` api/engine/web/infra/firebase to `onolys/` | copy; leave at root | keeps history; matches locked layout |
| 2 | Root `scripts/` | stays root | move to `onolys/scripts` | workflows are root; scripts read `.github`; avoids touching workflow call sites |
| 3 | Product docs | unchanged place in `docs/` | move to `docs/onolys/` now | 07 rebuilds; code refs `docs/contracts/public` |
| 4 | Eval docs | `docs/eval/{reference,implementation}/`, links fixed | leave in `eval/docs` | brainstorm target layout; eval test reads backend-api.md |
| 5 | Commits | move commit + separate path-fix commit | one commit | rename detection stays clean |
| 6 | Python | 4-member workspace, workspace sources | path deps per package | one lock, locked decision |
| 7 | Engine SHA | `GIT_SHA` env, git fallback | drop field; parse lock | field is recorded on eval runs; env already set in images |
| 8 | .dockerignore | root file for api + keep eval `Dockerfile.dockerignore` | single root file | opposite allow-lists |
| 9 | Firebase | no root firebase.json; each stays with its app | one merged file | separate projects/sites |
| 10 | Eval scripts | `eval/scripts/` | merge into root scripts | name clashes |

## Manual steps
- Local debris cleanup and reinstall: agent work, see R8.
- Owner: GitHub secrets/WIF (04), archiving old repos (after first green eval deploy). Dataset licences: [RESOLVED: closed, legal ok (owner 2026-12-01)].

## Risks / Open Questions
- [RESOLVED: default - copy as-is, `test_repo_guard` stays (owner 2026-12-01)] `eval/datasets` (336 KB, 29 tracked files) copied as decided; `docs/` ignore of `**/raw/` kept in `eval/.gitignore`. Default: copy as-is, tests guard (`test_repo_guard`) stays.
- [RESOLVED: default - two files (R4); revisit if BuildKit is not used in CI, verify in 04 (owner 2026-12-01)] Single `.dockerignore` vs two. Default: two (R4); revisit if BuildKit is not used in CI (legacy builder ignores `Dockerfile.dockerignore`) [verify in 04].
- [RESOLVED: default - seed from product lock, accept only eval-forced changes (owner 2026-12-01)] Combined `uv lock` could bump product prod pins (litellm/openai). Default: seed from product lock, accept only eval-forced changes.
- [RESOLVED: default - accept; 03 may add path-scoped hash (owner 2026-12-01)] `engine_identity` semantics: engine SHA now = whole-repo commit, so runs from different eval-only commits show different "engine" SHAs. Default: accept; 03 may add path-scoped hash.
- [RESOLVED: default - document the local-dev port conflict (owner 2026-12-01)] Both Firebase emulators bind 8080/9099; CI jobs run separately so fine; local dev conflict only. Default: document.
- [DEFERRED] Docs content rewrite -> 07; workflows, secrets -> 04; `onolys-common` -> 02.
- Risk: stale `eval/web` `package-lock.json` still resolves `@onolys/common` from git; unchanged until 02.

## Acceptance Criteria
1. `git ls-files eval | head` shows only copied eval content; no `docs/agent_files`, `docs/rules`, `uv.lock`, `AGENTS.md` under `eval/`.
2. Root has exactly the R1 top level; `git log --follow onolys/api/src/onolys_api/app.py` shows pre-move history.
3. `uv lock --check` passes; `uv sync --frozen` builds one env; `grep -c "git+https://github.com/Onolys/onolys" uv.lock` = 0.
4. Per package passes: `uv run --package onolys-engine pytest onolys/engine`, `onolys-api`, `onolys-eval pytest eval/core/tests`, `onolys-eval-backend pytest eval/backend` (non-live, non-emulator); `lint-imports` from `onolys/api` passes.
5. `docker build -f onolys/api/Dockerfile .` and `docker build -f eval/backend/Dockerfile .` succeed; eval container starts and `engine_identity()` returns a 40-hex SHA from `GIT_SHA`.
6. `npm run typecheck` and `npm test` pass in `onolys/web` and `eval/web`.
7. Path grep (R5) returns no stale references outside `.github/workflows` and `docs/agent_files`; all docs links under `docs/` resolve.
8. `firebase.json`/`.firebaserc` in `eval/` unchanged byte-for-byte from `onolys-eval@dbd5fe4`.
