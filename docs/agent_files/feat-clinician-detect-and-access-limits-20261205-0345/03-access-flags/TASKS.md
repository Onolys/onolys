---
status: draft
summary: Tasks for SP03 - all flag defaults off, app_access gate in Authenticator, coding_miti gates, web no-access view, seeds, rules test, docs
date: 2026-12-05
---
# Tasks: Access allowlist + per-coding-type flag (SP03)
Source of truth: docs/agent_files/feat-clinician-detect-and-access-limits-20261205-0345/03-access-flags/PRD.md. Owner decision: every flag code default is OFF (API and web), including existing `ai_interview`; seeds turn all three on in dev, emulator and tests. CI (prod-ci: api-unit/emulator, prod-api-rules, prod-web vitest + check:api, prod-web-e2e, contracts check) already runs every suite touched here; no CI task needed.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Registry, defaults off, `no_access` error, seeds | none | todo |
| 2 | `app_access` gate in Authenticator + build order | 1 | todo |
| 3 | `coding_miti` gates on create and run | 1 | todo |
| 4 | Firestore rules test for unlisted users | 1 | todo |
| 5 | Web defaults, error message, RequireAccess + NoAccess | 1 | todo |
| 6 | Web `coding_miti` chooser and route gating | 5 | todo |
| 7 | Contracts regen, docs, e2e check | 2, 3, 6 | todo |

## Task 1 — Registry, defaults off, `no_access`, seeds
What it is / what it means: Adds the two new flags, makes every code default off, and gives all tests and local stacks the flags on so nothing else breaks (R1, R5 API part, R9, Decision 5, 8).
What changes at a high level: `FlagName` and `FLAG_DEFAULTS` (all false) in `utils/constants.py`; `MeFlags` gains `app_access`, `coding_miti`; `no_access` added to `ERROR_CODES` with 403 description; `tests/conftest.py` `app` fixture seeds all three flags `enabled: true`; `dev.sh` idempotently PATCHes the three docs to the emulator. Existing tests relying on the old `ai_interview` default now seed it explicitly.
Done when: updated `tests/flags/test_service.py` (all three default false, no doc evaluates false), `tests/routes/test_me.py`, and the `MeFlags` == `FLAG_DEFAULTS` drift test pass; error-code test knows `no_access`; `tests/test_local_dev.py` check (repo-checks) still passes with the seeding.

## Task 2 — `app_access` gate in Authenticator
What it is / what it means: One choke point so only allowlisted verified emails reach user routes and the voice socket (R2, R3, Decisions 1, 3, 6).
What changes at a high level: `Authenticator` takes `FlagService`; after the verified-email check (and only when `allow_unverified=False`) raises 403 `no_access` unless `app_access` evaluates true for the email. `create_app` builds `FlagService` for all modes incl. `voice` before `Authenticator` (remove the `mode.relay` skip).
Done when: `tests/auth/test_deps.py` (constructor updated) covers: verified non-listed with no doc -> `no_access`; `users_on` passes; `enabled: true` passes; `users_off` wins; unverified -> `email_unverified`; `allow_unverified=True` never `no_access`. Route tests (emulators): with no `app_access` doc, `/me` 200 with `app_access: false`, `GET /sessions`, `POST /sessions`, `GET /usage`, `GET /scenarios`, `POST /interviews` 403 `no_access`; `/healthz`, `/tasks/*`, email routes unaffected; voice WebSocket closes 403, also in `SERVICE_MODE=voice`.

## Task 3 — `coding_miti` gates
What it is / what it means: Owner can switch off creating and running upload sessions without a deploy (R4, Decision 7).
What changes at a high level: `require_flag("coding_miti")` dependency on `POST /sessions` and `POST /sessions/{id}/runs`; nothing else gated, so existing sessions stay viewable and finishable.
Done when: route tests with the flag off: both POSTs 403 `feature_disabled`; `GET /sessions/{id}`, upload complete, retry still succeed; a user in `users_on` passes; flag on passes.

