---
status: draft
summary: 12 tasks to ship PHI-safe GA4 on prod web only, with consent banner and Settings switch, CSP hosts, privacy-policy rewrite with vendor scrub, nightly-only analytics e2e and docs
date: 2026-12-04
---
# Tasks: SP02 GA4 on prod web, consent, privacy scrub
Source of truth: `PRD.md` in this folder (all `[RESOLVED]` items binding, no `[OPEN]` items). Tests are mandatory in every task. Per infra-rules 2, unit/e2e suites run in CI after push; locally only typecheck and lint. The analytics e2e runs in the nightly workflow only (Decision 18), never in PR smoke or the main-push e2e. Follow `docs/rules/coding-rules.md`, `design-rules.md` (UI tasks) and `infra-rules.md` (CI/CSP tasks).

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Config id reader, env docs, prod deploy var | none | todo |
| 2 | CSP hosts in single source | none | todo |
| 3 | Event catalogue and route templating | none | todo |
| 4 | Consent store and gtag loader | 1, 3 | todo |
| 5 | `track` pipeline, hashed user id, click listener | 3, 4 | todo |
| 6 | Page views, init and Layout mounting | 3, 4, 5 | todo |
| 7 | Auth analytics decorator | 5 | todo |
| 8 | Consent banner and Settings switch | 4 | todo |
| 9 | Event wiring and `data-track` attributes | 5, 6 | todo |
| 10 | Privacy policy rewrite and vendor scrub guard | none | todo |
| 11 | Analytics e2e project (nightly only) | 6, 8, 9, 2 | todo |
| 12 | Docs and READMEs | 1-11 | todo |

## Task 1 — Config id reader, env docs, prod deploy var
What it is / what it means: the single switch that turns analytics on. A valid `G-…` id means analytics exists; anything else means it does not exist at all (R1).
What changes at a high level: `config.ts` gets `gaMeasurementId()` that re-reads env per call and returns the id only if it matches `/^G-[A-Z0-9]{6,}$/`, otherwise unset. `.env.example` documents the var. `prod-deploy-prod.yml` build-web env passes `VITE_GA_MEASUREMENT_ID` from `vars.PROD_VITE_GA_MEASUREMENT_ID`, and it is NOT added to the required-vars loop. Staging workflow untouched.
Done when: `config.test.ts` cases (valid, malformed, empty, undefined, re-read after `vi.stubEnv`) pass; a workflow check/actionlint shows the var is passed and not required (AC8); typecheck/lint clean.

## Task 2 — CSP hosts in single source
What it is / what it means: lets the browser talk to Google Analytics without loosening the policy (R8, Decision 10).
What changes at a high level: in `onolys/web/firebase.json` keep the `"; "` format and add to `script-src` the googletagmanager host, to `connect-src` googletagmanager plus `*.google-analytics.com` and `*.analytics.google.com`, to `img-src` the two analytics wildcards. Add up front the other hosts Google's GA4 docs list (regional hosts, `stats.g.doubleclick.net`) rather than waiting for console errors. No `unsafe-inline`/`unsafe-eval`. Update the expected eval string in `scripts/ci/tests/test_hosting_release.py`.
Done when: `hosting.test.ts` asserts each GA URL is allowed per directive and no unsafe keywords; `test_hosting_release.py` passes with the new eval string and asserts no GA host in eval `connect-src`; `test_release_target.py` still passes (AC5).

## Task 3 — Event catalogue and route templating
What it is / what it means: the PHI guarantee in code. Only literals from one typed catalogue can ever leave the browser, and page paths are always the route template, never the real URL (R3, R4 catalogue, Decisions 2, 3, 4, 14).
What changes at a high level: new `src/app/analytics/events.ts` holding `EVENTS`, `CLICK_TARGETS`, `REASONS` and their types, exactly per the PRD catalogue (snake_case, no reserved GA names). New `routeTemplate.ts`: `routeTemplate(pathname)` matching `ROUTES` (minus home and `*`) with `matchPath(end:true)`, static before dynamic, unmatched becomes `/not-found`; `allowedQuery(search)` keeps only `utm_source/medium/campaign/term/content/id` and `ref`.
Done when: tests cover every `ROUTES` entry (fails if a new route lacks a template), `/sessions/new` beats `/sessions/:id`, `/sessions/abc123/reports/2?x=1` becomes `/sessions/:id/reports/:version`, unknown path becomes `/not-found`, and `allowedQuery` keeps `utm_source`/`ref` and strips `next`, `oobCode`, `from` (AC3).

