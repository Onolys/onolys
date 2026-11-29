# Task 3a — Typed settings and the default Firestore database

Continued the existing `refactor/revamp` worktree from `ac6d840f`; `git pull --ff-only` reported already up to date. Read AGENTS, mission, coding rules, and the 06 PRD/Task 3. This is the settings/constants portion only; Task 3 stays incomplete until the data layer and vendor retry work land. No TASKS, infra, web, Docker, PR, push, deployment or cloud resource changes.

## Changes and decisions

- `Settings` uses `pydantic_settings.BaseSettings`, declared as an explicit API dependency. Pydantic parses env values and validates scalar types. `NoDecode` plus a field validator preserves comma-separated CORS/extra presets; validation aliases retain `ENABLED_EXTRA_PRESETS` and `K_REVISION`. Boolean whitespace and empty flags keep their previous meaning while the library handles boolean parsing.
- Kept the existing distinction between partial explicit constructor settings and runtime deployment validation. The no-argument `from_env()` factory checks required ENV, computes only the five environment-dependent defaults, and runs the existing deployment/business guards after library parsing. There is no mapping parser or per-field env construction. Tests now isolate the real environment source with `patch.dict(..., clear=True)` and copy settings with `model_copy(update=...)`.
- Deleted the API's database-selection setting. `make_firestore_client` supplies the project and leaves database selection to the SDK default. Preview still requires staging + combined + stub, with deployed identity/storage/voice dependencies; its named-database condition is removed. Production logging, voice/admin settings, app-origin validation and the local fake-auth path remain.
- API `constants.py` owns active configuration constants and `MAX_SESSION_RETRIES`. `CONFIG_ROOT` is the installed API package root shared by STT and voice packaged-default loaders. Explicit paths, ROUTES_FILE sibling config, VOICE_PROVIDERS_FILE, and engine public preset resolution keep their existing precedence. Engine preset defaults are Python constants rather than an API config file. No Docker path assumption was added.
- Removed redundant scalar-parser/default-matrix tests while retaining cloud, preview, app-origin and dependency guards. Retry-cap tests now patch the actual constants seam.

## Verification

Test first: changed the SDK-client tests to expect project selection with no `database` keyword, then ran `uv run --no-sync --package onolys-api pytest api/tests/test_firestore_client.py -q`: **2 failed, 2 passed in 0.19s**, both failures from the old explicit database keyword.

Final exact CI unit lane (same marker expression, xdist count, coverage flags and sysmon core):

```bash
COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/onolys-t3a-unit.cov \
  uv run --no-sync --package onolys-api pytest api \
  -m 'not live and not flaky and not firestore and not nightly' \
  -n 2 --durations=25 --cov=api/src --cov-report=
```

**855 passed in 12.98s** (exit 0). Output: `/tmp/onolys-t3a-unit-final.log`.

Focused serial emulator command used `/tmp/fbt/node_modules/.bin/firebase emulators:exec --config api/firebase.json --only firestore,auth --project demo-onolys` with this inner command:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/test_config.py api/tests/test_factory.py api/tests/test_auth.py \
  api/tests/test_auth_email_routes.py api/tests/test_worker.py \
  api/tests/test_acceptance_flow.py api/tests/test_combined_integration.py \
  api/tests/test_healthz_cors.py api/tests/test_interview_audio_check.py \
  api/tests/test_interview_link.py api/tests/test_interviews.py \
  api/tests/test_internal_docs.py api/tests/test_real_flow.py \
  api/tests/test_run_artifacts.py api/tests/test_sessions.py api/tests/test_run.py \
  api/tests/test_transcript_upload.py api/tests/test_validate.py \
  api/tests/test_failure_kind.py api/tests/test_retry.py api/tests/test_sweep.py \
  -m 'firestore and not live and not flaky and not nightly' -q --durations=15
```

**362 passed, 169 deselected in 92.74s (0:01:32)**; script exit 0 and emulators stopped normally. Includes actual staging combined stub flow to `report_ready`, runtime preview boot, the subprocess combined app, auth guards, worker settings, and modified copy/retry seams. Output: `/tmp/onolys-t3a-emulator.log`.

Additional focused config/factory/SDK/STT/voice/preset check: **160 passed, 5 deselected in 0.87s**. Final boolean normalization check: **95 passed, 5 deselected in 0.32s**. Final unit lane includes that correction.

- `uv sync --frozen --package onolys-api`: exit 0, 114 packages checked.
- `uv run --no-sync --package onolys-api ruff check api`: `All checks passed!`.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: 351 files, 2062 dependencies; **1 kept, 0 broken**.
- Both exact CI generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`) succeeded. `git diff 9267a759 --exit-code -- api/openapi.json docs/contracts/public web/src/api/schema.d.ts` is empty. Independently checked **all 22 working contract blob IDs**, exact against T0 `9267a759`.
- `rg 'FIRESTORE_DATABASE|firestore_database' api`: no hits. `git diff --check`: exit 0.

No blockers. Staging provisioning and stale infra/web env references stay with 09. No full emulator/coverage aggregate, image build or hosted CI is claimed by this focused checkpoint. Parent orchestrator owns later Task 3 work and sub-project review.
