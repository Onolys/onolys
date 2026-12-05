---
status: draft
summary: Flags app_access (default closed, email allowlist via users_on) and coding_miti (default on); one API gate in Authenticator, 403 no_access; web no-access view and chooser/route gating
date: 2026-12-05
---
# PRD: Access allowlist + per-coding-type flag (SP03)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (Phase 1; PR 3 of 8)
**Depends on:** none (builds on merged PR #203 flags: `flags/service.py`, `/me`, `require_flag`, `useFlags`). Brief decisions #16, #17, #31 are locked.
**Owns:**
- API: `utils/constants.py` (registry), `flags/models.py` (`MeFlags`), `auth/deps.py` (`Authenticator` gate), `app.py` (build order), `utils/errors.py` (`no_access`), `routes/sessions.py` + `routes/runs.py` (`require_flag("coding_miti")`), `voice/relay.py` (no change expected).
- Web: `src/constants.ts` (`FLAG_DEFAULTS`), `features/flags/RequireAccess.tsx` + `NoAccess.tsx` (new), `src/app/routes.tsx`, `features/dashboard/NewSessionChooser.tsx`, `src/api/errors.ts`, `src/app/analytics/reasonForError.ts`.
- Local/e2e: `onolys/api/scripts/dev.sh` (seed). Generated: `openapi.json`, `docs/contracts/public/`, `web/src/api/schema.d.ts`. Tests, docs: `data-model.md`, `configuration.md`, `public-api.md`.
- **Shared with other sub-projects:** `NewSessionChooser.tsx` (04 usage notices/copy, 07 none, 05 none); `routes.tsx` (07 removes speaker routes; 05 Start button is in `SessionPage`, not here); `routes/runs.py` (05 deletes `POST /sessions/{id}/runs` -- the `coding_miti` gate on it just goes away; the gate on `POST /sessions` stays); `utils/constants.py` + `errors.py` (04 renames `daily_cap_reached`; 06 adds `provider_credits_exhausted`: append-only, rebase). `generated` files regenerate in every PR.

## TL;DR
Only allowlisted emails can use the product. `app_access` is a flag whose code default is **closed**; the owner lists emails in `users_on` in Firestore. Anyone can still sign in, but an unlisted user sees a "You don't have access yet" view and every user route answers 403 `no_access`. `coding_miti` (default on) switches off creating and running upload sessions; the chooser hides the upload card, and shows "No session types available. Contact us." when every type is off. No new infrastructure: it reuses the PR #203 flag system.

## Problem
Pre-launch, the owner wants to decide who can use Onolys and to switch off a coding type without a deploy. Today anyone who signs up and verifies an email can create sessions (spending provider money). `ai_interview` already shows the pattern, but there is no global access gate and no flag for the upload path.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| Closed by default; owner edits Firestore to admit an email | Blocking sign-in itself (Identity Platform blocking function) |
| One API choke point covers every user route incl. voice | Admin UI, flag-edit API, invites, waitlist signup |
| Unlisted users get a clear page, not a broken app | Hiding or deleting already-stored data |
| `coding_miti` off stops new sessions; existing sessions stay visible | Gating past runs mid-flight (in-flight work finishes) |
| Dev, emulator, e2e, staging keep working | Instant revocation (<=60 s cache lag accepted, #31) |

## Requirements
**R1 Registry (3 places).** `FlagName = Literal["ai_interview","app_access","coding_miti"]`; `FLAG_DEFAULTS = {ai_interview: True, app_access: False, coding_miti: True}` (`utils/constants.py:54-55`); `MeFlags` gains `app_access: bool`, `coding_miti: bool` (`flags/models.py`; the existing drift test asserts `MeFlags` keys == `FLAG_DEFAULTS` keys); web `FLAG_DEFAULTS` (`constants.ts:104`) is `Record<FlagName, boolean>` so it fails to compile until updated. [verified: FlagName/FLAG_DEFAULTS at constants.py:54-55, MeFlags at flags/models.py, web FLAG_DEFAULTS at constants.ts:104] `FlagService`'s cache `maxsize=len(FLAG_DEFAULTS)` grows automatically. [verified: service.py]
**R2 Access gate, one place.** `Authenticator` receives the `FlagService`; `authenticate(...)` with `allow_unverified=False` (after the verified-email check) raises `ApiError.of(403, "no_access", ...)` unless `flags.evaluate("app_access", user.email)`. `allow_unverified=True` callers skip it (`/me`, email routes). Covered with no per-route edits: every user route uses `current_user` [verified: grep 'Depends(current_user)' → rating, audio, transcript, runs, usage, sessions, voice routers], and the relay WebSocket calls `auth.authenticate` directly [verified: voice/relay.py:141], where an `ApiError` already closes the socket (403 close). Exempt by construction: `/me`, `auth/email` routes (`current_user_unverified_ok` only), health (no auth), worker `/tasks` (Cloud Tasks, no user auth). Unverified users have `email=None`, so they never match `users_on`; they get `email_unverified` first and must verify before access can apply.
**R3 Build order.** `create_app` builds `FlagService` for every mode including the dedicated `voice` relay (it has a Db) before `Authenticator`; today it is skipped when `mode.relay` [verified: app.py:144-145, `if not mode.relay`]. Remove that condition and its comment. `Authenticator.__init__` gains the service parameter; update `tests/auth/test_deps.py:34,41,43` (construct with `None` db today).
**R4 `coding_miti`.** `dependencies=[Depends(require_flag("coding_miti"))]` on `POST /sessions` (create) and `POST /sessions/{id}/runs` (run). Not gated: upload init/complete, transcript PUT, retry, cancel, delete, all GETs, so an already-created session can finish and stay viewable. Off -> 403 `feature_disabled` (existing code). Future types add their own flag + gate.
**R5 Error.** Add `no_access` to `ERROR_CODES`, 403 description, `web/src/api/errors.ts` message "You don't have access yet. Contact us.", `reasonsByCode` -> `not_allowed` [verified: reasonForError.ts maps `feature_disabled` -> not_allowed]. Body names no flag or email.
**R6 Web access view.** New `RequireAccess` layout element wrapping the `RequireVerified` children in `routes.tsx` (no new route, no URL change): while `/me` is pending, spinner (same pattern as `RequireFlag`); `flags.app_access` false -> `<NoAccess />` (h1 "You don't have access yet", one sentence, `mailto:` to `CONTACT_EMAIL`; Sign out stays in the existing account menu); else `<Outlet />`. Public pages (`/privacy`, `/terms`, `/sample`, auth pages) stay outside it.
**R7 Web `coding_miti`.** Chooser hides the "Code a recording" card when off; if `ai_interview` and `coding_miti` are both off, render one note "No session types available. Contact us." (mailto) instead of cards. `/sessions/new` wrapped in `RequireFlag flag="coding_miti"` (redirect to `/new`).
**R8 Web defaults.** `FLAG_DEFAULTS.app_access = true`, `coding_miti = true` (UX-only: if `/me` fails, do not show "no access" to a possibly listed user; the API still enforces and the 403 message reads sensibly). Differs from the API default on purpose.
**R9 Seeds.** `onolys/api/scripts/dev.sh` writes `feature_flags/app_access {enabled: true}` to the Firestore emulator after it is up (idempotent REST PATCH; runs whether the script or the caller started the emulator). Playwright's webServer runs this script [verified: playwright-stack.cjs:26 `bash api/scripts/dev.sh`] so e2e/smoke are covered. API tests: the `app` fixture in `tests/conftest.py` seeds the same doc (override per test with `put_flag`). Staging: see Manual steps (no Terraform doc: the environment module is shared with prod, a managed `enabled: true` doc would open prod). [verified: grep 'google_firestore_document' infra → 0 matches]
**R10 Rules.** `firestore.rules` unchanged; extend the rules test: signed-in non-listed user cannot read/write `sessions`, `usage`, `users`, `feature_flags`; may read only their own `session_status`. [verified: firestore.rules allows only `session_status/{sid}` with `resource.data.uid == auth.uid`; `write: false`] Non-listed users cannot create sessions (R2/R4), so no `session_status` docs ever exist for them (status docs are created by `POST /sessions`).
**R11 Contract + docs.** Regenerate OpenAPI/contracts/`schema.d.ts`; update `data-model.md` (flags table: three flags + defaults), `configuration.md` (how to admit a user, closed default, 60 s lag, `coding_miti`), `public-api.md` (`no_access`, gated route list).

## Architecture
```
Bearer ─> Authenticator.authenticate(allow_unverified=False)
            verify token ─> email_verified? ─ no ─> 403 email_unverified
                                           └ yes ─> FlagService.evaluate("app_access", email)
                                                      off ─> 403 no_access
          used by: current_user (all user REST routes) and Relay.authenticate (voice socket)
POST /sessions, POST /sessions/{id}/runs ─ require_flag("coding_miti") ─> 403 feature_disabled
web: Layout > RequireVerified > RequireAccess(/me.app_access) > NoAccess | routes
     NewSessionChooser / RequireFlag("coding_miti") on /sessions/new
```
- Why Authenticator, not a route dependency: one edit covers 8 routers and the socket; a new router cannot forget it (rule: no per-route repetition).
- Cost: one flag-doc read per minute per instance (existing TTL cache); evaluating adds no per-request Firestore read.
- `/me` stays callable for unlisted users (verified email), returning `app_access: false`; that is what drives `NoAccess`.
- Web mid-session 403 `no_access` (de-listed while using the app): `ErrorCard` shows the R5 message; `/me` refreshes on its 60 s stale time and window focus, then `NoAccess` appears. How the web reacts today: any non-401 error is thrown as `ApiError` and rendered with `messageForCode`; unknown code falls to the generic message [verified: client.ts `unwrap` -> `parseErrorBody`; errors.ts `isKnown`]. Only 401 triggers sign-out.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Where the gate lives | `Authenticator.authenticate` (non-`allow_unverified` path) | `require_flag` on each router; global middleware | Covers REST + relay in one place; middleware cannot see the verified email |
| 2 | Error | New 403 `no_access` | Reuse `forbidden` / `feature_disabled` | Distinct for web copy and tests; `feature_disabled` = a feature, not the account |
| 3 | Unverified users | `email_unverified` wins, no access check | Check access on unverified | Overrides apply only to verified emails (PR #203 R4) |
| 4 | Web no-access UI | In-place view from `RequireAccess`, no route | `/no-access` route + redirect | No URL to bookmark or redirect-loop; no `ROUTES`/`PAGES`/page-view entries |
| 5 | Web default for `app_access` | `true` | `false` (mirror API) | `/me` failure must not lock out listed users; API is the enforcer |
| 6 | Voice | Gated via same Authenticator; `voice` mode builds `FlagService` | Gate only `POST /interviews` | Brief #31; a de-listed user's open interview cannot reconnect |
| 7 | `coding_miti` scope | Create + run only | Gate every session route | Existing sessions keep working and stay viewable, as `ai_interview` does |
| 8 | Seeds | `dev.sh` REST seed + test fixture; staging manual | Terraform doc; flip default to open in non-prod via env var | TF doc would open prod; an env override is a second code path (no legacy/compat) |
| 9 | Cache lag | Accept <=60 s (+ web 60 s stale) | Per-request read | Brief #31 |

## Manual steps
Owner only; **do before merging/deploying** (default is closed: a missing doc locks everyone out, including the owner).
1. Prod Firebase console -> Firestore -> create `feature_flags/app_access`: `enabled: false`, `users_on`: array of allowed emails (lowercase strings, include the owner's). Prod must NOT have `enabled: true`.
2. Staging: create `feature_flags/app_access` with `enabled: true` (any verified user) or a `users_on` list, before staging deploys.
3. Put steps 1-2 as a checklist in the PR description; verify afterwards: a listed account loads `/new`, an unlisted one sees the no-access view.
4. To admit someone later: add the lowercase email to `users_on`; wait ~1-2 min. To switch off uploads: create `feature_flags/coding_miti` with `enabled: false`.

## Risks / Open Questions
- [RESOLVED: accept <=60 s API + 60 s web lag, brief #31] Revocation delay.
- [RESOLVED: web default true, API enforces] `/me` failure UX.
- [RESOLVED: no new event or route; analytics rule 3/1/2 n/a (no route, no user action with outcome; contact link is a plain `mailto:`); rule 6 satisfied by the `reasonsByCode` entry] Analytics for the no-access view. Consequence: GA page views for denied users report the path they tried (e.g. `/new`), so denied traffic is not countable in GA; use API logs.
- [OPEN] Gate on `usage`/`upload-limits` GETs follows from R2; confirm no unauthenticated landing page calls them. [verified: both use `current_user`]
- [OPEN] Owner's own account is a verified email on a custom domain? An owner who signs in with an unverified or alias email cannot be listed; confirm the exact addresses before step 1.
- [OPEN] Should `no_access` carry a distinct web analytics `REASONS` bucket (`not_allowed` chosen)? Default: reuse `not_allowed`.
- [DEFERRED] Shared artifact to cross-check web vs API defaults (already deferred in PR #203).
- [DEFERRED] Admin UI for the list; blocking-function sign-in denial.

## Acceptance Criteria
- **Unit (API):** `FLAG_DEFAULTS["app_access"]` false, `coding_miti` true; `MeFlags` keys == `FLAG_DEFAULTS` keys; `Authenticator` raises 403 `no_access` for verified user not in `users_on` with no doc; passes with `users_on`, with `enabled: true`; `users_off` wins; unverified user gets `email_unverified`; `allow_unverified=True` never raises `no_access`.
- **Route (emulators):** with no `app_access` doc (fixture overridden): `GET /me` 200 with `app_access: false`; `GET /sessions`, `POST /sessions`, `GET /usage`, `GET /scenarios`, `POST /interviews` -> 403 `no_access`; `/healthz` 200; `/tasks/*` unaffected; email routes still work. Listed user passes all. Voice WebSocket for an unlisted user closes 403 (also in `SERVICE_MODE=voice`). `coding_miti` off: `POST /sessions` and `POST /sessions/{id}/runs` 403 `feature_disabled`; `GET /sessions/{id}`, upload complete, retry still work; user in `users_on` passes.
- **Rules test:** unlisted signed-in client cannot read `sessions/*`, `usage/*`, `users/*`, `feature_flags/*`; reads only own `session_status`.
- **Web (vitest + msw):** `RequireAccess` shows spinner then `NoAccess` when `app_access` false, outlet when true, outlet when `/me` errors; `NoAccess` has the heading and a `mailto:` link, no sign-in redirect; chooser hides upload card when `coding_miti` false, shows "No session types available. Contact us." when both false; `/sessions/new` redirects to `/new` when off; `no_access` message and `reasonForError` -> `not_allowed` tests (analytics rule 13).
- **E2E:** existing smoke passes unchanged on the seeded emulator (proves `dev.sh` seed).
- `gen_contracts.py --check`, `check:api` pass; docs updated; lint/typecheck clean; full suites run in CI.
- **Manual:** PR checklist ticked; prod doc exists before deploy.