## Task 4 — Consent store and gtag loader
What it is / what it means: the only code that touches the GA script, `dataLayer`, `ga-disable` and cookies, plus the persisted Accept/Decline choice (R1 loader, R7, Decisions 1, 7, 8, 9).
What changes at a high level: `gtag.ts` dynamically loads `https://www.googletagmanager.com/gtag/js?id=<id>` only when an id is set and consent is not declined; sets `send_page_view:false`, consent defaults (analytics granted, ad signals denied) and `config` with Google signals/ad personalization off. `consent.ts` is a `useSyncExternalStore` store over localStorage key `onolys-analytics-consent` (`accepted|declined|unanswered`) with try/catch plus in-memory fallback and `storage`-event cross-tab sync. Decline/revoke sets `ga-disable-<id>`, consent denied, clears user id, deletes `_ga*` cookies on host and parent-domain candidates. Re-enable loads if needed and sends `consent_accept {source}` through `track` (wired in Task 5).
Done when: unit tests prove no id means no script/cookies/requests (AC1 unit half), declined at boot loads no script, decline purges cookies and stops sends, re-enable restores, choice survives reload, storage throwing still works, other-tab sync (AC4).

## Task 5 — `track` pipeline, hashed user id, click listener
What it is / what it means: the single door events go through, sanitized at runtime, plus pseudonymous identity and delegated click tracking (R4, R5, R6, Decisions 2, 6, 16).
What changes at a high level: `track(name, params)` typed by the catalogue; unknown name is a no-op, unknown params dropped, non-enum values dropped or mapped to `other`, free strings never pass; every sent event carries the cleaned `page_location`/`page_title`; one send queue so events wait for the user-id hash. `userId.ts` computes `hex(SHA-256("onolys-ga:" + uid))` via `crypto.subtle`, sets/clears `user_id`, and sends none without `crypto.subtle`. One capture-phase `document` click listener reads `closest('[data-track]')`, accepts only `CLICK_TARGETS`, sends `ui_click {target}`. `index.ts` exports `initAnalytics()` and `track`.
Done when: tests feed hostile inputs (ids, emails, titles, extra params) and assert every `dataLayer` entry holds only catalogue values (AC2), page params present on every event, user id is the hash and cleared on sign-out, unknown `data-track` ignored, no-id build sends nothing.

## Task 6 — Page views, init and Layout mounting
What it is / what it means: exactly one templated `page_view` per real navigation, and no raw URL on any auto event (R2, Decisions 14, 16, 19).
What changes at a high level: `AnalyticsEffects.tsx` mounted in `Layout` with its own `[pathname]` effect: skips `/` and `/auth/action`, waits for auth not loading, defers about 100 ms and cancels on the next pathname so guard redirects count once, ignores search/hash-only changes. Sends `page_location` (origin + template + allowlisted query), `page_path`, fixed-text `page_title` via `titleForPath`, referrer blank in-app and origin-only on the first view; carries entry-URL allowlisted params from `/` onto the first counted view; values set via `config` at init and `gtag('set')` per navigation. Also fires `email_verified` on unverified-to-verified and identifies the user. `main.tsx` calls `initAnalytics()`.
Done when: tests cover StrictMode double-mount, guard redirect (`/new` to `/login?next=`) counted once, `/auth/action?oobCode=x` never sent, `/?utm_source=a&ref=b&next=c` first view carries `utm_source` and `ref` only, first-view referrer origin, `email_verified` once (AC3).

## Task 7 — Auth analytics decorator
What it is / what it means: auth events recorded in the app layer because `@ds/auth` is shared with eval and must not import analytics (Decision 5).
What changes at a high level: `withAnalytics(service)` in `src/app/analytics` wraps the auth service returned by `createAuthService`, emitting `sign_up`, `login` (email/google), `auth_error {step, reason}` on any rejection, `password_reset_requested`, `verification_email_sent`, `logout`. One table maps `AuthError` codes to the shared `reason` enum, else `other`. The auth call result and errors pass through unchanged.
Done when: tests per method for success and failure paths, reason mapping incl. unknown to `other`, no email/uid in any payload, behaviour unchanged for callers; `tests/design-system/privacy.test.ts` still green; `createAuthService.test.ts` updated.

## Task 8 — Consent banner and Settings switch
What it is / what it means: the visible way to accept, decline and later change mind (R7, Decisions 8, 11, 17).
What changes at a high level: `ConsentBanner.tsx` in `Layout`: fixed bottom bar, `role="region"`, Accept and Decline buttons, link to `/privacy`, no focus steal, no inline `style` (CSP), shown only when an id is set and the choice is unanswered. Settings gains a Privacy section with a simple inline on/off switch plus status text (no modal). Follow `design-rules.md`; reuse design-system pieces.
Done when: component tests prove banner hidden without id and after an answer, Accept/Decline set the store, Settings switch reflects and changes state, accessibility roles/labels present, banner does not steal focus; `Settings.test.tsx` updated (AC4).

