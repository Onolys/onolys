---
status: draft
summary: PHI-safe GA4 on prod web only (templated page views, enum-only named events, data-track clicks, hashed user id) with consent banner, CSP change, privacy-policy rewrite and AI vendor/model-name scrub
date: 2026-12-04
---

# PRD: SP02 GA4 on prod web, consent, privacy scrub

Repo/branch: onolys, `feat/billing-analytics-flags` · Depends on: none (Phase 2; order SP01 → SP02 → SP03) · Owns: `onolys/web/src/app/analytics/**` (new), `onolys/web/firebase.json` CSP, `config.ts`, `.env.example`, `prod-deploy-prod.yml` GA var, `features/legal/*`, Settings analytics section, event wiring lines, tests, docs. Locked inputs: `../brainstorm.md` (Decision log, Builder-check table, Design §2).

## TL;DR
- Raw `gtag.js`, loaded dynamically only when `VITE_GA_MEASUREMENT_ID` is a valid `G-…` id (prod deploy only). No id: no script, no banner, no requests, no cookies.
- PHI safety is structural: only literals from a typed catalogue (`events.ts`) can leave the browser. Page views use the route template (`/sessions/:id`), never the real path; only allowlisted query params (`utm_*`, `ref`) pass, every other param is stripped.
- Banner until answered; tracking on by default; Decline/revoke = `ga-disable-<id>` + consent denied + delete `_ga*` cookies. Choice in localStorage.
- CSP adds exact GA hosts in the single source `firebase.json`; staging derivation unaffected; eval inherits `script-src`/`img-src` (not `connect-src`).
- Privacy policy gets an Analytics and cookies section; no AI vendor, model or cloud vendor named ("third-party frontier AI model providers", "cloud hosting provider"); Google Analytics is the only vendor named.

## Problem
No product analytics exist. The owner needs deep usage insight (screens, steps, clicks per pseudonymous user) without leaking PHI (session titles, change goals, transcripts, file names, ids). Current CSP blocks GA; the privacy policy has no analytics text and names Gemini, Anthropic and Claude, which the lawyer wants gone. `[verified: grep -rniE 'claude|anthropic|gemini|openai|gpt|sonnet|chirp|vertex' onolys/web/src → only PrivacyPolicy.tsx:27,28,52; no analytics code; firebase.json script-src 'self' https://apis.google.com]`

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| GA4 on prod only; any GA failure is a silent no-op | GA in staging/eval/dev; GTM; `firebase/analytics`; ads, Google signals, remarketing |
| Full event catalogue below, enum-only params | Session replay, heatmaps, autocapture, enhanced measurement (owner sets off) |
| Consent banner + Settings toggle; legal text updated | EU-grade opt-in (locked: default on) |
| AI vendor/model and cloud vendor names gone from everything user-visible (only Google Analytics named) | Scrubbing internal docs, infra, logs, engine prompts |

## Requirements
**R1 Loader / config.** `config.ts` adds `gaMeasurementId()` (re-reads env per call, for `vi.stubEnv`); valid only if `/^G-[A-Z0-9]{6,}$/`, else treated as unset. `.env.example` documents it. `prod-deploy-prod.yml` build-web env gets `VITE_GA_MEASUREMENT_ID: ${{ vars.PROD_VITE_GA_MEASUREMENT_ID }}`, NOT added to the required-vars loop. Staging workflow untouched.

