# Code Run — 2026-11-29 03:44 UTC — engine validation assertions

Branch: `refactor/revamp`. Scope: final engine CI regression repair only (fix-only).

## Change

Replace the three surviving `engine.validate(result.output)` assertions in the oneshot-single and oneshot-split pipeline tests with `validate_output(result.output, engine.output_schema())`, matching the canonical validator used in `engine/tests/test_equivalence.py`. One assertion is parametrized over both evaluations, so three call sites caused four failures. The removed convenience method is not restored; validation assertions and all other cases remain intact. Only the two test files change besides this evidence.

## Evidence

- Before, provided full engine run: `/tmp/onolys-09-final-app-bjevimy3/engine.log`: **4 failed, 837 passed, 2 deselected, 13 warnings in 43.23s**. All failures are `AttributeError: 'Engine' object has no attribute 'validate'`.
- Before, targeted reproduction: `LITELLM_LOCAL_MODEL_COST_MAP=True LLM_RECORD=0 uv run --no-sync --package onolys-engine pytest engine/tests/evaluations/oneshot_single/test_pipeline.py engine/tests/evaluations/oneshot_split/test_pipeline.py -m 'not live and not nightly' -q`: **4 failed, 30 passed, 13 warnings in 5.97s** (`/tmp/onolys-engine-validation-targeted.log`).
- After, same two files with the actual CI marker selection `-m 'not live'`: **34 passed, 13 warnings in 5.75s** (`/tmp/onolys-engine-validation-targeted-after.log`).
- After, exact engine CI command and environment: `LITELLM_LOCAL_MODEL_COST_MAP=True LLM_RECORD=0 uv run --no-sync --package onolys-engine pytest engine -m 'not live'`: **841 passed, 2 deselected, 13 warnings in 43.27s** (`/tmp/onolys-engine-validation-full-after.log`). `.github/workflows/ci.yml` uses `not live`; the narrower `not nightly` selection is not part of this lane.
- `uv run --no-sync --package onolys-engine ruff check engine`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **4 contracts kept, 0 broken** (356 files, 2300 dependencies).
- `rg -n 'engine\.validate\(|Engine\.validate\(' engine api --glob '*.py'`: no matches. Both oneshot test folders also contain no `.validate(` calls.
- `git diff --check`: passed. Diff review: two imports and three assertion replacements only. Production code, app/web files, TASKS and handoff files were not edited. No emulators were started.

## Follow-ups

None for this regression. Existing unrelated whitespace concerns remain outside this change.
