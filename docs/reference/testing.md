# Testing

How to write tests in every package, and where they run. One convention for all. Tests run in CI, not locally ([infra rules](../rules/infra-rules.md), rule 2): push the branch, let CI run the suites, read the results.

**Audience:** contributors.

Package paths below use `onolys/engine/`; the other Python package (`api`) follows the same layout.

## Markers (Python, pytest)

| Marker | Meaning | Runs by default | In PR CI |
|---|---|---|---|
| `unit` | No network, no emulator | yes | yes |
| `integration` | Fakes, in-process; Firestore emulator allowed | yes | yes |
| `live` | Real LLM/STT; needs keys | no | never (nightly or manual) |

Every package's `pyproject.toml` carries this block. Copy it when you create a package:

```toml
[tool.pytest.ini_options]
addopts = "-m 'not live'"
markers = [
  "unit: no network, no emulator",
  "integration: fakes, in-process; Firestore emulator allowed",
  "live: real LLM/STT, needs keys; excluded by default, never in PR CI",
]
```

Mark new tests with `@pytest.mark.unit`, `@pytest.mark.integration` or `@pytest.mark.live`. Unmarked tests still run; mark new ones.

Select with `-m`. `-m` on the command line overrides the default `addopts` value, so `-m live` runs only live tests.

## Fixtures

- Shared: the fake and fixture clients in `onolys/engine/src/onolys_engine/` (LLM fixture clients) and the api's `FakeRepo`.
- Package-local: `tests/conftest.py`.
- Synthetic data only. No real audio or PHI in the repo.

## Where tests run

CI (`.github/workflows/ci.yml`) runs every suite: `engine` (ruff + pytest, `-m "not live"`), `api-unit` (no emulator), `api-emulator` (Firestore and Auth emulators), `api-rules`, `api-coverage` (combined coverage gate), `web` (typecheck, lint, vitest with the Auth emulator, build) and `web-e2e` (Playwright, `onolys/web/tests/e2e`). Each job stays under 5 minutes. Nightly adds longer runs (`.github/workflows/nightly.yml`).

Locally, run only fast static checks:

```bash
uv run --package onolys-engine ruff check onolys/engine
(cd onolys/web && npm run typecheck && npm run lint)
```

`live` tests need real provider keys, so CI never runs them. Run them only as a deliberate manual check: `uv run --package onolys-engine pytest onolys/engine -m live -s`.

Web uses vitest, Testing Library and MSW; browser e2e is Playwright.

### Flaky tests

The route focus regression runs in the ordinary blocking suite (`routes.focus.test.tsx`), without retries. It navigates through a same-tab SPA link and waits for the focus effect. CI does not silently ignore failed tests.

Python API contention tests use `@pytest.mark.flaky` or `FLAKY_FIRESTORE_TESTS` in `onolys/api/tests/conftest.py`. They run serially with the emulator on exact main candidates and nightly, and failures fail the workflow. PR CI retains the complete ordinary unit/emulator suite and the combined 94% API coverage gate; only contention/nightly/live selections are excluded.

### CI tiers

Quick change classification and guard validation run in parallel. PR browser coverage selects nine existing Chromium cases, including production CSP and the native evidence dialog. Runtime image checks and the complete Chromium suite run for every main candidate and through the reusable CI workflow nightly. The live Gemini provider check was removed from Nightly; run it manually with `api/tests/test_live_real_mode.py -m live`. Nightly adds isolated Python 3.13/3.14 emulator runners, Firefox/WebKit, a fixed-seed 5,000-example auth campaign (three-minute cap), and auth redirect mutation testing (eight-minute cap). Nightly matrix failures remain visible; no provider credentials enter PR checks.

The `required` job rejects missing, failed or unexpectedly skipped checks. For PRs it reads GitHub job timestamps, measuring from the first running job through the aggregate's own API request, with ten seconds reserved for completion. It fails above a 300-second execution budget (270-second target). Initial runner queue time is excluded; gaps between running jobs count. This is a budget check, not a guarantee of runner availability or a new hosted timing measurement. Main runs require every package flag and every full candidate check; staging still consumes only successful same-repository push CI on the exact main SHA.

## Firestore emulator

