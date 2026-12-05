---
status: draft
summary: Tasks for SP03 - simplified flag model (enabled + memberOf, all off by default), app_access gate in Authenticator, coding_miti gates, web no-access view, seeds, rules test, docs
date: 2026-12-05
---
# Tasks: Access allowlist + per-coding-type flag (SP03)
Source of truth: docs/agent_files/feat-clinician-detect-and-access-limits-20261205-0345/03-access-flags/PRD.md. Owner decision (PRD Decision 10): one doc per flag `{enabled, memberOf}`, every flag OFF unless `enabled: true` (no code defaults, incl. `ai_interview`); `enabled: true` + non-empty `memberOf` restricts to those emails; seeds turn all three on (`{enabled: true}`) in dev, emulator and tests. CI (prod-ci: api-unit/emulator, prod-api-rules, prod-web vitest + check:api, prod-web-e2e, contracts check) already runs every suite touched here; no CI task needed.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Flag model + evaluation, registry (no defaults), `no_access` error, seeds | none | todo |
| 2 | `app_access` gate in Authenticator + build order | 1 | todo |
| 3 | `coding_miti` gates on create and run | 1 | todo |
| 4 | Firestore rules test for unlisted users | 1 | todo |
| 5 | Web flags without defaults, error message, RequireAccess + NoAccess | 1 | todo |
| 6 | Web `coding_miti` chooser and route gating | 5 | todo |
| 7 | Contracts regen, docs, e2e check | 2, 3, 6 | todo |

## Task 1 — Flag model + evaluation, registry (no defaults), `no_access`, seeds
What it is / what it means: Replaces the flag model with `{enabled, memberOf}` evaluation, adds the two new flags, removes per-flag code defaults, and gives all tests and local stacks the flags on so nothing else breaks (R1, R5 API part, R9, R12, Decision 5, 8, 10).
What changes at a high level: `flags/docs.py` `FlagDoc` -> `enabled` + `memberOf` only; `FlagService.evaluate` -> missing doc/`enabled` not true = off, `enabled` + empty `memberOf` = on, `enabled` + non-empty `memberOf` = listed emails only; `FlagName` stays and API `FLAG_DEFAULTS` is replaced by name-only `FLAG_NAMES` (service uses it for `KeyError`, cache size, `evaluate_all`); web `FLAG_DEFAULTS` is deleted in Task 5; `MeFlags` gains `app_access`, `coding_miti`; `no_access` added to `ERROR_CODES` with 403 description; `tests/conftest.py` `app` fixture seeds all three flags `{enabled: true}`; `dev.sh` idempotently PATCHes the three `{enabled: true}` docs to the emulator. Existing tests relying on the old `ai_interview` default now seed it explicitly.
Done when: updated `tests/flags/test_service.py` covers all 5 cases (doc missing -> off; `enabled` missing/false -> off even with `memberOf`; `enabled: true` + empty/missing `memberOf` -> on for all incl. no email; `enabled: true` + non-empty `memberOf` -> listed on case-insensitively, others off; legacy override-only doc -> off), `tests/routes/test_me.py`, and the `MeFlags` == `FLAG_NAMES` drift test pass; error-code test knows `no_access`; `tests/test_local_dev.py` check (repo-checks) still passes with the seeding.

## Task 2 — `app_access` gate in Authenticator
What it is / what it means: One choke point so only allowlisted verified emails reach user routes and the voice socket (R2, R3, Decisions 1, 3, 6).
What changes at a high level: `Authenticator` takes `FlagService`; after the verified-email check (and only when `allow_unverified=False`) raises 403 `no_access` unless `app_access` evaluates true for the email. `create_app` builds `FlagService` for all modes incl. `voice` before `Authenticator` (remove the `mode.relay` skip).
Done when: `tests/auth/test_deps.py` (constructor updated) covers: verified non-listed with no doc -> `no_access`; listed in `memberOf` passes; `enabled: true` without `memberOf` passes; unverified -> `email_unverified`; `allow_unverified=True` never `no_access`. Route tests (emulators): with no `app_access` doc, `/me` 200 with `app_access: false`, `GET /sessions`, `POST /sessions`, `GET /usage`, `GET /scenarios`, `POST /interviews` 403 `no_access`; `/healthz`, `/tasks/*`, email routes unaffected; voice WebSocket closes 403, also in `SERVICE_MODE=voice`.

