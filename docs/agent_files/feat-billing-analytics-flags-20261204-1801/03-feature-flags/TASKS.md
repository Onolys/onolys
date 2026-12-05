---
status: draft
summary: 8 tasks for Firestore feature flags - API flag service, verified-email auth, require_flag + /v1/me, rules test, contracts, web hook and gating, docs
date: 2026-12-04
---
# Tasks: Feature flags (SP03)
Source of truth: `PRD.md` in this folder (all `[RESOLVED]` items binding, no `[OPEN]`). API tasks come first, then contracts, then web, then docs. Follow `docs/rules/coding-rules.md`, `docs/rules/design-rules.md` (web) and `docs/rules/infra-rules.md` (tests run in CI via `prod-ci.yml`; locally only typecheck/lint). SP02 builds first: keep its `data-track` attributes on `NewSessionChooser.tsx` and its page-view hook in `routes.tsx`; rebase on its versions and keep edits minimal. No new CI task needed: `prod-ci.yml` already runs tests on push/PR.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | API flag registry, doc model, cached service | none | done |
| 2 | Verified-email on `AuthUser` | none | done |
| 3 | `feature_disabled` error, `require_flag`, `GET /v1/me`, route gating | 1, 2 | done |
| 4 | Firestore rules test for `feature_flags` | none | done |
| 5 | Regenerate OpenAPI, contracts, web schema | 3 | done |
| 6 | Web `useFlags`, defaults, error message | 5 | done |
| 7 | Web gating: chooser card and `/interviews/new` | 6 | done |
| 8 | Reference docs | 3, 7 | done |

## Task 1 — API flag registry, doc model, cached service
What it is / what it means: the core of the flag system, with no HTTP surface yet. A flag is a Firestore doc `feature_flags/{name}` the owner edits by hand; code holds the defaults. (PRD R1, R2, R3, R5; Decisions 4, 5, 6, 7, 8, 10, 13.)
What changes at a high level: add `FLAG_DEFAULTS = {"ai_interview": True}` and `FEATURE_FLAGS_COLLECTION` to `utils/constants.py`; new `flags/` package with a tolerant `FlagDoc` (optional `enabled`, `users_on`, `users_off`; wrong types fall through; entries lowercased and stripped, non-strings ignored), a `FlagService` (per-flag 60 s lock-guarded `TTLCache` including missing and read-failed results, `evaluate`, `resolve_all`) and the explicit `MeFlags` model. Read failure logs a PHI-free `flag_read_failed` warning with the flag name only. Cache clock approach is the implementer's call.
Done when: tests under `api/tests/flags/` on the Firestore emulator prove the full precedence table (off beats on, either list beats `enabled`, `enabled` beats default, missing doc, fields, wrong types and no email fall through), hand-typed `Dr@X.org` matches, cache does one read within 60 s and re-reads after TTL, a read error returns the default and logs without email, an unknown flag name raises `KeyError`, and `MeFlags` keys equal `FLAG_DEFAULTS` keys.

## Task 2 — Verified-email on `AuthUser`
What it is / what it means: per-user overrides must only apply to callers whose address Firebase says is verified, so an unverified signup cannot claim someone else's override. No extra lookup. (PRD R4, Decision 1.)
What changes at a high level: `AuthUser` gains `email: str | None`. `Authenticator.authenticate` switches from `verify` to `verify_claims` and sets `email` to the token's `email` claim, stripped and lowercased, only when `email_verified` is true, else `None`. The email is never logged. Relay and other callers are otherwise untouched.
Done when: auth tests on the Auth emulator show a verified user gets the normalized email, an unverified user and a token with no email claim get `None`, existing auth tests still pass, and a log-capture assertion shows the email is not emitted.

## Task 3 — `feature_disabled` error, `require_flag`, `GET /v1/me`, route gating
What it is / what it means: the API actually enforces the flag and tells the web what is on. (PRD R6, R7, R9 API half, Architecture wiring; Decisions 3, 7.)
What changes at a high level: add `feature_disabled` to `ERROR_CODES` and a 403 description in `errors.py`. `flags/deps.py` provides `require_flag(name)` (depends on `current_user`, so 401 and `email_unverified` come first; off gives a generic 403 `feature_disabled` with no flag name or email) and a dependency to resolve the caller's flags. New `routes/me.py`: `getMe`, `current_user_unverified_ok`, returns `{flags: {...}}` with every registered flag, never 5xx on read failure, no `bind_session`. Build `FlagService` once in `create_app` as `app.state.flags` for non-relay modes only; register the me router; add `require_flag("ai_interview")` to `GET /v1/scenarios` and `POST /v1/interviews` only. `GET /interviews/{id}`, `POST .../end` and the `/v1/voice/{id}` websocket stay open.
Done when: emulator route tests (`tests/routes/test_me.py`, `test_voice.py` and the interview/scenario route tests) prove `/v1/me` returns defaults with no doc, reflects global off, a `users_on` entry and a `users_off` entry, works for an unverified user, and gives 401 without a token. With `ai_interview` off, scenarios and interview-create return 403 `feature_disabled` while get, end and the websocket still work for an existing interview; with the email in `users_on` they succeed. Any existing test asserting the 403 description or public contract is updated.

