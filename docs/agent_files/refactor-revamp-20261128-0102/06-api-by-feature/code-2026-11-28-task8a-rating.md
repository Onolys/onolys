# Code run — 2026-11-28 — 06 Task 8a rating validation

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `486b6c67054b5390a180a3558efff1c61fd659ca`; `git pull --ff-only` reported **Already up to date.**
Implementation/evidence commit: `06-api-by-feature: Task 8a — Group rating validation and schema`.

Read project AGENTS, mission, coding rules, dev-code, 06 PRD R1/O6 and Task 8. No new branch/worktree, sub-agent, PR, push, deployment, provider call or TASKS edit.

## Changes and intentional decisions

- Used `git mv` before merging rating validation, schema construction and the API-only byte-size wrapper into `rating/validate.py` (243 lines). `rating/__init__.py` is documentation only; old `rating.py`, `schema.py`, duplicate validator and `load_schema` forwarding wrapper are gone. App startup calls the cached `rating_schema` directly, which still builds from the public `Engine.protocol()` through the existing API engine loader. No schema file was introduced.
- One `validate_rating` retains the existing shape/protocol checks, issue model, paths, codes, deduplication, coded-span rules, draft/final goal rules and no-rating behavior. Shape/final issues are computed and logged first, then card JSON size is checked and `too_large` is prepended. This preserves the previous validation order, returned issue order and logged issue count.
- Rule 10: the unchanged 256 KiB limit, `miti-1` version, text/notes limits and echoed-key segment limit now live in API `constants.py`. Schema version is named `RATING_SCHEMA_VERSION` to distinguish it from other API schemas. Rating HTTP models, handler definitions, status codes, stored values and response behavior are unchanged; its imports and constant reference now point to the consolidated owners.
- Tests now live under `tests/rating/`: HTTP cases in `test_routes.py`, validation/schema cases in `test_validate.py`. The package marker prevents pytest module-name collisions with other feature folders. The old assertion comparing two validator entry points was replaced with direct size/issue-order and exact UTF-8 byte-boundary characterization; web-schema acceptance and the existing schema-from-Engine regression remain.

## Test-first characterization

Before changing source, characterized size issue precedence for drafts/finals and the exact encoded-byte boundary alongside the existing rating tests: **78 passed in 10.83s**, `/tmp/task8a-before.log`.

This is a behavior-preserving refactor, so characterization intentionally passes against the previous implementation. The first test draft missed the odd remaining byte in the UTF-8 boundary fixture; correcting the fixture produced the passing baseline. During regrouping, a duplicate helper name caused nine test-only failures (173 other tests passed); the helpers now have distinct names. Whole-suite collection caught same-name test module collisions; the rating test package marker resolves them. No product change was needed for these test-authoring issues.

## Verification

Used local Firestore/Auth emulators started with existing firebase-tools and `api/firebase.json`, project `demo-onolys`; tests set `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`. Inference remains on local fixtures.

Final focused command from the worktree root, with those emulator variables:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/rating api/tests/pipeline/test_first_run.py \
  api/tests/pipeline/test_coded_span_api.py api/tests/test_acceptance_flow.py \
  api/tests/test_combined_integration.py api/tests/test_contracts_cli.py \
  api/tests/test_public_contract.py -n 2 -q --tb=short
```

**182 passed in 79.87s**, `/tmp/task8a-focused-final.log`. Covers rating drafts/finals, final-write conflicts, no-rating flags, coded spans, first-run gating, full acceptance flows, the staging combined PR-preview flow, combined startup and public contracts.

- Final relocated rating suite: `uv run --no-sync --package onolys-api pytest api/tests/rating -q --tb=short` with emulator variables → **78 passed in 9.26s**, `/tmp/task8a-rating-final.log`. Includes the existing Engine.protocol schema regression at its new path.
- Validation-only check: `uv run --no-sync --package onolys-api pytest api/tests/rating/test_validate.py -m 'not firestore' -q --tb=short` → **24 passed, 1 deselected in 0.15s**, `/tmp/task8a-validation.log`.
- `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task8a-ruff-final.log`.
- From api/, `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **3 kept, 0 broken**, 354 files/2169 dependencies, `/tmp/task8a-imports-final.log`.
- `uv run --no-sync --package onolys-api pytest api/tests --collect-only -q` → **2001/2003 tests collected (2 deselected) in 0.80s**, `/tmp/task8a-collection-final.log`.
- Both offline API generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`, same uv prefix) and web `npm run gen:api` succeeded. Direct byte comparison with `git show 51dbd64b:<path>` verifies **23/23 artifacts byte-identical**: OpenAPI, all 20 public schemas and both TypeScript declarations; `/tmp/task8a-artifact-bytes.log`. Generated files have no diff.
- `git diff --check` passes. Searches find no old rating module imports/callers or tracked API rating schema file.

## Limits and handoff

No owner-only blocker or behavior deviation. Task 8a rating work is complete. Voice grouping remains the next Task 8 batch. Full lanes/aggregate coverage, independent whole-sub-project review and shipping remain later gates. TASKS is unchanged for the orchestrator to track the overall task.
