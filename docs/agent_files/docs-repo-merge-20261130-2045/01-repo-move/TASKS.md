---
status: draft
summary: Eight tasks - single move commit, then path fixes, one uv workspace and lock, engine_identity fix, Dockerfiles, docs/instruction links, local cleanup and final verification.
date: 2026-12-01
---
# Tasks: 01 Repo move
Source of truth: docs/agent_files/docs-repo-merge-20261130-2045/01-repo-move/PRD.md. Mechanical move of product code under `onolys/`, fresh copy of eval into `eval/`, one 4-member uv workspace, root-context Dockerfiles. No behaviour change except the forced `engine_identity` fix. Workflows (04), rule text (05), config merge (03), common removal (02), docs restructure (07) are out of scope.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Move commit: product into `onolys/`, eval copied into `eval/` | none | done |
| 2 | One uv workspace and one lock | 1 | done |
| 3 | `engine_identity` from `GIT_SHA` | 2 | done |
| 4 | Python path fixes (api, eval, scripts) | 2 | done |
| 5 | Web, script and firebase path fixes | 1 | done |
| 6 | Dockerfiles and dockerignore re-rooted | 2, 4 | in-progress |
| 7 | Instruction files and docs links | 1 | done |
| 8 | Local cleanup, reinstall, final verification | 3, 4, 5, 6, 7 | todo |

## Task 1 — Move commit
What it is / what it means: The single mechanical commit (PRD R1, R2, Decisions 1, 3, 4, 5, 10). Nothing is edited, so git rename detection and `git log --follow` stay clean.
What changes at a high level: `git mv` api, engine, web, infra, firebase into `onolys/`. Copy onolys-eval fresh into `eval/` with the PRD's exclusion list (no history, `docs`, `.github`, root pyproject, lock, AGENTS/CLAUDE, caches, venvs, node_modules). Eval `scripts/ci` lands in `eval/scripts/ci`; eval's `.gitignore` becomes `eval/.gitignore`. Eval docs reference/implementation move to `docs/eval/`. Root `scripts/`, `docs/`, `.github/`, `.claude/` stay. Never copy the primary checkout's untracked debris.
Done when: Root top level matches R1. `git log --follow onolys/api/src/onolys_api/app.py` shows pre-move history. `git ls-files eval` has no `docs/agent_files`, `docs/rules`, `uv.lock`, `AGENTS.md`. Eval firebase files are byte-identical to the source repo (AC 1, 2, 8). This is one commit with no content edits.

## Task 2 — One uv workspace and one lock
What it is / what it means: A single root environment where eval sees api and engine as workspace members (R3, Decision 6). Product prod pins must not drift.
What changes at a high level: Root `pyproject.toml` lists four members (`onolys/engine`, `onolys/api`, `eval/core`, `eval/backend`) and drops eval's git-rev pins. Add workspace `[tool.uv.sources]` in `eval/core` and `eval/backend`. Re-lock seeded from the product lock; accept only eval-forced version changes. Keep per-package pytest invocation and member-local tool config; confirm eval's pytest pythonpath still resolves.
Done when: `uv lock --check` passes. `uv sync --frozen` builds one env. `grep -c "git+https://github.com/Onolys/onolys" uv.lock` is 0. A diff of product prod pins versus the old lock shows only eval-forced changes. Each of the four packages can start `uv run --package <x> pytest --collect-only` (AC 3).

## Task 3 — engine_identity from GIT_SHA
What it is / what it means: A workspace install has no `direct_url.json` VCS info, so `engine_identity()` would raise at startup (R5 forced fix, Decision 7).
What changes at a high level: Replace the engine SHA source with env `GIT_SHA`, fallback to `git rev-parse HEAD` locally, keeping the 40-hex validation. Rewrite eval's `test_versions.py` (which currently reads the root pyproject rev pin) to assert the new source. Write the test first.
Done when: Tests cover env set, env unset with git fallback, and invalid value rejected. `uv run --package onolys-eval-backend pytest eval/backend/tests/runs` passes.