## Task 9 — Event wiring and `data-track` attributes
What it is / what it means: connect the catalogue to the screens, one-line call sites only (event table, R5, "Shared files").
What changes at a high level: add `track` calls and enum params at the listed sites (`NewSessionPage`, `SessionPage` run/retry/cancel, `DeleteSession`, `SpeakerGate`, `ReportSections` once-per-section observer, `NewInterviewPage`, `InterviewPage`, `ErrorBoundary`, `RouteError`). Add `data-track` to the interactive element itself (a wrapping `<span>` for `ThemeToggle`): `start_interview` on the `<Link>` inside `Button asChild` and `new_session` on the upload Link in `NewSessionChooser.tsx`, plus `upload_different`, `interview_begin`, `coded_transcript_open`, footer links, `theme_toggle`. Keep edits in small distinct hunks; SP03 builds after and must keep attributes. Do not edit `routes.tsx`.
Done when: per-site tests assert the event name, enum-only params (never labels, titles, ids) and outcome/reason on success and error, section views fire once, each click target maps to a catalogue value; existing feature tests still pass.

## Task 10 — Privacy policy rewrite and vendor scrub guard
What it is / what it means: user-visible legal text matches what we collect, and names only Google Analytics as a vendor (R9, Decisions 12, 13, 15).
What changes at a high level: `PrivacyPolicy.tsx`: interview bullet becomes "streamed to a third-party AI provider"; providers list becomes "Our cloud hosting provider: sign-in, database, file storage and speech-to-text" plus "Third-party frontier AI model providers read your transcript to produce coding and tips. Our contracts with them prohibit using your data to train their models."; new "Analytics and cookies" section with the PRD content (what, who, cookies `_ga`/`_ga_*`, on by default, banner, Settings, Decline stops collection and deletes cookies, no ads/signals, local-storage items); new date. `LegalPage` takes an `updated` prop so Terms keeps its date. Add a permanent guard test over web UI source (excluding `*.d.ts`) and API user-message tables for `claude|anthropic|gemini|openai|gpt|sonnet|chirp|vertex`; legal pages also checked for `google cloud|firebase`.
Done when: updated `legal.test.tsx` and the guard test pass (AC7); Terms date unchanged; guard fails if a banned name is reintroduced.

## Task 11 — Analytics e2e project (nightly only)
What it is / what it means: browser-level proof with stubbed Google network, kept out of PR and main-push CI to respect the 5-minute rule (Decision 18, AC1, AC6, infra-rules 1).
What changes at a high level: a separate Playwright config (own production build with a dummy `G-…` id, port 4174, stubbed `gtag.js` and collect endpoints), NOT added to the default config's projects, so default and smoke runs never pick it up. A new job in `prod-nightly.yml` runs it. Specs: banner flow (Accept, Decline, reload), zero CSP violations, `page_location` templated after visiting a real report, decline removes `_ga*`. The existing `e2e`/`csp` specs gain a cheap no-id assertion (no GA requests, banner or cookies).
Done when: nightly job passes in CI via manual dispatch/push check; PR smoke and main e2e unchanged in duration; assertions above all present.

## Task 12 — Docs and READMEs
What it is / what it means: current-behaviour docs per `docs/rules/docs-rules.md` (R10).
What changes at a high level: `docs/onolys/reference/configuration.md` (var plus `PROD_VITE_GA_MEASUREMENT_ID`; SP03 appends separately), `reference/infra.md` (CSP hosts), new `docs/onolys/implementation/web-analytics.md` (catalogue, consent, how to add an event, Audience line) indexed in its folder README and `docs/README.md`, `onolys/web/README.md`, `tests/e2e/README.md` (new project, counts).
Done when: docs links check (`repo-docs-links`) passes, new doc indexed, descriptions state current behaviour only, typecheck/lint clean (AC8).

## Owner steps
From PRD Manual steps (not agent work): 1) GA stream for onolys-app: enhanced measurement OFF (done 2026-12-04), Google signals OFF, retention 14 months, data-sharing toggles off. 2) Confirm repo var `PROD_VITE_GA_MEASUREMENT_ID=G-GNVQV01G8F`. 3) Register custom dimensions `target, method, step, reason, outcome, kind, action, section, source`. 4) After first prod deploy: DebugView and console check (templated `page_location`, no CSP violations, `_ga*` deleted on Decline). 5) Lawyer sign-off on final privacy wording. 6) Optional internal-traffic filter for owner devices.
