# Task 2 aggregate gate — 2026-11-28

Branch: `refactor/revamp`; continued in the existing linked worktree from `4d29504e`. `git pull --ff-only` reported already up to date. Task 2 is complete across `c53842d3` (Firestore fixtures), `a0914817` (local blobs/queue/rate store), `0b8b737a` (fixture providers through the real Engine), and `4d29504e` (Auth emulator/recording sender). Their individual artifacts retain change and regression evidence. Generator correction: `d98c4ad6`.

## Local CI selectors and coverage

Read AGENTS, mission, coding rules, 06 PRD/TASKS and Task 2a–d evidence. `uv sync --frozen --package onolys-api` succeeded. Environment: Python 3.12.3, coverage 7.17.3, Node 22.23.4, Java 21.0.13.1, Firebase CLI 15.37.0 at `/tmp/fbt/node_modules/.bin/firebase`, Firestore emulator 1.22.0, installed local ffmpeg. Commands use the exact selectors, worker count and coverage flags in `.github/workflows/ci.yml`; coverage/log paths were isolated under `/tmp/onolys-t2-gate-4d29504e/`.

| Code | Local lane | Result | Pytest duration | Invocation wall time |
|---|---|---|---:|---:|
| `4d29504e` | unit, xdist 2, coverage | 864 passed | 13.00 s | 15.42 s |
| `4d29504e` | serial Firestore + Auth, coverage | 1151 passed, 867 deselected | 258.51 s | 265.83 s |
| `d98c4ad6` final | unit, xdist 2, coverage | **868 passed** | **13.32 s** | **15.59 s** |
| `d98c4ad6` final | serial Firestore + Auth, coverage | **1147 passed, 871 deselected** | **258.86 s** | **265.94 s** |

All exited 0. The final disjoint lanes execute 2015 of 2018 collected cases. The four generator tests move from emulator to unit after removing their unnecessary fixture dependency; coverage and both lanes were rerun at final code. Emulator warnings: 62 existing WebSockets/Uvicorn deprecations. These are local timings, not hosted-job durations. The complete final emulator invocation leaves 34.06 s below five minutes before CI setup/upload costs; hosted job budget remains to verify.

```bash
# Each invocation wrapped in /usr/bin/time; stdout/stderr and timing recorded separately.
COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/onolys-t2-gate-4d29504e/unit-final.cov \
  uv run --no-sync --package onolys-api pytest api \
  -m 'not live and not flaky and not firestore and not nightly' \
  -n 2 --durations=25 --cov=api/src --cov-report=

COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/onolys-t2-gate-4d29504e/emulator-final.cov \
  /tmp/fbt/node_modules/.bin/firebase emulators:exec \
  --config api/firebase.json --only firestore,auth --project demo-onolys \
  'uv run --no-sync --package onolys-api pytest api -m "firestore and not live and not flaky and not nightly" --durations=25 --cov=api/src --cov-report='
```

Coverage 7.17.3 combined the final two files: **6695 / 6930 statements covered, 235 missing, 96.6089466% (97% displayed)**. `coverage report --fail-under=94` exited 0. The initial pre-correction combine was 96.561687% (6922 statements, 238 missing). No live provider tests were selected. Firestore used isolated local demo projects; Auth used local `demo-onolys`. Emulator processes stopped normally. Own temporary coverage/emulator output was cleaned up, preserving/restoring the pre-existing ignored Firestore debug log.

## Generator regression found and fixed

The exact CI OpenAPI command with emulator/cloud environment absent failed after Task 2a removed the fake repository fallback: schema generation constructed the default Firestore client and raised `OSError: Project was not passed and could not be determined from the environment`. Prior batch generation evidence supplied the local emulator host, masking this standalone tool regression.

Correction `d98c4ad6` injects the existing real `FirestoreRepo`, an official Firestore `Client(project="demo-onolys", credentials=AnonymousCredentials())`, and `LocalBlobStore` only into schema generation. Schema inspection performs no repository RPC or blob operation. The client is closed in `finally`; application factories and runtime behavior are unchanged. No fake repository or emulator dependency is added to the unit lane.

Removed `firestore_client` from the four existing generator tests. Before the fix, running those tests with emulator/project/credential variables absent reproduced **4 failed in 0.40 s** with the missing-project exception. After the fix: **4 passed in 1.48 s**. The exact in-place CI commands then succeeded with `FIRESTORE_EMULATOR_HOST`, `FIREBASE_AUTH_EMULATOR_HOST`, `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_CLOUD_PROJECT`, `GCLOUD_PROJECT`, and `GCP_PROJECT` unset:

```bash
uv run --no-sync --package onolys-api python -m onolys_api.openapi
uv run --no-sync --package onolys-api python -m onolys_api.contracts
git diff --exit-code api/openapi.json docs/contracts/public
```

## Acceptance and static checks

- `git grep -nE 'FakeRepo|FakeBlobStore|FakeEvaluation|FakeStt|FakeVoice|FakeEmailSender|FakeAuthLinks|MemoryRateStore' -- api`: no hits (exit 1).
- `api/tests/test_acceptance_flow.py::test_combined_staging_auto_runs_stub_flow_to_report` passed in both emulator lanes. Its staging/combined/stub configuration reaches `report_ready` automatically, wraps the actual `Engine.run`, asserts `RealEvaluation`, and inspects the actual `FixtureClient` receiving code, globals and tips requests. No manual draining or live inference.
- `uv run --no-sync --package onolys-api ruff check api` passed, including after correction. From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml` kept its 1 boundary contract (final: 348 files, 2055 dependencies). `actionlint .github/workflows/ci.yml .github/workflows/nightly.yml` and `git diff --check` passed.
- OpenAPI regeneration is byte-identical; public schema regeneration/check passes. `git diff 9267a759 --exit-code -- api/openapi.json docs/contracts/public web/src/api/schema.d.ts` is empty. Independently hashed all **22 working contract files** against the T0 `git ls-tree` blob IDs: every ID remains exact.

## Next and remaining gates

Next is **06 Task 3**: constants/data layer/vendor retry/pydantic-settings, including explicit vendor-only retry proof. Request-auth replacement and email-rate removal remain Task 4. Sub-project review and the full shipping gate follow later tasks. No PR, deployment, tag or main-branch change.

GitHub CI evidence remains historical: [main run 46090306764](https://github.com/Onolys/onolys/actions/runs/46090306764), recorded in T0 (unit 69 s, emulator 113 s whole jobs). CI triggers on PR/main/workflow-call, so the authorized feature-branch push starts no fresh run. Fresh hosted CI, complete job budgets, image/rules/nightly/live checks and later sub-project review are not claimed by this checkpoint.