Used by `api` emulator-backed tests (the `firestore` marker) and the Firestore rules tests. Unit tests use `FakeRepo` instead. CI starts the emulators with `firebase emulators:exec` in the `api-emulator`, `api-rules` and `web` jobs (see `.github/workflows/ci.yml`); do not run those suites locally. To run the app against the emulator by hand, see [local-setup.md](../testing/local-setup.md#main-app-web--api).

## Coverage (report only)

Python uses `pytest-cov` (a dev dependency); the api combined coverage gate is enforced by the `api-coverage` CI job. Web coverage comes from `@vitest/coverage-v8`, run by the `web` CI job (`WEB_TEST_COVERAGE=1`). Read both from the CI run summary.

## Add a package to CI

1. Create the package with the marker block above and `pytest`, `pytest-cov`, `ruff` in its dev group. Commit its lockfile.
2. Add a job to `.github/workflows/ci.yml`, modeled on the `engine` job: `uv sync --frozen --package <name>` from the repo root, `ruff check`, `pytest -q` (live is excluded by the default `addopts`). Web packages follow the `web` job (`npm ci`, `npm run typecheck`, `npm test`).
3. Keep the job skipped while the package directory is absent, so main stays green.
4. Never run `live` tests in PR CI.

## CI behaviour record

Evidence for the foundation CI guarantees. Observed from real PR runs (`gh run view -R Onolys/onolys`, PR #35, branch `feat/miti-platform`), not scratch PRs. Recorded 2026-11-20.

| Scenario | Result | Evidence |
|---|---|---|
| A failing check in one package fails only its job | Pass | Run 44817430417 (sha 35fa3b0): one engine package failed at `ruff check` (its pytest step skipped); every other job succeeded. Run 44809066444 (746a61b): only `web` failed, the other 10 jobs green. Run 44823615891 (5ee3d02): two jobs failed, the rest green. Each failure is confined to the package that owns it. |
| Live tests never run in PR CI | Pass | PR jobs pass `-m "not live"`; package `addopts` also exclude it. Run 44826772322 `api` log: `collected 823 items / 1 deselected / 822 selected`, `822 passed, 1 deselected`. No workflow runs `-m live` now; run `api/tests/test_live_real_mode.py -m live` manually. |
| No PR job reads LLM/STT keys | Pass, now enforced | `scripts/ci/check_no_llm_keys_in_pr_workflows.py` runs in the `guards` job of `ci.yml`. It fails on any provider key name (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `LITELLM_*`, `DEEPGRAM_*`, `STT_*` and similar, or a `secrets.*` with such a name) in a workflow triggered by `pull_request`/`pull_request_target`, including local reusable workflows they call. Today the only reference is in `nightly.yml`, which is not PR-triggered. Tests: `scripts/ci/test_check_no_llm_keys_in_pr_workflows.py` (passes on the repo, fails on the planted fixtures in `scripts/ci/key_guard_fixtures/bad`). `ci.yml` also runs the guard on that planted fixture and fails if the guard does not fail. |
| Only some packages exist: green, with skipped jobs | Pass (real run) | Mechanism: `scripts/ci/changes.sh` sets a package flag only if its marker exists and its paths (or shared paths) changed; each job has `if: needs.changes.outputs.<pkg> == 'true'`, so an untouched or absent package gives a skipped job (counts as passing). Offline proof: `scripts/ci/test_changes.sh`. Real run: scratch draft PR #36 (closed, not merged; base `feat/miti-platform`, one comment line in one engine file), CI run 44834423699, conclusion `success`. Ran: `changes` and the changed engine's job (both success). Every other package job was skipped. Proven 2026-11-20. |
| Fork PR runs CI but not the preview | Pass (real run) | Scratch draft fork PR #38 (fork of Onolys/onolys, closed, not merged; base `feat/miti-platform`, one comment line in `web/src/lib/codepoints.ts`). CI run 44845016353 `success` (no first-time-contributor approval needed). `pr-preview` run 44845016351 and `pr-preview-cleanup` run 44845144197: `skipped` (same-repo guard); no PR comment; no `pr-38` tag, revision or channel created. Proven 2026-11-21. Owner action: the fork `tejitpabari99/onolys-forkproof` could not be deleted (gh token lacks `delete_repo` scope); delete it in GitHub UI. |
| Preview cleanup on PR close | Pass (real run, after fix dec7ac9) | Re-proof on scratch draft same-repo PR #39 (closed, not merged, branch deleted). Preview run 44847971513 `success`: tag `pr-39`, revision `onolys-api-staging-pr-39-5a9f6f9-8-1`, channel `pr-39`. Cleanup run 44848167122 `success`: tag and channel `pr-39` gone; revision was the latest created, so logged `left for sweep: onolys-api-staging-pr-39-5a9f6f9-8-1` (kept by design; deleted on the next staging API deploy by `sweep-previews`). Re-run of the same cleanup run (attempt 2) `success`: `left for sweep` again, channel `already gone (ignored)`, sweep kept the latest and tagged `pr-35` revisions (idempotent). Sweep proven live: staging deploy run 44847620450 (push of b1b0ac3) job `sweep-previews` `success` and removed the orphan `onolys-api-staging-pr-37-a7b1dea-5-1` left by #37; scratch channel `pr-37` deleted by hand. Earlier FAIL (run 44844909790 on PR #37: `latest created Revision ... cannot be directly deleted` aborted before the channel delete) fixed in dec7ac9. Proven 2026-11-21. |

Branch protection (require `CI` checks on `main`) is an owner step.

## Preview auth domains

Staging PR previews (Hosting channels on the staging site `onolys-staging-app`; the checks below were made on the retired legacy site `onolys-app-staging`) need their host in the Identity Platform authorised domains, or sign-in fails there. Checked live 2026-11-20 (SP06 task 6): the wildcard `onolys-app-staging--pr-*.web.app` is **rejected** by the API (`400 INVALID_AUTHORIZED_DOMAIN : ... should only contain the valid domain`). So the preview workflow must add each channel host after `firebase hosting:channel:deploy` reports it:

```
python3 onolys/infra/scripts/identity-config.py --domains-only --add-domain <channel-host>
```

- Auth: ADC for the Identity Platform project that owns the app's sign-in. Previews and staging run in the isolated `onolys-staging` project with its own user pool (not shared with prod); eval has its own pool in `onolys-eval`. The staging deployer SA needs Identity Platform admin: `roles/firebaseauth.admin`.
- Idempotent and add-only (union with the live list; it never removes). Terraform ignores `authorized_domains` drift, so added hosts are not pruned on apply.
- Hosts accumulate (limit 1000); prune closed-PR hosts occasionally by PATCHing `authorizedDomains` on `https://identitytoolkit.googleapis.com/admin/v2/projects/onolys-staging/config`.

## Preview acceptance (SP00 task 9), measured 2026-11-21

PR #35 preview: web `onolys-app-staging--pr-35-kkj34ogl.web.app`, API tag `pr-35` (revision `onolys-api-staging-pr-35-095861a-4-1`, `SERVICE_MODE=combined`, `ADAPTERS=stub`, staging Firestore).

| Check | Result | Evidence |
|---|---|---|
| Authorised domains, wildcard | Rejected (see above); not tried again | Live `authorizedDomains` (Identity Toolkit admin/v2): `localhost, onolys.firebaseapp.com, onolys.web.app, app.onolys.com, onolys-app.web.app, onolys-app-staging.web.app`. No `pr-35` host. |
| Email/password sign-in on the preview host | Pass | Playwright: `/login`, submit, redirect to `/` in 3.2 s, sessions list loads from the combined API. Email/password does not use the authorised-domain list. |
| Google popup sign-in on the preview host | FAIL | Clicking "Continue with Google" opens no popup; the form shows "Something went wrong. Please try again." On staging (`onolys-app-staging.web.app`) the popup opens `onolys.firebaseapp.com/__/auth/handler`. Cause: host not in authorised domains. Screenshots: `pv-google.png`, `st-google.png` (scratchpad of the 2026-11-21 session). |
| Workflow adds the channel host | Not wired | `.github`, `scripts/ci` have no call to `identity-config.py --add-domain`; the deployer SA role `roles/firebaseauth.admin` is also not confirmed. Fix needs a workflow change plus an IAM change in SP06 Terraform (owner approval, not applied). |
| Combined mode, min 0 / max 1, CPU always allocated (task finishes after the HTTP response) | Pass | Waited until Cloud Monitoring showed 0 instances for the revision (about 17 min idle), then a cold run with a synthetic 20 s tone and stub adapters: create 202 at 4.7 s, PUT 200 at 7.1 s, complete 202 at 7.7 s, `complete` to `awaiting_input` 18.1 s (cold start included), confirm to `report_ready` 1.8 s, report GET 200, session DELETE 204. Background work completed on the single instance. |
| Test data | Cleaned | The two sessions of the test account on the preview (the staging Firestore is shared with staging) were deleted via the API (204 each); list is empty. |

### Test user for previews and staging

The API rejects unverified emails, so a normal signup cannot sign in without the verify link. Create a pre-verified user instead (ADC; default project `onolys-eval`; for PR previews and staging pass `--project onolys-staging`; only `onolys-eval` and `onolys-staging` are accepted, anything else exits 2):

```
python3 onolys/infra/scripts/create-test-user.py --project onolys-staging [--email EMAIL] [--generate] [--update]   # password: $ONOLYS_ACCOUNT_PASSWORD or prompt
```

It prints `email:` and `project:`, and `password:` only when the password was generated (`--generate`, or no `--email`, and no `$ONOLYS_ACCOUNT_PASSWORD`/`--password` given); default email `test-onolys-<8 hex>@onolys.com`. An existing email exits non-zero and is not modified. Open the PR preview (or staging) `/login` and sign in with email and password. Google sign-in does not work on previews (see above).

The `onolys-staging` user pool is isolated from prod, so the account does not exist in prod. For eval accounts use `--project onolys-eval` (the default); eval has no self sign-up, so operator-created accounts are the only way in. Delete test users in the Firebase console (Authentication, Users) of the matching project when done.

Owner/infra action: Google sign-in on previews needs each channel host added to the authorised domains (workflow step plus `roles/firebaseauth.admin` for the preview deployer), or accept email/password only on previews. Acceptance criterion 4 (preview sign-in) is met for email/password only.

Owner decision 2026-11-21: Google sign-in on previews is not needed. The owner uses email/password on previews, so there is no authorised-domain automation (no workflow step, no `roles/firebaseauth.admin` for the preview deployer). The FAIL above is accepted as won't-fix.
