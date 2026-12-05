---
status: draft
summary: Firestore-backed feature flags (global + per-email override), GET /v1/me, require_flag on interview routes, web useFlags gating; first flag ai_interview (default on)
date: 2026-12-04
---
# PRD: Feature flags (SP03)

**Repo/branch:** onolys, `feat/billing-analytics-flags` (Phase 3 of 3)
**Depends on:** none (brief: `../brainstorm.md`, treated as locked). Order after SP02 only to reduce merge conflicts.
**Owns:**
- API: new `onolys/api/src/onolys_api/flags/` (registry, doc model, reader+cache, `require_flag`), `routes/me.py`; edits to `auth/deps.py`, `external/firebase_auth/verify.py` (no change expected, claims already returned), `routes/voice.py`, `app.py`, `utils/constants.py`, `utils/errors.py`.
- Web: `onolys/web/src/features/flags/` (`useFlags`, `RequireFlag`), `src/app/routes.tsx`, `src/constants.ts`, `src/api/errors.ts`, `features/dashboard/NewSessionChooser.tsx`.
- Generated: `onolys/api/openapi.json`, `docs/contracts/public/`, `onolys/web/src/api/schema.d.ts`.
- Rules tests: `onolys/firebase/tests/rules.test.mjs`. Docs: `data-model.md`, `public-api.md`, `configuration.md` (`docs/onolys/reference/`).
- **Shared with SP02:** `NewSessionChooser.tsx` (SP02 adds `data-track`; SP03 conditionally renders the interview card button) and `routes.tsx` (SP02 adds page-view hook near `Layout`; SP03 wraps one route). Keep edits minimal and rebase on SP02's version.

## TL;DR
Add a tiny flag system: Firestore `feature_flags/{name}` docs the owner edits by hand, a ~60 s in-memory cache in the API, `GET /v1/me` returning the caller's resolved flags, a `require_flag` dependency (403) on the AI-interview start routes, and a web `useFlags()` hook that hides the "Start AI Interview" button and redirects `/interviews/new` to `/new`. `ai_interview` defaults on in code, so nothing changes until the owner writes a doc.

## Problem
No way to hide or disable a feature globally or for one clinician without a deploy. The owner wants to ship the AI interview behind a switch and later gate other unfinished features per user. UI-only hiding is bypassable, so the API must enforce it.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| Per-flag global switch plus per-email override, flipped in the Firebase console, no deploy | Admin UI, flag-edit API, audit log |
| API enforces; web mirrors for UX | Percentage rollouts, targeting beyond email, A/B |
| Read failure or missing doc never breaks the app (code default) | Real-time push; staleness up to ~60 s is accepted |
| Typed flag names end to end (API registry to OpenAPI to web) | Gating the eval site (own allowlist, `eval/backend`) |
| Past interview badges, sessions and reports stay visible | Hiding existing data when a flag is off |
| Works in prod, staging, local emulator | Client-side Firestore access (rules stay deny) |

## Requirements
**R1 Data.** `feature_flags/{name}` = `{enabled: bool, users_on: [<email>], users_off: [<email>]}`. All fields optional; emails compared lowercased (lowercased and stripped on read as well as on the claim).
**R2 Precedence.** email in `users_off` -> off; else email in `users_on` -> on (in both: off wins); else `enabled` (bool); else code default. Missing doc, read error, wrong-typed field (non-list array field; non-string entries ignored): fall through to the next level. No email: skip the user level.
**R3 Registry.** Flag names and code defaults are one constant in `utils/constants.py` (`FLAG_DEFAULTS = {"ai_interview": True}`); collection name `FEATURE_FLAGS_COLLECTION`. Unknown names cannot be evaluated (type error + runtime `KeyError` in tests).
**R4 Email / verified rule.** Flag evaluation uses the `email_verified` claim already present in the Firebase ID token the API verifies on every request: no extra lookup, no separate verification store. `AuthUser` gains `email: str | None`: the token's `email` claim, `strip().lower()`, set **only when `email_verified` is true** (otherwise `None`). Per-user overrides (`users_on` / `users_off`) therefore apply only to callers whose token says `email_verified=true`; unverified callers get global/default only, so an unverified signup for someone else's address cannot claim their override. Never logged. The frontend only hides UI from `GET /v1/me`; it has no verification logic of its own. The backend still enforces `require_flag` on gated routes.
**R5 Cache.** Per Cloud Run instance, one entry per flag doc (including "missing" and "read failed"), TTL 60 s, lock-guarded (`cachetools.TTLCache`, same pattern as `Authenticator._seen`). A read costs at most one Firestore get per flag per instance per minute. Failure logs a PHI-free `flag_read_failed` warning with the flag name only.
**R6 `GET /v1/me`.** `operation_id getMe`, `current_user_unverified_ok`, returns `{flags: {ai_interview: bool}}` for the caller, all registered flags always present. No bind_session. Never 5xx on a flag read failure.
**R7 `require_flag(name)`.** FastAPI dependency factory; depends on `current_user` (so 401/`email_unverified` come first); off → `ApiError` 403 code `feature_disabled`, generic message, no flag or email in the body. Applied to `GET /v1/scenarios` and `POST /v1/interviews` only. Left open: `GET /interviews/{id}`, `POST /interviews/{id}/end`, `/v1/voice/{id}` websocket (in-progress interviews finish).
**R8 Web.** `useFlags()` reads cached `/v1/me` (TanStack Query, key `["me"]`, staleTime 60 s, `retry: false`); while loading and on error returns code defaults (`FLAG_DEFAULTS` typed `Record<FlagName, boolean>` in `constants.ts`, `FlagName = keyof Schemas["MeFlags"]`). `NewSessionChooser` hides the whole AI-interview card when off. `/interviews/new` is wrapped in `RequireFlag`: wait for the first `/me` result (spinner via existing pattern), then render or `<Navigate to="/new" replace>`. `/interviews/:id` stays ungated (matches API; in-progress calls finish). The web has no verification logic of its own: it only hides UI from the `/v1/me` result; the API enforces via `require_flag`. If `GET /scenarios` returns 403 `feature_disabled` mid-session, `NewInterviewPage` shows the `ErrorCard` with the R9 message, which must read sensibly on its own.
**R9 Errors.** Add `feature_disabled` to `ERROR_CODES`, the 403 description in `errors.py`, and a message in `web/src/api/errors.ts`.
**R10 Rules.** `firestore.rules` unchanged (default deny); add a rules test asserting client read/write of `feature_flags/*` is denied.
**R11 Docs.** `data-model.md` (collection row + shape + how to edit in console), `public-api.md` (`/v1/me`, 403 `feature_disabled`, which interview routes are gated), `configuration.md` (flags are Firestore not env; 60 s cache; how to turn one off), per docs rules 2-5, 9, and README/index updates if a page is added.
**R12 Contract.** Regenerate `openapi.json` + `docs/contracts/public` via `gen_contracts.py`, then `npm run gen:api` and `check:api`.

