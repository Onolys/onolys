# Code run — 2026-11-28 — 06 Task 7c pipeline evaluation execution

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `11e34b01`; `git pull --ff-only` reported already up to date.
Implementation/evidence commit: `06-api-by-feature: Task 7c — Run evaluations through the pipeline feature`.

Read AGENTS, mission, coding rules, dev-code, 06 PRD R1/R2b and Task 7, and 04/05 public-engine/schema handoffs. This is the delegated execution/presets boundary batch. No branch/worktree creation, PR, push, deployment, sub-agent, live provider call or TASKS edit.

## Changes

- Moved `jobs/run.py` to `pipeline/run.py` and `presets.py` to `pipeline/presets.py` with `git mv`, then repointed every source/test caller. Moved RealEvaluation, cached MITI loading and pre-reservation input checking into `pipeline/engine.py`. Shared evaluation name is in the package constants module.
- Both real and stub execution still build the same typed RunRequest and RunOptions and invoke Engine.run. Real mode's injected FixtureClient and preview mode's fixture client travel through the same engine. RealEvaluation's AST is identical to the starting implementation apart from removing `validates_output`.
- The run handler calls evaluation.run directly. Removed `adapters/validated.py`, `engines.py`, `coded_span.py`, every `validates_output` declaration and the temporary Engine.validate method. Removed its exact stale public-surface sentence from engine/README.md; other existing documentation remains unchanged.
- Removed the API's local report stand-in after inventory found only engine-test consumers, with no runtime consumer. Engine golden/equivalence/report-model tests now use the canonical output schema and actual bounded engine validator. Existing malformed-shape and evidence-substring checks remain. API fixture/report checks already read the canonical engine report schema.
- Deleted the API test that mutated an already-returned adapter report solely to exercise the duplicate validator, and the Engine.validate-only test. The real-flow failure case now changes Engine.output_schema through its public seam so the real validator rejects the real fixture report. It checks OutputInvalid mapping, a single attempt, nonempty sanitized issues, recorded usage, no report/artifacts, released active slot, zero charged units and no PHI in returned/stored/logged details. Error-classification cases instantiate OutputInvalid directly without any test report implementation or validator copy.
- Mirrored evaluation/run/preset/span tests under `tests/pipeline/`; updated fixture imports, moved-file repository-root lookup and mutation selection. Existing test spies still delegate to production evaluation; none implements a fake report engine.
- Added pipeline to both existing tasks/transcription import-linter prohibitions. Canonical stub transcript/LLM fixture data uses public Engine.load plus shared constants directly, with no pipeline dependency. Task handlers remain injected by composition.

## Test-first and corrections

Added a two-mode typed request/options test importing the intended pipeline helper before creating it. The focused command failed as expected: **2 failed, 15 deselected**, both `ModuleNotFoundError: No module named 'onolys_api.pipeline'`. Both modes pass after implementation; real mode uses an injected FixtureClient, never a live provider.

Initial migration checks caught the moved preset test's old parent-directory lookup and an intermediate synthetic validation-issue test adaptation. Corrected the path and replaced the issue fabrication with actual Engine.run output validation through the public output-schema seam. Restarted the focused API gate after those corrections. Initial interrupted output is `/tmp/task7c-api-focused.log`; final output is `/tmp/task7c-api-focused-final.log`.

## Verification

Started the actual local Firestore and Auth emulators via cached firebase-tools, using `api/firebase.json`, project `demo-onolys`, hosts `127.0.0.1:8080` and `127.0.0.1:9099`.

Focused API gate from `api/`, with both emulator env vars set:

```bash
uv run --no-sync --package onolys-api pytest tests/pipeline \
  tests/test_first_run.py tests/test_start_run.py tests/test_retry.py \
  tests/test_acceptance_flow.py tests/tasks/test_errors.py \
  tests/sessions/test_alive.py tests/sessions/test_deletion.py \
  tests/test_logging.py -n 2 -q
```

**511 passed in 113.70s (0:01:53)**, `/tmp/task7c-api-focused-final.log`. Covers preview stub HTTP/artifact delivery, real FixtureClient flow, typed inputs, progress/deadline, pinned role/span/goal inputs, retries, charging/refunds, publication/cancellation/deletion, failure mapping and metrics.

Additional focused seam and rating gate from `api/`:

```bash
uv run --no-sync --package onolys-api pytest \
  tests/pipeline/test_real_flow.py::test_real_invalid_lean_result_fails_once_with_safe_detail \
  tests/pipeline/test_real_evaluation.py tests/pipeline/test_adapters.py \
  tests/test_rating.py tests/test_validate_rating.py -q
```

**114 passed in 11.22s**, `/tmp/task7c-final-seams.log`. Includes the final explicit zero active/charged-unit assertions and shared evaluation constant.

Engine gate from `engine/`:

```bash
uv run --no-sync --package onolys-engine pytest tests/test_engine.py \
  tests/test_golden.py tests/test_equivalence.py tests/models/test_report.py \
  tests/test_validate.py tests/test_check_input.py -q
```

**94 passed in 4.96s**. Existing exact requests, warm-up ordering, masked report/aggregate goldens, report shape, transcript evidence and bounded validation tests pass.

Other checks:

- `uv run --no-sync --package onolys-api ruff check api engine`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **3 kept, 0 broken**, 353 files and 2157 dependencies.
- Temporarily introduced a direct pipeline import into both tasks and transcription, then restored the exact originals in `finally`: **1 kept, 2 broken**, exit 1, proving both new prohibitions enforce the boundary. `/tmp/task7c-negative-lint.log`.
- Whole API collection only: **1977/1979 tests collected (2 deselected) in 1.03s**, `/tmp/task7c-collect.log`.
- Offline `python -m onolys_api.openapi`, `python -m onolys_api.contracts` (same uv prefix), and `npm run gen:api` from `web/` succeeded. All **23/23 generated artifacts match 11e34b01 byte-for-byte**: OpenAPI, 20 public schemas and both TypeScript declarations, including report.d.ts. No generated file changed.
- No Engine.validate/validates_output/evaluate_validated/report.local references remain in api/ or engine/. No legacy module imports remain in source/tests/tools. `git diff --check` passes.

## Layout deviation and handoff

Added the small cohesive `pipeline/engine.py` helper (104 lines), keeping run task lifecycle/storage/progress code in run.py (279 lines) and presets.py (99 lines). Folding engine wiring into the run task would exceed the approximate 300-line guidance and mix engine request construction with persistence. The helper owns only loading, input checks and execution wiring; there is no new engine implementation.

Task 7d still owns first-run/start/retry transaction and HTTP use-case moves. Task 7e still owns the app mode table. The existing adapters base/composition and RealVoice stay for their later ownership batches. Full shipping/aggregate coverage, hosted CI timing, sub-project review and final TASKS bookkeeping belong to the orchestrator/later gates; this batch does not claim them. No remaining blocker for Task 7c.
