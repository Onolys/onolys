---
status: approved
summary: Flags app_access (email allowlist via users_on) and coding_miti; ALL flags (incl. ai_interview) now default OFF in code (API and web), owner turns them on in Firestore; one API gate in Authenticator, 403 no_access; web no-access view and chooser/route gating
date: 2026-12-05
---
# PRD: Access allowlist + per-coding-type flag (SP03)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (Phase 1; PR 3 of 8)
**Depends on:** none (builds on merged PR #203 flags: `flags/service.py`, `/me`, `require_flag`, `useFlags`). Brief decisions #16, #17, #31 are locked.
**Owns:**
- API: `utils/constants.py` (registry), `flags/models.py` (`MeFlags`), `auth/deps.py` (`Authenticator` gate), `app.py` (build order), `utils/errors.py` (`no_access`), `routes/sessions.py` + `routes/runs.py` (`require_flag("coding_miti")`), `voice/relay.py` (no change expected).
- Web: `src/constants.ts` (`FLAG_DEFAULTS`), `features/flags/RequireAccess.tsx` + `NoAccess.tsx` (new), `src/app/routes.tsx`, `features/dashboard/NewSessionChooser.tsx`, `src/api/errors.ts`, `src/app/analytics/reasonForError.ts`.
- Local/e2e: `onolys/api/scripts/dev.sh` (seed all three flags on), API test fixture `tests/conftest.py` (seed all three on). Generated: `openapi.json`, `docs/contracts/public/`, `web/src/api/schema.d.ts`.
- Existing tests that assert the old defaults and must change: `onolys/api/tests/flags/test_service.py`, `onolys/api/tests/routes/test_me.py`, `onolys/web/tests/features/flags/useFlags.test.tsx` (`expect(FLAG_DEFAULTS).toEqual({ ai_interview: true })`), `onolys/web/tests/features/flags/RequireFlag.test.tsx` (verify at implementation which assert a default).
- Docs that describe flag defaults (update in this PR): `docs/onolys/reference/data-model.md` (line ~42-63: "only registered flag is `ai_interview`", "code default (`ai_interview` is on)"), `docs/onolys/reference/configuration.md` (line ~43-45: "code default for `ai_interview` is on, so with no document everything works"; turn-off recipe becomes turn-on recipe), `docs/onolys/reference/public-api.md` (`/me` example, `no_access`, gated routes). Superseded history (not edited): `docs/agent_files/feat-billing-analytics-flags-20261204-1801/{README.md,brainstorm.md,03-feature-flags/PRD.md,TASKS.md}` state `ai_interview` default on; this PRD supersedes that.
- **Shared with other sub-projects:** `NewSessionChooser.tsx` (04 usage notices/copy, 07 none, 05 none); `routes.tsx` (07 removes speaker routes; 05 Start button is in `SessionPage`, not here); `routes/runs.py` (05 deletes `POST /sessions/{id}/runs` -- the `coding_miti` gate on it just goes away; the gate on `POST /sessions` stays); `utils/constants.py` + `errors.py` (04 renames `daily_cap_reached`; 06 adds `provider_credits_exhausted`: append-only, rebase). `generated` files regenerate in every PR.

## TL;DR
Only allowlisted emails can use the product. **Every feature flag's code default is now OFF** (`ai_interview`, `app_access`, `coding_miti`), in both the API and the web constants; the owner turns features on in Firestore (`enabled: true` = on for everyone; `users_on` / `users_off` per-email overrides; order users_off, users_on, enabled, code default [verified: flags/service.py:149-160]). Anyone can still sign in, but a user without `app_access` sees a "You don't have access yet" view and every user route answers 403 `no_access`. `coding_miti` switches creating and running upload sessions; the chooser hides the upload card, and shows "No session types available. Contact us." when every type is off. No new infrastructure: it reuses the PR #203 flag system. Consequence: a missing doc means the feature is off, so the Firestore docs must exist before deploy (Manual steps).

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
**R1 Registry (3 places).** `FlagName = Literal["ai_interview","app_access","coding_miti"]`; `FLAG_DEFAULTS = {ai_interview: False, app_access: False, coding_miti: False}` (`utils/constants.py:55`, today `{"ai_interview": True}` [verified: grep]; every code default OFF, owner decision); `MeFlags` gains `app_access: bool`, `coding_miti: bool` (`flags/models.py`; the existing drift test asserts `MeFlags` keys == `FLAG_DEFAULTS` keys); web `FLAG_DEFAULTS` (`constants.ts:104`, today `{ ai_interview: true }`) is `Record<FlagName, boolean>` so it fails to compile until updated, and becomes all `false` too (R8). [verified: FlagName/FLAG_DEFAULTS at constants.py:55, MeFlags at flags/models.py, web FLAG_DEFAULTS at constants.ts:104] `FlagService`'s cache `maxsize=len(FLAG_DEFAULTS)` grows automatically. [verified: service.py]
**R2 Access gate, one place.** `Authenticator` receives the `FlagService`; `authenticate(...)` with `allow_unverified=False` (after the verified-email check) raises `ApiError.of(403, "no_access", ...)` unless `flags.evaluate("app_access", user.email)`. `allow_unverified=True` callers skip it (`/me`, email routes). Covered with no per-route edits: every user route uses `current_user` [verified: grep 'Depends(current_user)' → rating, audio, transcript, runs, usage, sessions, voice routers], and the relay WebSocket calls `auth.authenticate` directly [verified: voice/relay.py:141], where an `ApiError` already closes the socket (403 close). Exempt by construction: `/me`, `auth/email` routes (`current_user_unverified_ok` only), health (no auth), worker `/tasks` (Cloud Tasks, no user auth). Unverified users have `email=None`, so they never match `users_on`; they get `email_unverified` first and must verify before access can apply.
**R3 Build order.** `create_app` builds `FlagService` for every mode including the dedicated `voice` relay (it has a Db) before `Authenticator`; today it is skipped when `mode.relay` [verified: app.py:144-145, `if not mode.relay`]. Remove that condition and its comment. `Authenticator.__init__` gains the service parameter; update `tests/auth/test_deps.py:34,41,43` (construct with `None` db today).
**R4 `coding_miti`.** `dependencies=[Depends(require_flag("coding_miti"))]` on `POST /sessions` (create) and `POST /sessions/{id}/runs` (run). Not gated: upload init/complete, transcript PUT, retry, cancel, delete, all GETs, so an already-created session can finish and stay viewable. Off -> 403 `feature_disabled` (existing code). Future types add their own flag + gate.
**R5 Error.** Add `no_access` to `ERROR_CODES`, 403 description, `web/src/api/errors.ts` message "You don't have access yet. Contact us.", `reasonsByCode` -> `not_allowed` [verified: reasonForError.ts maps `feature_disabled` -> not_allowed]. Body names no flag or email.
**R6 Web access view.** New `RequireAccess` layout element wrapping the `RequireVerified` children in `routes.tsx` (no new route, no URL change): while `/me` is pending, spinner (same pattern as `RequireFlag`); `flags.app_access` false -> `<NoAccess />` (h1 "You don't have access yet", one sentence, `mailto:` to `CONTACT_EMAIL`; Sign out stays in the existing account menu); else `<Outlet />`. Public pages (`/privacy`, `/terms`, `/sample`, auth pages) stay outside it.
**R7 Web `coding_miti`.** Chooser hides the "Code a recording" card when off; if `ai_interview` and `coding_miti` are both off, render one note "No session types available. Contact us." (mailto) instead of cards. `/sessions/new` wrapped in `RequireFlag flag="coding_miti"` (redirect to `/new`).
**R8 Web defaults.** Web `FLAG_DEFAULTS = { ai_interview: false, app_access: false, coding_miti: false }` (`constants.ts:104`; update the comment at :103, which says "every feature on"). Same as the API default, no divergence. Consequence, accepted risk: when `/me` fails, the web uses the defaults, so a listed user sees the no-access view (and no feature cards) until `/me` succeeds (60 s stale time, window focus, retry); the API is the enforcer either way. [RESOLVED: accept (owner)]
**R9 Seeds (all three flags on).** `onolys/api/scripts/dev.sh` writes `feature_flags/app_access`, `feature_flags/coding_miti` and `feature_flags/ai_interview`, each `{enabled: true}`, to the Firestore emulator after it is up (idempotent REST PATCH; runs whether the script or the caller started the emulator). Playwright's webServer runs this script [verified: playwright-stack.cjs:26 `bash api/scripts/dev.sh`] so e2e/smoke are covered. API tests: the `app` fixture in `tests/conftest.py` seeds the same three docs (override per test with `put_flag`; existing flag tests that relied on the `ai_interview` default now seed it explicitly). Staging and prod: Manual steps (no Terraform doc: the environment module is shared with prod, a managed doc would apply to prod). [verified: grep 'google_firestore_document' infra → 0 matches]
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
| 5 | Code defaults (API and web), all flags | All `false` (`ai_interview`, `app_access`, `coding_miti`) | Web `true` for UX; per-flag defaults | Owner: features are on only when switched on in Firestore. Accepted risk: `/me` failure shows the no-access/empty state; API enforces |
| 6 | Voice | Gated via same Authenticator; `voice` mode builds `FlagService` | Gate only `POST /interviews` | Brief #31; a de-listed user's open interview cannot reconnect |
| 7 | `coding_miti` scope | Create + run only | Gate every session route | Existing sessions keep working and stay viewable, as `ai_interview` does |
| 8 | Seeds | `dev.sh` REST seed + test fixture seed all three flags on; staging and prod manual | Terraform doc; flip default to open in non-prod via env var | TF doc would apply to prod; an env override is a second code path (no legacy/compat) |
| 9 | Cache lag | Accept <=60 s (+ web 60 s stale) | Per-request read | Brief #31 |

## Manual steps
Owner only; **do before PR 3 deploys** (every code default is off: a missing doc means the feature vanishes, and a missing `app_access` doc locks everyone out, including the owner).
1. Prod Firebase console -> Firestore -> create three docs BEFORE PR 3 deploys: `feature_flags/app_access` (`enabled: true` for allow-all, or `enabled: false` with `users_on` = array of allowed lowercase emails incl. the owner's); `feature_flags/coding_miti` (`enabled: true`); `feature_flags/ai_interview` (`enabled: true`). Without the last two the upload and AI-interview features disappear on deploy.
2. Staging: create the same three docs (`enabled: true` each, or `app_access` with a `users_on` list) before staging deploys.
3. Put steps 1-2 as a checklist in the PR description; verify afterwards: a listed account loads `/new` with both cards, an unlisted one sees the no-access view.
4. To admit someone later: add the lowercase email to `users_on`; wait ~1-2 min. To switch a feature off: set its doc `enabled: false` (or delete it).
5. Owner's own sign-in address must be a verified email (unverified/alias emails cannot be listed); list the exact addresses at step 1.

## Risks / Open Questions
- [RESOLVED: accept <=60 s API + 60 s web lag, brief #31] Revocation delay.
- [RESOLVED: web default false like the API; `/me` failure shows no-access/empty state, accepted risk (owner)] `/me` failure UX.
- [RESOLVED: all code defaults off, Firestore docs seeded by owner before deploy (owner)] Missing doc = feature off.
- [RESOLVED: no new event or route; analytics rule 3/1/2 n/a (no route, no user action with outcome; contact link is a plain `mailto:`); rule 6 satisfied by the `reasonsByCode` entry] Analytics for the no-access view. Consequence: GA page views for denied users report the path they tried (e.g. `/new`), so denied traffic is not countable in GA; use API logs.
- [RESOLVED: default - gate follows from R2; verify during implementation that no unauthenticated page calls `usage`/`upload-limits`] [verified: both use `current_user`]
- [RESOLVED: default - owner lists exact verified addresses at Manual step 1/5; unverified or alias emails cannot be listed]
- [RESOLVED: default - reuse `not_allowed` bucket]
- [DEFERRED] Shared artifact to cross-check web vs API defaults (already deferred in PR #203).
- [DEFERRED] Admin UI for the list; blocking-function sign-in denial.

## Acceptance Criteria
- **Unit (API):** `FLAG_DEFAULTS` all three (`ai_interview`, `app_access`, `coding_miti`) false; with no doc each evaluates false; existing `test_service.py`/`test_me.py` updated; `MeFlags` keys == `FLAG_DEFAULTS` keys; `Authenticator` raises 403 `no_access` for verified user not in `users_on` with no doc; passes with `users_on`, with `enabled: true`; `users_off` wins; unverified user gets `email_unverified`; `allow_unverified=True` never raises `no_access`.
- **Route (emulators):** with no `app_access` doc (fixture overridden): `GET /me` 200 with `app_access: false`; `GET /sessions`, `POST /sessions`, `GET /usage`, `GET /scenarios`, `POST /interviews` -> 403 `no_access`; `/healthz` 200; `/tasks/*` unaffected; email routes still work. Listed user passes all. Voice WebSocket for an unlisted user closes 403 (also in `SERVICE_MODE=voice`). `coding_miti` off: `POST /sessions` and `POST /sessions/{id}/runs` 403 `feature_disabled`; `GET /sessions/{id}`, upload complete, retry still work; user in `users_on` passes.
- **Rules test:** unlisted signed-in client cannot read `sessions/*`, `usage/*`, `users/*`, `feature_flags/*`; reads only own `session_status`.
- **Web (vitest + msw):** web `FLAG_DEFAULTS` all false (`useFlags.test.tsx` updated); `RequireAccess` shows spinner then `NoAccess` when `app_access` false, outlet when true, `NoAccess` when `/me` errors (accepted risk); `NoAccess` has the heading and a `mailto:` link, no sign-in redirect; chooser hides upload card when `coding_miti` false, shows "No session types available. Contact us." when both false; `/sessions/new` redirects to `/new` when off; `no_access` message and `reasonForError` -> `not_allowed` tests (analytics rule 13).
- **E2E:** existing smoke passes unchanged on the seeded emulator (proves `dev.sh` seeds all three flags on, incl. `ai_interview`).
- `gen_contracts.py --check`, `check:api` pass; docs updated; lint/typecheck clean; full suites run in CI.
- **Manual:** PR checklist ticked; all three prod docs (`app_access`, `coding_miti`, `ai_interview`) exist before deploy.