## Architecture
```
Firebase console edit ──> Firestore feature_flags/{name}
                               │ (Admin SDK, ≤1 get/flag/60s/instance)
Bearer token ─> Authenticator ─> AuthUser{uid,email?} ─> FlagService.evaluate(name, user)
                                          │                         │
                          GET /v1/me ─────┘                require_flag ─> 403
                               │
              web useFlags() ─> NewSessionChooser (hide) / RequireFlag (/interviews/new)
```
- **Package** `onolys_api/flags/` (coding rule 1): `docs.py` (`FlagDoc(Doc)` tolerant model with tolerant `users_on`/`users_off` list fields, raw-console pattern like `UserDoc.limits`), `service.py` (`FlagService(db, ttl, clock)`: `get(name)` cached read via `get_unowned_doc`-style helper, `evaluate(name, email)` pure precedence function, `resolve_all(email)`), `deps.py` (`require_flag`, `current_flags`). Built once in `create_app` as `app.state.flags` for non-relay modes only; the `voice` service mode (relay only) needs nothing and still authenticates via `Authenticator`.
- **Auth plumbing:** `Authenticator.authenticate` switches from `verify` to `verify_claims` and builds `AuthUser(uid, email)`; relay and routes unaffected otherwise.
- **Route registration:** `(me_routes.router, False)` in `_PUBLIC_ROUTERS`; `require_flag` added via `dependencies=[Depends(...)]` on the two interview-route decorators.
- **Typing:** `MeFlags(BaseModel)` with one explicit `bool` field per flag; a unit test asserts `MeFlags.model_fields == FLAG_DEFAULTS.keys()` so the registry cannot drift. OpenAPI then exposes `MeFlags` and web derives `FlagName`.
- **Cache semantics:** staleness up to 60 s per instance, so after an edit different instances may disagree briefly; fine for a hand-flipped switch. `GET /me` and `require_flag` share the same cache, so web and API agree within the window.
- **Query cache:** `AuthProvider` already calls `queryClient.clear()` on sign-in/out, so flags never leak across users. Web refetches on window focus once stale (default).

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Override only for verified email | Use the `email_verified` claim already in the verified Firebase ID token: `AuthUser.email` is null unless true; `users_on`/`users_off` apply only then, unverified callers get global/default; no extra lookup or verification store; frontend only hides UI from `/v1/me`; backend enforces `require_flag` | Trust claim always; separate verification store or lookup | Owner (2026-12-04): keep it simple. `/me` accepts unverified users; Firebase signup does not prove address ownership || 2 | Web gate scope | Gate `/interviews/new` only; `/interviews/:id` open | Gate both | API leaves GET/end/ws open so in-progress calls finish; gating `:id` would strand a live call |
| 3 | Gating error code | New 403 `feature_disabled` | Reuse `forbidden` | Distinct, testable, friendly web message |
| 4 | Flag typing | Explicit `MeFlags` model + drift test; web `FlagName` from schema | `dict[str,bool]` (untyped in TS); generate model dynamically (`create_model`) | Typed keys in web with one drift test; dynamic model risks odd OpenAPI |
| 5 | Cache | Per-flag `TTLCache`, errors/missing cached too, 60 s | Cache whole collection; no cache; shorter error TTL | Bounded reads, simple; outage behaviour is code default anyway |
| 6 | Email normalisation | Lowercase+strip array entries on read as well as claim | Trust console input | Hand-typed `Dr@X.org` still works |
| 7 | Service location | `flags/` feature package, built in `create_app` | Module-level global | Matches repo structure (rules 1, 8); testable via `app.state` |
| 8 | Test fakes | Firestore + Auth emulators, no in-memory fake | Fake flag store | Coding rules 9 and 17 |
| 9 | Web defaults duplicated in `constants.ts` | `Record<FlagName, boolean>` (compile error if a flag is added without one) | Fetch defaults from API | Needed when `/me` itself fails; rule 19 trade-off accepted |
| 10 | Per-user storage | Two arrays `users_on` / `users_off` of emails; off wins if an email is in both | `users: {email: bool}` map | Owner (2026-12-04): plain array values, no map-key `.`/`@` quirks; a both-lists conflict resolves to off |
| 11 | OpenAPI / error wording | Regenerate contracts; fix tests only if they assert the 403 description | Hand-edit | Owner (2026-12-04) |
| 12 | `GET /scenarios` gated | Accepted: mid-session flag-off shows the 403 card; `ErrorCard` message must read sensibly | Leave `/scenarios` open | Owner (2026-12-04) |
| 13 | Cache clock | Implementer's call during coding (`TTLCache(timer=...)` from `app.state.clock`, or patched timer) | Fix now | Owner (2026-12-04) |