**R2 Page views.** `send_page_view:false`; one `page_view` per pathname change from a `<AnalyticsEffects/>` component mounted in `Layout` (own effect, deps `[pathname]`, not Layout's existing `[pathname,status]` effect). Skip `/` (redirect), `/auth/action`; wait for auth `phase !== "loading"`; defer ~100 ms and cancel on the next pathname so guard redirects (`/new` → `/login?next=`) count once. Search/hash-only changes never fire. Params: `page_location = origin + template + allowlisted query`, `page_path = template` (no query), `page_title = titleForPath(pathname)` (fixed text), `page_referrer = ""` for in-app, referrer origin only for the first view. Same values set via `config` at init and `gtag('set')` per navigation so auto events (`first_visit`, `session_start`, `user_engagement`) never carry the real URL. As a safety net (config-level values may not override auto events), the cleaned `page_location` and `page_title` are also passed explicitly as params on every event sent through `track`, and with every `page_view`. **Query allowlist** (every page view, not only the first): keep `utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content`, `utm_id` and `ref`; strip every other param (`oobCode`, `next`, `from`, etc.). `/` is still not sent as its own view, so if its redirect drops the query, the allowlisted params of the entry URL are carried onto the first counted view.

**R3 Route template.** `routeTemplate(pathname)`: match against `Object.values(ROUTES)` minus home and `*` using `matchPath(end:true)`, static patterns before dynamic (so `/sessions/new` beats `/sessions/:id`); no match → `/not-found` (a raw 404 path is never sent). Path ids stay templated; query handling is the R2 allowlist (`allowedQuery(search)` in `routeTemplate.ts`).

**R4 Events.** `track(name, params)` is typed by the catalogue; at runtime: unknown name → no-op; unknown param → dropped; value not in its enum → dropped (or `other` where the enum has it); free strings never pass. Every sent event also carries the cleaned `page_location`/`page_title` (R2). Single send queue (`queue = queue.then(send)`) so events wait for the uid hash.

**R5 `data-track`.** One delegated `click` listener (capture, on `document`) reads `closest('[data-track]')`; value must be in `CLICK_TARGETS`, else ignored; sends `ui_click {target}`. Attribute goes on the interactive element itself (or a wrapping `<span>` for `@ds` pieces we cannot edit, e.g. `ThemeToggle`).

**R6 Identity.** `user_id = hex(SHA-256("onolys-ga:" + uid))` via `crypto.subtle` (async; secure context only). Set with `gtag('set',{user_id})` when ready, cleared (`undefined`) on sign-out. No `crypto.subtle` → no user_id. Never send email, uid, names.

**R7 Consent.** localStorage key `onolys-analytics-consent` = `accepted|declined`; absent = unanswered (tracking on). All storage access in try/catch with in-memory fallback. Banner (the standard bottom-of-page cookie notice, shown until answered; `role="region"`, "Accept"/"Decline", link to `/privacy`, no focus steal, no inline `style` attrs: CSP `style-src 'self'`) shows when id is set and unanswered. Settings gets a Privacy section with a simple inline on/off switch (single boolean, no modal) plus status text, so users can change their mind later. Default-on is final: no EU customers, lawyer approved (owner). Decline/revoke: `window['ga-disable-<id>']=true`, `gtag('consent','update',{analytics_storage:'denied'})`, clear user_id, delete every `_ga*` cookie on host and parent-domain candidates (`app.onolys.com`, `.onolys.com`, path `/`), send nothing about it. Declined at boot: do not load the script at all. Re-enable in Settings: load if needed, flag off, consent granted, fire a page_view, send `consent_accept {source}`. `storage` event syncs other tabs. At init: `gtag('consent','default',{analytics_storage:'granted',ad_storage:'denied',ad_user_data:'denied',ad_personalization:'denied'})`; `config` with `allow_google_signals:false, allow_ad_personalization_signals:false`.

**R8 CSP** (`onolys/web/firebase.json`, keep `"; "` format, no `unsafe-inline`/`unsafe-eval`): `script-src` += `https://www.googletagmanager.com`; `connect-src` += `https://www.googletagmanager.com https://*.google-analytics.com https://*.analytics.google.com`; `img-src` += `https://*.google-analytics.com https://*.analytics.google.com`. The implementer adds the full documented GA4 host set up front, including regional hosts and `stats.g.doubleclick.net` where Google's docs list them as needed, rather than waiting for console errors; the owner still does the post-deploy console check (Manual step 4).

**R9 Privacy + scrub.** The only vendor named in user-visible text is Google Analytics (owner OK'd); no AI vendor, model or cloud vendor. `PrivacyPolicy.tsx`: (a) interview bullet → "streamed to a third-party AI provider"; (b) providers list → "Our cloud hosting provider: sign-in, database, file storage and speech-to-text" + "Third-party frontier AI model providers read your transcript to produce coding and tips. Our contracts with them prohibit using your data to train their models."; (c) new "Analytics and cookies" section (what: named pages, steps, clicks, device/browser/approx. location, a one-way hashed account id; never email, names, session titles, goals, file names, transcripts or ids; who: Google Analytics, cookies `_ga`, `_ga_*`; on by default, Accept/Decline banner, change in Settings, Decline stops collection and deletes cookies; no ads, no Google signals; local storage items: sign-in, theme, this choice); (d) bump date. `LegalPage` takes an `updated` prop so Terms keeps its own date (see Decisions 12). Add a permanent guard test (below) so names cannot return; legal pages must also not contain `google cloud` or `firebase`.

**R10 Docs.** `docs/onolys/reference/configuration.md` (var + `PROD_VITE_GA_MEASUREMENT_ID`), `reference/infra.md` (CSP hosts), new `docs/onolys/implementation/web-analytics.md` (catalogue, consent, how to add an event; Audience line) indexed in its folder README and `docs/README.md` (docs-rules 7, 10), `onolys/web/README.md`, `tests/e2e/README.md` (new project, counts). Per docs-rules: state current behaviour only.

## Event catalogue
Names ≤40 chars snake_case; avoid GA reserved (`click`, `session_start`, `ga_`/`google_`/`firebase_` prefixes). `reason` enum (shared): `invalid_credentials|email_in_use|weak_password|popup_closed|network|upstream|cap_reached|invalid_file|other`; mapped from `AuthError` codes / API error `code` through one table, else `other`.

| Event | Fired where | Params (enum) |
|---|---|---|
| `page_view` | `AnalyticsEffects` in Layout | templated location/path/title |
| `sign_up` | `withAnalytics(AuthService).signUp` resolve | `method`: email |
| `login` | decorator `signIn` / `signInWithGoogle` resolve | `method`: email\|google |
| `auth_error` | decorator, any rejected auth call | `step`: sign_up\|login\|google\|password_reset\|verification_email; `reason` |
| `password_reset_requested`, `verification_email_sent`, `logout` | decorator | none |
| `email_verified` | `AnalyticsEffects`, phase unverified→verified | none |
| `ui_click` | `data-track` listener | `target` ∈ `start_interview`, `new_session`, `upload_different`, `interview_begin`, `coded_transcript_open`, `footer_privacy`, `footer_terms`, `footer_contact`, `footer_sample`, `theme_toggle` |
| `session_create` | `NewSessionPage.tsx` submit mutation | `kind`: recording\|transcript; `outcome`: success\|error; `reason` |
| `coding_start`, `coding_retry`, `session_cancel` | `SessionPage.tsx` run / retry / cancel mutations | `outcome`; `reason` |
| `session_delete` | `DeleteSession.tsx` | `outcome`; `reason` |
| `speaker_confirm` | `SpeakerGate.tsx` confirm | `outcome` (never the label) |
| `report_section_view` | `ReportSections.tsx`, IntersectionObserver, once per section per page | `section`: glance\|feedback\|counts\|transcript |
| `interview_create` | `NewInterviewPage.tsx` start mutation | `outcome`; `reason` |
| `interview_finish` | `InterviewPage.tsx` finish / discard mutations | `action`: evaluate\|discard; `outcome` |
| `consent_accept` | consent store | `source`: banner\|settings |
| `app_error` | `ErrorBoundary`, `RouteError` | `kind`: render\|route |

Cheap clicks (account-menu, nav, sessions list rows) are covered by page views. Event-scoped params to register as custom dimensions: `target, method, step, reason, outcome, kind, action, section, source`.

## Architecture
```
src/app/analytics/
  gtag.ts          only file touching script tag, window.gtag/dataLayer, ga-disable, cookies
  consent.ts       store (useSyncExternalStore), localStorage, purge, cross-tab sync
  events.ts        catalogue: EVENTS, CLICK_TARGETS, REASONS + types (single source)
  track.ts         track(), sanitize, send queue, data-track listener
  routeTemplate.ts  userId.ts  withAnalytics.ts  AnalyticsEffects.tsx  ConsentBanner.tsx  index.ts
```
Flow: `main.tsx` calls `initAnalytics()` (sync; no-op without id; installs click listener) → `createAuthService` returns `withAnalytics(service)` → `Layout` renders `<AnalyticsEffects/>` (page views, identify, email_verified) and `<ConsentBanner/>`. Feature code imports only `track`. Auth events live in the app-layer decorator because `@ds/auth` is shared with eval and must not import analytics; this is also why `tests/design-system/privacy.test.ts` (scans only `src/design-system/`) stays green.

CSP derivation: `release_target.py` rewrites only the voice origin regex, so staging gets the same header. `hosting_release.py` `eval_policy` overrides `connect-src`/`media-src` only, so eval inherits the new `script-src` and `img-src` hosts (harmless, no id) but NOT GA `connect-src`. `vite.config.ts` preview reads `firebase.json`, so the e2e `csp` project follows automatically.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | GA client | Raw gtag.js, dynamic script | `firebase/analytics`; GTM | Fewer deps, no Installations calls, no inline script; `firebase.ts` config untouched |
| 2 | Param safety | Typed catalogue + runtime allowlist | Free-form `track(name, obj)` | PHI leak impossible by construction |
| 3 | Clicks | One `ui_click{target}` | Event per button | Few custom dimensions |
| 4 | Template source | `ROUTES` + `matchPath` | Router `matchRoutes` | `routes.tsx` imports Layout → circular; mirrors `routeTitle.tsx` |
| 5 | Auth events | Decorator in `createAuthService.ts` | Edit `@ds/auth` | `@ds` shared with eval |
| 6 | Hash | SHA-256 + salt prefix, SubtleCrypto, queue | JS hash lib | Rule 17; async handled by send queue |
| 7 | Consent default | Granted until answered (locked) | Opt-in | Locked; revoke = `ga-disable` + consent update |
| 8 | Banner scope | Only when id set | Always | Refinement: no cookie banner where nothing is tracked |
| 9 | Hard off | `ga-disable-<id>` + no script at boot if declined | consent update only | Consent mode still pings cookieless |
| 10 | Eval CSP | Inherit `script-src`/`img-src` | Hard-code eval overrides | Rule 19 (one source); `test_hosting_release.py` expected string updated |
| 11 | Banner layout | Fixed bottom bar | In-flow above footer | Visible until answered; no overlay on modals |
| 12 | Legal dates | `updated` prop per page; Privacy new date, Terms unchanged | Bump both | Avoid dating an unchanged Terms |
| 13 | Scrub guard | Test over web src + API user-message tables; legal pages also checked for cloud vendor names | One-off edit | Names cannot return |
| 14 | Query strings | Allowlist: keep `utm_*` (`utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content`, `utm_id`) and `ref` on `page_location`, strip every other param, on all page views | Strip all query strings; allow `utm_*` on first view only | Owner (2026-12-04): keeps campaign attribution; PHI-bearing params (`oobCode`, `next`, `from`) stay out |
| 15 | Vendor naming in user-visible text | Name no AI vendor/model and no cloud vendor ("third-party frontier AI model providers", "cloud hosting provider"); only Google Analytics named | Keep naming Google Cloud and Firebase | Owner (2026-12-04), per lawyer preference; GA must be named for disclosure |
| 16 | Explicit page params | Pass cleaned `page_location`/`page_title` on every event in addition to `config`/`set` | Rely on config-level values only | Owner (2026-12-04): safety net so auto events never carry a raw URL |
| 17 | Banner and Settings | Standard bottom-of-page cookie notice until answered; inline on/off switch in Settings | Modal toggle | Owner (2026-12-04): users can change their mind later |
| 18 | Analytics e2e CI | Nightly only, not PR smoke | In PR smoke | Owner (2026-12-04): keeps PR CI under the 5-min rule |
| 19 | First-view referrer | Referrer origin only | Blank | Owner (2026-12-04) |

## Manual steps (owner)
1. GA admin, stream for onolys-app: enhanced measurement OFF (incl. page changes on history events; done by owner 2026-12-04), Google signals OFF, event retention 14 months, data-sharing toggles off.
2. Confirm repo var `PROD_VITE_GA_MEASUREMENT_ID=G-GNVQV01G8F`.
3. Register event-scoped custom dimensions (list above).
4. After first prod deploy: GA DebugView and browser console check (page_location templated, no CSP violations, cookies `_ga*` deleted on Decline).
5. Lawyer sign-off on final privacy wording.
6. Optional: internal-traffic filter for owner devices.

## Risks / Open Questions
- [RESOLVED: pass cleaned page_location/page_title explicitly on every event as safety net (owner)] Do config-level `page_location`/`page_title` override auto events (`first_visit`, `session_start`)? Verify in DebugView; fallback pass explicitly on every `track` and `set`.
- [RESOLVED: owner turned it off in GA admin 2026-12-04; DebugView check after deploy] Enhanced measurement left on emits history-change page views with raw URLs. Mitigation: manual step 1 + DebugView check; cannot be disabled from code.
- [RESOLVED: implementer adds the full documented GA4 host set to CSP up front (incl. region hosts / stats.g.doubleclick.net if documented as needed); post-deploy console check (owner)] Real GA hosts beyond the locked list (e.g. `stats.g.doubleclick.net`, `www.google.com`) may be needed; CSP has no report-uri, so check console post-deploy; stub e2e cannot catch this.
- [RESOLVED: tracking on by default; no EU customers; lawyer approved (owner)] Default-on consent may not satisfy EU law if EU users arrive (locked; switch is one condition in `consent.ts`).
- [RESOLVED: allowlist `utm_*` + `ref` on all page views, strip every other param (owner)] UTM campaign attribution lost (query stripped); default: accept. Alternative: allow `utm_*` on first view.
- [RESOLVED: referrer origin only (owner)] First-view `page_referrer` = referrer origin only (default) vs blank.
- [RESOLVED: consent banner is the standard bottom-of-page cookie notice shown until answered; Settings also gets a simple inline on/off switch so users can change their mind later (owner)] Settings toggle inline (default; single boolean) vs modal per design-rule 2.
- [RESOLVED: run in nightly only, not PR smoke (owner)] Analytics e2e project (own build with a dummy id, port 4174, stubbed gtag.js/collect) adds CI time vs 5-min rule; default full suite + nightly, not PR smoke.
- [RESOLVED: name no AI or cloud vendor ("third-party frontier AI model providers", "cloud hosting provider"); only Google Analytics named (owner)] Keep naming "Google Cloud and Firebase" and "Google Analytics" in the policy (needed for disclosure) vs lawyer preference.
- [RESOLVED: owner confirmed with lawyer this is OK; no GA user-deletion step needed (owner)] Hash is pseudonymous personal data; account-deletion requests need a GA user-deletion step.
- [DEFERRED] API payloads (`report.models`, `run_info.provider`, `litellm_id`) carry model ids visible in devtools; not UI text; changing needs contract change shared with eval.
- [DEFERRED] Guard for LLM-generated report/tips text containing vendor names (tips config contains none: `grep config/ → fixture JSON only`).
- [RESOLVED: no change needed] API error messages: `tasks/errors.py` maps to stable codes "without exposing provider text"; only user-facing tables need the guard.
- [RESOLVED: correction to brief] Eval does not inherit GA `connect-src` (overridden entirely); only `script-src`/`img-src`.
- [RESOLVED: silent no-op] Ad blockers, script load error, missing `crypto.subtle`, storage exceptions.

## Shared files with other sub-projects
- `NewSessionChooser.tsx` (SP03 gates the interview card): `data-track="start_interview"` goes on the `<Link>` inside `Button asChild`, `data-track="new_session"` on the upload Link; SP03 must keep them when wrapping or hiding. SP02 lands first.
- `routes.tsx`: SP02 does not edit it (templates come from `constants.ts` `ROUTES`); new SP03 routes must be added to `ROUTES` (the templating test fails otherwise).
- `NewInterviewPage.tsx` / `InterviewPage.tsx`: both SPs add lines; keep edits to distinct hunks.
- `docs/onolys/reference/configuration.md`: both SPs append.

## Acceptance Criteria
1. Build without id: zero requests to googletagmanager/google-analytics, no script tag, no banner, no `_ga*` cookies (unit + e2e on `e2e` and `csp` projects).
2. With id: script is `https://www.googletagmanager.com/gtag/js?id=<id>`; every dataLayer entry for hostile inputs (ids, emails, titles) contains only catalogue values.
3. `routeTemplate` covers every `ROUTES` entry; `/sessions/abc123/reports/2?x=1` → `/sessions/:id/reports/:version`; `/auth/action?oobCode=x` is never sent (no page_view, no `oobCode` in any request); `/?utm_source=a&ref=b&next=c` sends `utm_source` and `ref` only (`next` stripped) on its first counted page view; one page_view per navigation incl. StrictMode and guard redirects.
4. Decline: no further sends, `_ga*` cookies gone, no script on next boot; Accept/Settings toggle restore; choice survives reload; works with storage throwing.
5. `hosting.test.ts` asserts GA URLs allowed per directive and no `unsafe-inline`/`unsafe-eval`; `test_hosting_release.py` expected eval string updated and asserts no GA host in eval `connect-src`; `test_release_target.py` still passes.
6. Analytics e2e project (stubbed network; runs in the nightly workflow only, not in PR smoke) shows zero CSP violations, banner flow works, templated `page_location` after visiting a real report.
7. Privacy page contains the Analytics and cookies section, new date; guard test finds no `claude|anthropic|gemini|openai|gpt|sonnet|chirp|vertex` in web UI source (excluding generated `*.d.ts`) or API user-message tables, and legal pages contain no `google cloud|firebase` (Google Analytics is the only vendor named); legal tests updated.
8. Prod workflow passes the var and does not require it; docs updated and indexed; typecheck/lint clean (tests run in CI per infra-rules 2).
