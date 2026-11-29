---
status: done
summary: Two-worker emulator execution preserves all 1198 tests and cuts complete local wall time to 167.46/169.31 seconds; hosted R8 proof remains open.
date: 2026-11-29
---
# Task 9 bounded emulator parallelism

Branch `refactor/revamp`; worktree `/root/projects/onolys/onolys/.worktrees/refactor/revamp`; clean starting commit `855385ad8f07480e4555ade7b3ef5c462d8a9825`. Read AGENTS, mission, coding rules, dev-code, 06 PRD/TASKS and the preceding Task 9 timing/race-load artifacts. Scoped implementing worker; parent owns review, tracking and shipping. No TASKS edits or hosted completion claim.

## Isolation prerequisite and test-first evidence

Previously, `auth_emulator` deleted every account in shared `demo-onolys` on setup and teardown, recreated `u1/u2/u3`, and deleted the shared Admin app. A real-emulator overlap probe reproduced the defect before edits: initialize fixture A, sign in its unverified account, set that account verified through Admin, initialize fixture B, then read A's account. **Expected True, actual False; 1 failed in 0.77 s.** B had replaced A's account. This made parallel Auth/email tests unsafe independently of Firestore isolation.

The fixture now creates three accounts with a fresh UUID in each UID/email, preserving unverified, verified and disabled account states. It deletes only accounts it successfully created, including partial setup cleanup. The project-wide DELETE and shared Admin-app deletion are gone. Fixture UID/email accessors make every mutable lookup explicit; tokens still come from official password sign-in. OOB reads filter the emulator's returned codes to the fixture's three owned addresses. Auth, dependency, link, route, delivery and service tests use the owned values; account-status transitions, real verification/password-reset code redemption, wrong-project/path-unsafe identity, privacy, unknown/disabled-account suppression and sanitized failure assertions remain.

Ordinary `emulator_token(uid)` keeps its supplied UID, deterministic hash email, password, verified default and exact loopback restriction. If two workers both observe a missing UID, creation catches only Firebase Admin's `UidAlreadyExistsError` or `EmailAlreadyExistsError`, then re-reads that exact UID before the unchanged password sign-in. No retry, custom token verifier, broad exception suppression, credentials or product branch was added. These errors are the installed official SDK's exported duplicate-account types. Firestore retains a fresh project per test and `AnonymousCredentials`; Auth retains the emulator environment switch and demo project.

After edits, temporary real-emulator probes and the existing Auth/email tests ran together with **`-n 2 --dist worksteal`: 90 passed in 5.46 s**. The overlap probe verifies distinct UIDs/emails, preserves A's status while B exists, creates/reset-checks OOB codes for both, asserts each fixture sees only its own addresses, tears down A and checks B and an ordinary signed-in account still work. The second probe uses two real threads and a barrier after each initial `get_user` raises `UserNotFoundError`, forcing duplicate creation; both password sign-ins return tokens for the same exact UID. No fake SDK response/backend is used. Verbose output proves Auth/email tests were scheduled across both workers. Probe source is retained at `/tmp/onolys-task9-parallel-855385ad/test_parallel_isolation_probe.py`; probes were removed from collection before full measurements so counts and CI selection remain unchanged.

## Exact CI-lane measurements

Environment: Python 3.12.3, pytest 9.2.0, pytest-xdist **3.8.0 pinned by unchanged `uv.lock`**, pytest-cov 7.1.0, coverage 7.17.3, Node 22.23.4, Java 21, Firebase CLI 15.37.0, Firestore emulator 1.22.0. Reused synced dependencies; no competing test run during either emulator measurement. One local Firebase pair per invocation, no extra project/shard/plugin/worker type or CI job. Each full measurement includes Firebase startup and teardown, not only pytest.

Logs, coverage and `/usr/bin/time` records live under `/tmp/onolys-task9-parallel-855385ad/`: `before-isolation.log`, `after-auth.log`, `emulator{,-repeat}.{log,time,cov}`, `unit.{log,time,cov}`, `combined.cov`, `coverage.json`. Both fresh emulator subprocesses ran this exact command (the second changes only output paths to `emulator-repeat.*`):