## Task 3 — `coding_miti` gates
What it is / what it means: Owner can switch off creating and running upload sessions without a deploy (R4, Decision 7).
What changes at a high level: `require_flag("coding_miti")` dependency on `POST /sessions` and `POST /sessions/{id}/runs`; nothing else gated, so existing sessions stay viewable and finishable.
Done when: route tests with the flag off: both POSTs 403 `feature_disabled`; `GET /sessions/{id}`, upload complete, retry still succeed; a user in `memberOf` passes; flag on passes.

## Task 4 — Rules test for unlisted users
What it is / what it means: Proves Firestore rules already block a signed-in unlisted user (R10); rules file unchanged.
What changes at a high level: extend `onolys/firebase/tests/rules.test.mjs`.
Done when: that test shows a signed-in client cannot read/write `sessions`, `usage`, `users`, `feature_flags`, and may read only their own `session_status`; passes in the `prod-api-rules` job.

## Task 5 — Web flags (no defaults), error message, no-access view
What it is / what it means: Web treats any flag not returned by `/me` as off and shows an in-place "no access" view (R1 web part, R5 web part, R6, R8, Decision 4, 5, 10).
What changes at a high level: delete web `FLAG_DEFAULTS` (and its comment at `constants.ts:103`), `useFlags` reads absent flags as off (`FlagName` type stays); `no_access` message "You don't have access yet. Contact us." in `api/errors.ts` and `reasonsByCode` -> `not_allowed`; new `RequireAccess` (spinner while `/me` pending, `NoAccess` when `app_access` false or `/me` errors, else Outlet) wrapping `RequireVerified` children in `routes.tsx`; new `NoAccess` (h1, sentence, `mailto:` to `CONTACT_EMAIL`). Public pages stay outside.
Done when: vitest+msw: `useFlags.test.tsx` expects flags absent from `/me` (and pending/failed) to read off; `RequireFlag.test.tsx` fixed where it relied on defaults; new `RequireAccess` tests (spinner, NoAccess false, outlet true, NoAccess on `/me` error); `NoAccess` heading + `mailto:` and no sign-in redirect; `no_access` message and `reasonForError` -> `not_allowed` tests.

## Task 6 — Web `coding_miti` gating
What it is / what it means: Chooser and route respect the new flag (R7).
What changes at a high level: `NewSessionChooser` hides "Code a recording" when `coding_miti` off; when `ai_interview` and `coding_miti` both off, shows one note "No session types available. Contact us." (mailto); `/sessions/new` wrapped in `RequireFlag flag="coding_miti"` redirecting to `/new`.
Done when: vitest tests: card hidden when off, note shown when both off, cards present when on, `/sessions/new` redirects to `/new` when off.

## Task 7 — Contracts, docs, e2e verification
What it is / what it means: Generated contracts and docs match the new behavior (R11, R9 e2e).
What changes at a high level: regenerate `openapi.json`, `docs/contracts/public/`, `web/src/api/schema.d.ts`; update `docs/onolys/reference/data-model.md` (flag doc shape `{enabled, memberOf}`, evaluation rules, all off by default), `configuration.md` (turn on for everyone / for a list / off, closed default, 60 s lag, `coding_miti`), `public-api.md` (`/me` example, `no_access`, gated routes), and any other flags doc found by grep. Superseded agent_files history untouched.
Done when: `gen_contracts.py --check` and `npm run check:api` pass; docs checks (lychee, repo-checks) pass; existing e2e smoke passes unchanged on the seeded emulator (proves `dev.sh` seeds all three on); lint/typecheck clean.

## Owner-only after deploy
Owner only; after PR 3 deploys (owner will not pre-create docs; every flag is off until its doc says `enabled: true`, so the product is closed for everyone until step 1; accepted by owner).
1. Prod Firebase console -> Firestore -> create three docs in `feature_flags`: `app_access` (`enabled: true`; add `memberOf` = array of allowed lowercase emails incl. the owner's only if restricting to a list, omit it to allow everyone), `coding_miti` (`enabled: true`), `ai_interview` (`enabled: true`).
2. Staging: create the same three docs after its deploy.
3. Put steps 1-2 as a checklist in the PR description; verify afterwards: a listed account loads `/new` with both cards, an unlisted one sees the no-access view.
4. To admit someone later: add the lowercase email to `app_access.memberOf` (if non-empty); wait ~1-2 min. To switch a feature off: set its doc `enabled: false` (or delete it).
5. Owner's own sign-in address must be a verified email (unverified/alias emails cannot be listed); list the exact addresses at step 1.