## Manual steps
Owner only; none required to ship (defaults are on).
- To turn AI interview off globally: Firebase console, Firestore, create `feature_flags/ai_interview` with `enabled: false`.
- Per user: add the email (lowercase string, e.g. `someone@example.org`) to array `users_on` (force on) or `users_off` (force off). If an email is in both, off wins.
- Wait up to ~60 s per API instance. Same procedure in staging and prod projects.

## Risks / Open Questions
- [RESOLVED: use verified email only; unverified users get global/default] Override spoofing by unverified signup.
- [RESOLVED: cache errors/missing for 60 s] Read-cost amplification when Firestore is down.
- [RESOLVED: email change takes effect on next ID-token refresh, up to ~1 h; claim is lowercased] Email changes. Users with no email claim only get global/default.
- [RESOLVED: obsolete; storage is `users_on`/`users_off` arrays, no map keys (owner)] Firestore console behaviour for map keys containing `.` and `@` (e.g. `dr.lee@x.org`).
- [RESOLVED: regenerate; fix tests if they assert wording (owner)] OpenAPI shape of the `403 feature_disabled` enum addition: confirm `test_authenticated_operations_document_email_verification_failure` and `test_public_contract` need no changes beyond regeneration; adjust if they assert the 403 description.
- [RESOLVED: acceptable; ErrorCard message must read sensibly (owner)] Whether `require_flag` on `GET /scenarios` breaks `NewInterviewPage` mid-session when the owner flips the flag off (user sees 403 card). Accepted; confirm the `ErrorCard` message reads sensibly.
- [RESOLVED: implementer's call during coding (owner)] API cache clock injection: use `TTLCache(timer=...)` fed by `app.state.clock`, or accept real time and patch the timer in tests. Pick during implementation.
- [DEFERRED] Cross-check that web `FLAG_DEFAULTS` equals API `FLAG_DEFAULTS` (needs a shared generated artifact).
- [DEFERRED] Admin UI; shorter TTL knob (`FLAG_CACHE_TTL_S` env) if 60 s proves too slow.

## Acceptance Criteria
- **Unit (API):** precedence table (email in `users_off` -> off; in `users_on` -> on; in both -> off; either list beats `enabled`; enabled beats default; missing doc, missing fields, wrong types, no email, unknown email all resolve to the next level); array-entry lowercasing/stripping (hand-typed `Dr@X.org`); unverified email yields no override; cache hit does one read within 60 s and re-reads after TTL; read exception returns default and logs without email; `MeFlags` keys equal `FLAG_DEFAULTS` keys.
- **Route (Firestore + Auth emulators, `api/tests/routes/test_me.py`, `test_voice.py`):** `/v1/me` returns defaults with no doc, reflects global off, a `users_on` entry and a `users_off` entry, works for an unverified emulator user, 401 without token. With `ai_interview` off: `GET /scenarios` and `POST /interviews` return 403 `feature_disabled`; `GET /interviews/{id}`, `POST .../end` and the websocket still work for an existing interview; with the email in `users_on` the routes succeed.
- **Rules:** client read/write of `feature_flags/ai_interview` denied.
- **Web (vitest + msw):** `useFlags` returns code defaults on `/me` error; chooser hides the interview card when `ai_interview` false and shows it when true; `/interviews/new` waits, then redirects to `/new` when off and renders when on; `/interviews/:id` renders regardless; sessions list still shows the AI interview badge when off.
- `check:api` and the OpenAPI `--check` pass; docs updated and link check passes; typecheck/lint clean locally, tests run in CI per infra rule 2.
- Manual: creating `feature_flags/ai_interview {enabled:false}` in staging hides the button within about a minute and POST returns 403; deleting the doc restores it.