## Task 4 — Rules test for unlisted users
What it is / what it means: Proves Firestore rules already block a signed-in unlisted user (R10); rules file unchanged.
What changes at a high level: extend `onolys/firebase/tests/rules.test.mjs`.
Done when: that test shows a signed-in client cannot read/write `sessions`, `usage`, `users`, `feature_flags`, and may read only their own `session_status`; passes in the `prod-api-rules` job.

## Task 5 — Web defaults, error message, no-access view
What it is / what it means: Web mirrors API defaults and shows an in-place "no access" view (R5 web part, R6, R8, Decision 4, 5).
What changes at a high level: web `FLAG_DEFAULTS` all false (fix comment at `constants.ts:103`); `no_access` message "You don't have access yet. Contact us." in `api/errors.ts` and `reasonsByCode` -> `not_allowed`; new `RequireAccess` (spinner while `/me` pending, `NoAccess` when `app_access` false or `/me` errors, else Outlet) wrapping `RequireVerified` children in `routes.tsx`; new `NoAccess` (h1, sentence, `mailto:` to `CONTACT_EMAIL`). Public pages stay outside.
Done when: vitest+msw: `useFlags.test.tsx` expects all false; `RequireFlag.test.tsx` fixed where it relied on defaults; new `RequireAccess` tests (spinner, NoAccess false, outlet true, NoAccess on `/me` error); `NoAccess` heading + `mailto:` and no sign-in redirect; `no_access` message and `reasonForError` -> `not_allowed` tests.

## Task 6 — Web `coding_miti` gating
What it is / what it means: Chooser and route respect the new flag (R7).
What changes at a high level: `NewSessionChooser` hides "Code a recording" when `coding_miti` off; when `ai_interview` and `coding_miti` both off, shows one note "No session types available. Contact us." (mailto); `/sessions/new` wrapped in `RequireFlag flag="coding_miti"` redirecting to `/new`.
Done when: vitest tests: card hidden when off, note shown when both off, cards present when on, `/sessions/new` redirects to `/new` when off.

## Task 7 — Contracts, docs, e2e verification
What it is / what it means: Generated contracts and docs match the new behavior (R11, R9 e2e).
What changes at a high level: regenerate `openapi.json`, `docs/contracts/public/`, `web/src/api/schema.d.ts`; update `docs/onolys/reference/data-model.md` (three flags, all default off), `configuration.md` (admit a user, closed default, 60 s lag, `coding_miti`, turn-on recipe), `public-api.md` (`/me` example, `no_access`, gated routes). Superseded agent_files history untouched.
Done when: `gen_contracts.py --check` and `npm run check:api` pass; docs checks (lychee, repo-checks) pass; existing e2e smoke passes unchanged on the seeded emulator (proves `dev.sh` seeds all three on); lint/typecheck clean.

## Owner-only before deploy
Owner only; do before PR 3 deploys (every code default is off: a missing doc means the feature vanishes, and a missing `app_access` doc locks everyone out, including the owner).
1. Prod Firebase console -> Firestore -> create three docs BEFORE PR 3 deploys: `feature_flags/app_access` (`enabled: true` for allow-all, or `enabled: false` with `users_on` = array of allowed lowercase emails incl. the owner's); `feature_flags/coding_miti` (`enabled: true`); `feature_flags/ai_interview` (`enabled: true`). Without the last two the upload and AI-interview features disappear on deploy.
2. Staging: create the same three docs (`enabled: true` each, or `app_access` with a `users_on` list) before staging deploys.
3. Put steps 1-2 as a checklist in the PR description; verify afterwards: a listed account loads `/new` with both cards, an unlisted one sees the no-access view.
4. To admit someone later: add the lowercase email to `users_on`; wait ~1-2 min. To switch a feature off: set its doc `enabled: false` (or delete it).
5. Owner's own sign-in address must be a verified email (unverified/alias emails cannot be listed); list the exact addresses at step 1.
