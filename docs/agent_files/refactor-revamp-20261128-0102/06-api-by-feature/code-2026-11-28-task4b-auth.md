# Code run — 2026-11-28 — 06 Task 4b: supported identity verification

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting commit: `a1bb1528`. `git pull --ff-only`: already up to date.

## Completed

Read AGENTS, mission, coding rules, 06 PRD R5b/Task 4 and decision D-A. Followed the dev-code task-agent workflow within the explicitly narrowed Task 4b scope. No TASKS edits, new branch/worktree, push, PR, deploy, dependency installation or sub-agents.

- Replaced custom Firebase/Google JWT implementations and cert caches with `auth/verify.py`: Firebase Admin `verify_id_token` receives an explicitly scoped Admin app and existing 10-second skew; Google `verify_oauth2_token` receives the configured worker audience and same skew.
- Shared project-scoped Admin app initialization with Firebase auth links. No emulator-specific verification branch: the vendor's `FIREBASE_AUTH_EMULATOR_HOST` switch is exclusively a test/local setting.
- Preserved strict `email_verified is True`, token-only unverified-email recovery, UID path safety, locked verified worker invoker email/audience, API-key behavior and task-mode guards. Public errors remain `unauthenticated`, `email_unverified` or generic `upstream_unavailable`; SDK/token details are not returned.
- Removed `AUTH_MODE`, runtime test-bearer handling and obsolete custom signature/certificate-cache tests. Authenticated HTTP/voice helpers create the requested actual UID with the official Admin SDK and sign in via local Auth emulator REST. No manually signed Firebase JWTs or fake verifier. Google worker tests stub only Google's verification call, which has no official emulator.
- Corrected active local startup to start/use both emulators and obtain an official emulator token for the existing quickstart. Kept broader Task 9 script restructuring separate. `.env.example` no longer advertises fake auth.
- Fixed the inherited Task 4a release-error unit-test seam to patch the moved `usage.charge` ownership/transaction boundary. Its stale repository-only patch allowed an unintended anonymous Firestore request for `demo-error-mapping` in the first unit attempt; the corrected test performs no RPC. Production usage code is unchanged.
- Replaced one voice-test fixed 100ms disconnect delay with a bounded wait for persistence around real emulator writes.

Email rate limiting is unchanged. Auth-key transaction/file consolidation, email consolidation/rate removal, remaining deploy-environment cleanup (09), final leaf enforcement, full lanes/aggregate coverage and sub-project review remain later work.

Official references consulted:

- https://firebase.google.com/docs/auth/admin/verify-id-tokens
- https://firebase.google.com/docs/emulator-suite/connect_auth
- https://googleapis.dev/python/google-auth/latest/reference/google.oauth2.id_token.html

## Verification

Test-first: collecting the new `api/tests/auth/test_verify.py` failed with `ModuleNotFoundError: onolys_api.auth.verify` before implementation. Log: `/tmp/task4b-red.log`.

Local emulators: `/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json --only firestore,auth --project demo-onolys`.

Focused auth/email/task/voice/preview selection:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 \
uv run --no-sync --package onolys-api pytest api/tests/auth api/tests/test_auth.py \
  api/tests/test_auth_emulator.py api/tests/test_auth_email_dependency.py \
  api/tests/test_auth_email_routes.py api/tests/test_auth_links.py api/tests/test_worker.py \
  api/tests/test_voice_relay.py api/tests/test_voice_relay_gaps.py api/tests/test_voice_clock.py \
  api/tests/test_config.py api/tests/test_combined_integration.py api/tests/test_acceptance_flow.py \
  -q --tb=short
```

**243 passed in 30.38s**. Log: `/tmp/task4b-targeted2.log`.

Expanded changed-test/imported-header-consumer selection (paths expanded from the working diff before committing):

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 \
uv run --no-sync --package onolys-api pytest api/tests/auth \
  $(git diff --name-only --diff-filter=AM -- 'api/tests/test_*.py' \
    'api/tests/usage/test_*.py' 'api/tests/repo/test_*.py') \
  -m 'not live and not flaky and not nightly' \
  -k 'not concurrent and not parallel and not contention and not race' -q --tb=short
```

**916 passed, 31 deselected in 179.32s**. Log: `/tmp/task4b-impacted2.log`. An earlier unfiltered expansion was intentionally interrupted after **310 passed in 126.93s** in existing threaded contention/race coverage. No failure was observed; no concurrency/race test was removed or weakened. No full contention-suite outcome is claimed.

After the last verification cases and authenticated subprocess assertion:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 \
uv run --no-sync --package onolys-api pytest api/tests/auth/test_verify.py \
  api/tests/test_combined_integration.py -q --tb=short
```

**15 passed in 2.06s**: real emulator tokens, unverified recovery, wrong-project and slash-UID rejection, worker SDK delegation/identity/error guards, and an authenticated subprocess combined-server request. Log: `/tmp/task4b-final-auth-combined.log`.

Exact CI unit selection/xdist/coverage options, without emulator environment variables:

```bash
COVERAGE_FILE=/tmp/task4b-unit.cov uv run --no-sync --package onolys-api pytest api \
  -m 'not live and not flaky and not firestore and not nightly' \
  -n 2 --durations=25 --cov=api/src --cov-report=
```

**800 passed in 24.58s**. Log: `/tmp/task4b-unit-exact.log`.

Collection-only: **800 unit + 1,176 emulator + 1 nightly + 2 live = 1,979**. Unit/emulator selections disjoint; no collection errors. Logs: `/tmp/task4b-collect-{unit,emulator,nightly}-final.log`.

Stopped test emulators and verified free ports before fresh combined startup:

```bash
PATH=/tmp/fbt/node_modules/.bin:$PATH GCP_PROJECT=demo-onolys PORT=18761 UV_NO_SYNC=1 \
  api/scripts/dev.sh --quickstart
```

**Exit 0**: started both absent emulators, signed in via Auth emulator, completed upload/report flow and emitted a version-1 report with populated scorecard. All three owned listening ports closed on cleanup. Log: `/tmp/task4b-dev-quickstart.log`.

Other checks:

- `ruff check api`: **All checks passed**.
- From `api/`, `lint-imports pyproject.toml`: **1 kept, 0 broken**, 356 files / 2,098 dependencies.
- `bash -n api/scripts/dev.sh` and `git diff --check`: pass.
- Both offline generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`) succeeded. Exact diff against T0 `9267a759` is empty for `api/openapi.json`, `docs/contracts/public` and `web/src/api/schema.d.ts`; all **22** working contract-file Git blobs independently match T0.
- No `AUTH_MODE`, `auth_mode`, `IdTokenVerifier`, `OidcVerifier`, custom JWT decoder or cert cache remains in active API code/tests. Remaining `test:` text is ordinary prose/unrelated hostnames, not bearer credentials.

## Remaining work

No Task 4b blocker. No full-suite, hosted-CI timing, aggregate coverage threshold, deployment or shipping claim. Task 4 completion and sub-project review remain with the orchestrator.