## Task 4 — Python path fixes
What it is / what it means: Repo-root lookups that stop at the old root now need one more level (R5 table). References staying inside `onolys/` or `eval/` are left unchanged.
What changes at a high level: Api tests and tools that resolve `docs/contracts/public/...` move to the repo-root `parents` index; `gen_contracts` default output becomes `onolys/api/openapi.json`. Api and engine tests that reference `scripts/ci` use the root. Eval `test_app.py` points at `docs/eval/reference/backend-api.md`. Drop the `uv.lock` exemption in eval `test_repo_guard`. Eval `check_config.sh` defaults its root to `eval/`. Update eval docs' relative links.
Done when: Tests were failing then pass: `uv run --package onolys-engine pytest onolys/engine`, `onolys-api` tests, `onolys-eval pytest eval/core/tests`, `onolys-eval-backend pytest eval/backend` (non-live, non-emulator). `lint-imports` from `onolys/api` passes (AC 4).

## Task 5 — Web, script and firebase path fixes
What it is / what it means: Fix non-Python references that cross the new boundary (R5, R6). Paths inside `onolys/` stay as they are.
What changes at a high level: Add one `../` level to the web tests that read `docs/...` (`miti-items`, `errors` tests). Prefix `onolys/` in root `scripts/ci/*` literals (`check_config.sh`, `pr_preview.sh`, `release_target.py`, `verify_staging_release.cjs`, the no-LLM-keys check) and `onolys/api/scripts/dev.sh`. `package.json` scripts, vite config and firebase paths are verified unchanged. `.github/**` is left to 04.
Done when: `npm run typecheck` and `npm test` pass in `onolys/web` and `eval/web` (AC 6). The affected scripts' own tests (for example the ci script tests under api/tests) pass. Firebase config files are unchanged except for moves.

## Task 6 — Dockerfiles and dockerignore re-rooted
What it is / what it means: Both images build from the repo root with `docker build -f <path> .` (R4, Decision 8).
What changes at a high level: `onolys/api/Dockerfile` and `eval/backend/Dockerfile` copy the root manifests plus all four member `pyproject.toml`, the needed sources, and runtime config at the new paths. Keep `--no-editable`. Drop `apt git` from the eval image. Root `.dockerignore` is re-pathed for the api image. Keep `eval/backend/Dockerfile.dockerignore`, re-pathed. Update `test_dev_script_and_image.py` for the new member globs and repo root.
Done when: That test file passes. `docker build -f onolys/api/Dockerfile .` and `docker build -f eval/backend/Dockerfile .` succeed. The eval container starts and `engine_identity()` returns a 40-hex SHA from `GIT_SHA` (AC 5). If docker is unavailable locally, record that and rely on the structural test plus CI in 04.

## Task 7 — Instruction files and docs links
What it is / what it means: Keep agent instructions and docs links correct after the move (R5 docs rows, R7). Content rewrite is 07 and rule text is 05.
What changes at a high level: Root `AGENTS.md` gets prefixed layout paths and an Eval section absorbing eval's scope line, core-rules note, eval reference links and the firestore deny-all note. Drop the "pinned to commit SHA / config copies synced by hand" bullets. `CLAUDE.md` stays `@AGENTS.md`. Mechanical link fixes in `README.md` and the product docs (about 10 files). Document the local-dev emulator port conflict (8080/9099) and the `eval/` firebase deploy cwd.
Done when: A link check over `docs/` finds no broken relative links. The R5 verification grep returns only in-folder refs outside `.github/workflows` and `docs/agent_files` (AC 7). `docs/rules/*` references are unchanged.

## Task 8 — Local cleanup, reinstall, final verification
What it is / what it means: Agent-owned cleanup after merge (R8, owner decision 2026-12-01) plus the end-to-end acceptance pass. The cleanup acts on the primary checkout, so run it only once the changes are merged there.
What changes at a high level: Delete untracked debris in `/root/projects/onolys/onolys` (`eval/.venv`, `engines/`, `frontend/`, old `eval/*`). Run `uv sync` at root, then `npm ci` in `onolys/web` and `eval/web`. Then walk the acceptance criteria.
Done when: Fresh `uv sync` and both `npm ci` runs succeed. Per-package tests for the four members, both web suites and the path grep are green (AC 1-7). Any gap is listed as a follow-up for 02, 04 or 07.
