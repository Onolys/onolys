# Code Run — 2026-11-29 — API Task 10c: leaf lint and terminal wiring

Branch: `refactor/revamp`; starting checkpoint: `4a18eb6e`; delegated Task 10 batch.

## Scope and implementation

Read project AGENTS, mission, coding rules, dev-code, and 06 PRD R2b / Task 10. Changes are restricted to API lint configuration, the existing sweep import exception, this artifact and `api/README.md`. No emulator, install, branch/worktree change, pull, push, PR, deployment or tag operation was run. TASKS and frozen documentation remain unchanged. Concurrent relay work owns its source/tests and is excluded from this commit.

- Added a direct forbidden import-linter contract for `data` and `auth` against `routes`, `sessions`, and `pipeline`. Existing `tasks` and `transcription` contracts already enforce the same edges; the transcription app ban and engine public-surface contract are preserved exactly. `allow_indirect_imports = true` enforces the specified direct dependency boundary.
- Added Ruff `TID251` to the existing E/F/I/UP/B selection. Exact banned names in `onolys_api.data.store`: `get_unowned_doc`, `set_unowned_doc`, `update_unowned_doc`, and `query_unowned`. Every diagnostic points callers to the owner-scoped API with uid.
- Import-linter checks module dependencies; the symbol-level ownerless rule uses the vendor Ruff [banned-api configuration](https://docs.astral.sh/ruff/settings/#lint_flake8-tidy-imports_banned-api), which supports both imports and attribute access. No custom import graph or guard test was introduced.
- Only `query_unowned` in the existing multiline sweep import has a line-level `noqa: TID251`. The only file exception is `tests/data/test_documents.py`, which directly tests the ownerless API. There is no src-wide, data-wide, sweep-file-wide or tests-wide ownerless exemption. Data-store declarations and internal direct calls need no exemption.
- README now documents `uv sync --frozen --package onolys-api`, the current unit selector, and the dual-emulator CI selector bounded by `-n 2 --dist worksteal`. Java 21 / firebase-tools 15.37.0 and `dev.sh --check` / `--quickstart` are documented. Lint invocation includes the required `api/` working directory for import-linter.

## Test-first vendor-linter evidence

Before the change, a disposable copy of API/engine/tests plus the original configuration accepted an injected `import onolys_api.sessions.state` in `data/__init__.py`: exit 0, **3 contracts kept, 0 broken**. Ruff stdin likewise accepted a forbidden ownerless import and attribute access: exit 0, **All checks passed!** This reproduced the missing enforcement before editing configuration.

After the change, the same actual installed tools (`ruff 0.17.6`, workspace `lint-imports`) were exercised via Python subprocesses. The import graph probes copied `api/src/onolys_api`, `engine/src/onolys_engine`, `api/tests` and `api/pyproject.toml` into `tempfile.TemporaryDirectory`, set `PYTHONPATH` to that directory, then ran the workspace venv `lint-imports pyproject.toml --no-cache --no-logo` there. Ruff probes used `uv run --no-sync --package onolys-api ruff check --stdin-filename <path> --select TID251 --output-format concise -` with source supplied on stdin. Every expected exit code and diagnostic was asserted.

| Probe | Actual result |
|---|---|
| Clean copied graph | Exit 0; 4 contracts kept, 0 broken; 345 files / 2264 dependencies |
| Each of data, auth, tasks, transcription importing routes.sessions, sessions.state and pipeline.run | Each run exits 1; all three forbidden edges reported, 12 prohibited edges exercised |
| API imports existing engine internal `onolys_engine.loader` | Exit 1; engine public-surface contract BROKEN |
| Each of four ownerless names imported by a route | Each exits 1 with TID251 and the owner-scoped API message |
| Each of four names accessed through `from onolys_api.data import store; store.<name>(...)` | Each exits 1 with TID251 |
| Actual sweep source, actual ownerless data test, actual data-store implementation | Each exits 0 with TID251 selected |
| New get_unowned_doc import in sweep file, ordinary test file, and data-store file | Each exits 1; proves the exemptions are narrow |

An initial extra engine probe named a nonexistent `onolys_engine.core` module, which does not produce an internal-module dependency. It was replaced with the real `onolys_engine.loader` import and correctly failed. No product/config correction was needed. All copied trees were removed by temporary-directory cleanup; no repository file was temporarily replaced, and no probe or custom guard is committed.

## Final targeted checks

- From `api/`: `uv run --no-sync --package onolys-api lint-imports pyproject.toml --no-cache --no-logo` → **4 contracts kept, 0 broken** (345 files, 2264 dependencies).
- `uv run --no-sync --package onolys-api ruff check api --exclude api/tests/voice/test_relay.py` → **All checks passed!** The sole initial full-Ruff failure was concurrent relay-test import ordering; that file belongs to the race worker and was not edited here.
- `uv run --no-sync --package onolys-api ruff format --check api/src/onolys_api/sessions/sweep_scan.py` → **1 file already formatted**.
- `git diff --check` → exit 0.

No pytest suite or emulators were run for this lint/docs batch. The parent owns the remaining Task 9/10 review, relay regression checks, full acceptance/coverage, hosted timing gates and eventual post-merge spike/tag work; this batch makes no completion claim for those gates.