```bash
env PATH=/root/.nvm/versions/node/v22.23.4/bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
  COVERAGE_CORE=sysmon \
  COVERAGE_FILE=/tmp/onolys-task9-parallel-855385ad/emulator.cov \
  /usr/bin/time -f 'wall=%e user=%U sys=%S maxrss_kb=%M exit=%x' \
  -o /tmp/onolys-task9-parallel-855385ad/emulator.time \
  /tmp/fbt/node_modules/.bin/firebase emulators:exec \
  --config api/firebase.json --only firestore,auth --project demo-onolys \
  'uv run --no-sync --package onolys-api pytest api -m "firestore and not live and not nightly" -n 2 --dist worksteal --durations=25 --cov=api/src --cov-report='

env COVERAGE_CORE=sysmon \
  COVERAGE_FILE=/tmp/onolys-task9-parallel-855385ad/unit.cov \
  /usr/bin/time -f 'wall=%e user=%U sys=%S maxrss_kb=%M exit=%x' \
  -o /tmp/onolys-task9-parallel-855385ad/unit.time \
  uv run --no-sync --package onolys-api pytest api \
  -m 'not live and not firestore and not nightly' \
  -n 2 --durations=25 --cov=api/src --cov-report=
```

| Local job equivalent | Result/status | Pytest | Complete wall | User / sys | Max RSS KiB |
|---|---|---:|---:|---:|---:|
| Prior serial emulator at `855385ad` (preceding artifact) | PASS: 1198, 62 warnings | 338.22 s | 346.35 s | 303.87 / 42.53 s | 528308 |
| Emulator, two-worker worksteal | PASS: 1198, 62 warnings; exit 0 | 160.54 s | **167.46 s** | 260.23 / 33.81 s | 542536 |
| Fresh emulator repeat, same selector | PASS: 1198, 62 warnings; exit 0 | 162.64 s | **169.31 s** | 263.72 / 34.40 s | 513964 |
| Unit, unchanged selector | PASS: 818; exit 0 | 13.23 s | **15.52 s** | 21.73 / 1.79 s | 324312 |

The two complete emulator invocations are 178.89/177.04 seconds (51.65%/51.11%) faster than the preceding serial result, and leave 132.54/130.69 seconds below five minutes locally. Both are below the requested informative 260-second margin. These are distinct local runs, not hosted job timings. The repeat specifically checks the prior workflow's contention warning: neither run has a failed/retried test, transaction-lock timeout, Auth interference, app fixture error or subprocess-port collision. No guarantee of zero future flakes follows from two passes. Combined integration and ephemeral-port websocket/subprocess coverage run in the full lane. All 2016 selected tests remain in the same two top-level jobs; no marker or exclusion changed.

## Workflow and validation

The workflow diff changes only its old serial-emulator comment and adds **`-n 2 --dist worksteal`** to the existing emulator pytest command. The replacement comment describes bounded pressure, per-test Firestore projects and owned mutable Auth accounts. Test counts, coverage flags/upload names, required-job graph and runner layout stay unchanged. The existing unit command already uses two workers.

Combined fresh unit + first emulator coverage using the existing pinned tool and contract:

```bash
env COVERAGE_FILE=/tmp/onolys-task9-parallel-855385ad/combined.cov \
  uvx --from coverage==7.17.3 coverage combine --keep \
  /tmp/onolys-task9-parallel-855385ad/unit.cov \
  /tmp/onolys-task9-parallel-855385ad/emulator.cov
env COVERAGE_FILE=/tmp/onolys-task9-parallel-855385ad/combined.cov \
  uvx --from coverage==7.17.3 coverage report --fail-under=94
```

**6775/6992 covered statements, 217 missing, 96.89645308924486%; PASS**, identical to the serial baseline. JSON written with `coverage json` confirms the exact percentage. `uv run --no-sync --package onolys-api ruff check api`: **All checks passed**. `actionlint .github/workflows/ci.yml` and `git diff --check`: **PASS**. `git diff --exit-code 855385ad -- api/src api/openapi.json docs/contracts/public web/src/api uv.lock api/pyproject.toml`: **PASS**, preserving product behavior, generated schemas and dependencies without regeneration changes. Temporary probe collection removed; pre-existing ignored `firestore-debug.log` restored. Both Firebase pairs shut down normally.

Task 9/R8 global tracking remains open for a fresh hosted run of `api-unit`, `api-emulator`, combined coverage and `required`, including setup/upload and critical-path timing. No hosted job status, PR, push, deploy, cloud/provider invocation, branch/worktree creation or tag is claimed by this worker. Parent owns independent review and any authorized push.