## Task 4 — Firestore rules test for `feature_flags`
What it is / what it means: proof that clients can never read or write flag docs; `firestore.rules` stays unchanged (default deny). (PRD R10.)
What changes at a high level: add a case to `onolys/firebase/tests/rules.test.mjs`.
Done when: the rules test asserts an authenticated and an unauthenticated client are both denied read and write on `feature_flags/ai_interview`, and it passes in CI.

## Task 5 — Regenerate OpenAPI, contracts, web schema
What it is / what it means: keep the generated contract in sync so the web gets typed flag names. (PRD R12, Decisions 4, 11.)
What changes at a high level: run `gen_contracts.py` to refresh `onolys/api/openapi.json` and `docs/contracts/public/`, then `npm run gen:api` for `schema.d.ts`. Fix tests only where they assert the changed 403 description.
Done when: the OpenAPI `--check` and `npm run check:api` pass, `schema.d.ts` exposes `MeFlags` and `getMe`, and the contract tests pass in CI.

## Task 6 — Web `useFlags`, defaults, error message
What it is / what it means: a single web hook that mirrors `/v1/me` for UX only; the API stays the enforcer. (PRD R8 hook half, R9 web half; Decisions 4, 9.)
What changes at a high level: add `FlagName = keyof Schemas["MeFlags"]` and `FLAG_DEFAULTS: Record<FlagName, boolean>` to `src/constants.ts`. New `features/flags/useFlags` reads `/v1/me` through TanStack Query (key `["me"]`, staleTime 60 s, `retry: false`) and returns code defaults while loading and on error. Add the `feature_disabled` message to `src/api/errors.ts`; wording must read sensibly alone in `ErrorCard` (this is what mid-session users see on a 403 from `/scenarios`, Decision 12).
Done when: vitest + msw tests under `web/tests/features/flags/` show defaults on `/me` error, values from `/me` on success, and the error-message mapping for `feature_disabled`; typecheck and lint are clean.

## Task 7 — Web gating: chooser card and `/interviews/new`
What it is / what it means: hide the AI interview entry points when the flag is off, without hiding existing data. (PRD R8 gating half; Decisions 2, 12.)
What changes at a high level: `NewSessionChooser` hides the whole AI-interview card when `ai_interview` is off (keep SP02's `data-track` attributes). New `RequireFlag` waits for the first `/me` result (existing spinner pattern), then renders the child or `<Navigate to="/new" replace>`; wrap `/interviews/new` in `routes.tsx` only. `/interviews/:id` stays ungated. Past interview badges, sessions and reports are untouched.
Done when: vitest + msw tests show the chooser hides the card when false and shows it when true, `/interviews/new` waits then redirects to `/new` when off and renders when on, `/interviews/:id` renders regardless, the sessions list still shows the AI interview badge when off, and a mid-session 403 `feature_disabled` on `NewInterviewPage` shows `ErrorCard` with the new message. Typecheck and lint are clean.

## Task 8 — Reference docs
What it is / what it means: document the new collection, endpoint, error and the owner's how-to. (PRD R11.)
What changes at a high level: per `docs/rules/docs-rules.md`, update `data-model.md` (collection row, doc shape, how to edit in the console), `public-api.md` (`/v1/me`, 403 `feature_disabled`, which interview routes are gated and which stay open) and `configuration.md` (flags live in Firestore, not env; 60 s cache; how to turn one off; keep SP02's additions). Update README/index files only if a page is added.
Done when: the docs link-check passes (`repo-docs-links`) and each page matches the shipped behaviour.

## Owner steps
None required to ship (defaults are on). Optional, in the Firebase console for staging and prod:
- Turn AI interview off globally: create `feature_flags/ai_interview` with `enabled: false`.
- Per user: add the lowercase email to array `users_on` (force on) or `users_off` (force off); if in both, off wins.
- Allow up to ~60 s per API instance. Manual check: creating the doc in staging hides the button within about a minute and POST returns 403; deleting the doc restores it.
