---
status: approved
summary: Cost reporting script, prod-only GA4 with consent, and Firestore-backed feature flags for Onolys
date: 2026-12-04
---

# Brainstorm: billing numbers, analytics, feature flags

## TL;DR
Three independent tracks, built in this order: (1) a read-only `cost_report` script that pulls real spend (GCP billing export, Anthropic/OpenAI cost APIs) plus per-session usage from Firestore, to price a per-user monthly plan; (2) Google Analytics 4 on the prod web app only, with templated page views, named events, `data-track` clicks, hashed user id, and a cookie banner (on by default, Decline turns it off); (3) feature flags in Firestore (`feature_flags/{name}`: global `enabled` + per-email overrides), served by a new `GET /v1/me` and enforced in web and API. First flag: `ai_interview`, globally on, wired in, so it can be turned off later without a deploy.

## Problem
The owner wants to start selling Onolys to individual clinicians on a monthly per-user price. To price it they need real numbers: what each session, user and month costs, across all providers, and how cost grows with users and usage. They also need product insight (what users open and click) and a way to gate unfinished features (AI practice interview) per user without deploys.

Current state (verified from repo):
- No org/tenant concept; the unit is Firebase `uid`; `users/{uid}` holds limits. Client = user.
- Prod LLM = Anthropic Claude Sonnet 5.5 (`onolys/infra/prod/routes.yaml`); per-run tokens and `cost_usd` already stored in `sessions/*/runs/*.run_info.usage`.
- STT = Google Chirp 3 (per audio minute, max 20 min). AI interview = Gemini Live on Vertex (per audio token, max ~10 min), then becomes a normal session.
- Fixed costs: API min 1 instance, scheduler sweep every 15 min, logging, storage (no lifecycle, grows forever).
- Firestore rules deny client reads except `session_status`; no `/me` endpoint in product API.
- No analytics anywhere; CSP in `onolys/web/firebase.json` would block GA; privacy policy names Gemini and Anthropic Claude and says nothing about analytics.
- No feature-flag code; eval has an email allowlist (`ALLOWED_EMAILS`).
- Prod project `onolys` has no BigQuery datasets yet (billing export not enabled).

## Decision log

| Decision | Alternative rejected | Why |
|---|---|---|
| Client = individual user; no orgs | Org/tenant model | Owner: selling to individuals now |
| Price = monthly per user; also report per-session cost | Pay per session | Owner |
| Order: billing → GA → flags | Flags first (my default) | Owner |
| Cost output = script (terminal table + CSV), time windows `--since Nh/Nd`, `--day`, `--month` | Google Sheet, Looker dashboard | Owner chose script; Sheet dropped in cut pass |
| Real totals from provider billing: GCP billing export (BigQuery), Anthropic Usage & Cost API (Admin key), OpenAI Costs API (admin key) | Firestore-only estimates | Owner wants real console numbers; Firestore only for per-user/session split |
| Providers covered: Anthropic, OpenAI, Gemini (all GCP-billed Gemini incl. Vertex Gemini Live), plus all GCP services | Anthropic only | Owner: may turn on ChatGPT/Gemini later |
| Environments covered: prod, staging, eval (`--env`), eval includes its Firestore per-run costs | Prod only; eval totals only | Owner |
| Assume billing export is enabled; no fallback mode | Firestore-only fallback until enabled | Owner will enable today |
| Off-the-shelf tools (Langfuse, Helicone, Vantage) not used | Adopt one | Mine: prompts contain transcripts (privacy), extra service, totals-only for FinOps SaaS |
| Show measured and design-estimate per-session cost side by side | Measured only | Owner: prod data is thin |
| Scenario calculator (users × sessions × interviews → cost, price at margin, worst case at daily caps) | None | Owner |
| GA only when `VITE_GA_MEASUREMENT_ID` set (prod deploy only) | Runtime env check | Owner (default) |
| Track: templated page views (no ids; query stripped except allowlisted `utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content`, `utm_id` and `ref`, on all page views; skip `/auth/action`), named step events, `data-track` clicks, enhanced measurement off | Autocapture; stripping all query strings (superseded 2026-12-04) | Owner (default); avoids leaking titles/goals/transcripts; owner added the utm_*/ref allowlist to keep campaign attribution |
| `user_id` = hash of uid; GA's own cookie keeps the browser id | Also store hashed uid locally pre-login | Owner chose (a) |
| Cookie banner: tracking on by default, Accept/Decline, Decline remembered and stops GA | Opt-in (off until Accept) | Owner |
| Privacy policy: add analytics/cookies section; name no AI models, AI vendors or cloud vendors ("third-party frontier AI model providers… contracts prohibit training on your data"; "cloud hosting provider"); only Google Analytics named; scrub model names anywhere user-visible | Keep vendor names (incl. Google Cloud and Firebase) | Owner, per lawyer; owner confirmed no-training is true; owner OK'd naming Google Analytics only (2026-12-04) |
| Flags in Firestore `feature_flags/{name}`: `enabled` (bool, global) + `users_on` / `users_off` arrays of emails (lowercased compare). `users_off` > `users_on` (off wins if both) > global > default | Remote Config, uid keys; `users: {email: bool}` map (superseded 2026-12-04) | Owner (default); emails are typeable by hand; owner chose arrays 2026-12-04 |
| Flags served by API `GET /v1/me` → `{flags}`; API caches ~60s; web hides UI and API returns 403 on gated routes | UI-only hiding | Owner chose (b) |
| `ai_interview` flag created, wired into UI + API, set `enabled: true` globally, no user overrides — nothing hidden today | Hide now; or don't wire | Owner; wired via code default = on, so no seeding needed |
| Monthly caps, budget alerts deferred | Build now | Owner |

## Design

### 1. Cost report (`scripts/cost_report.py`, uv, read-only)
- CLI: `--env prod|eval|all` (default prod), one window of `--since 24h|7d`, `--day YYYY-MM-DD`, `--month YYYY-MM`; `--csv PATH`; `--scenario users=50,sessions=20,interviews=10,margin=70`.
- Sources:
  - GCP billing export (BigQuery, dataset `billing_export`) → actual $ by project and service (Cloud Run, Speech-to-Text, Vertex AI/Gemini, Gemini API, Storage, Firestore, Logging…).
  - Anthropic Usage & Cost Analytics API (Admin API key) → actual Claude $ by day/model (and workspace/key if separated per env).
  - OpenAI Costs API (admin key) → actual $; skipped with a note when no key.
  - Firestore (per env project) → per session: run `usage` (tokens, `cost_usd`), audio minutes, interview seconds, uid.
- Attribution: variable $ per session (LLM + STT + voice) from Firestore usage, scaled so provider totals match the real bill; remaining $ = fixed, spread over active users.
- Output (no per-specific-user rows anywhere; averages only), in this order, each layer shown before anything built on it:
  1. Usage counts: users (total signed up, active in window), sessions, runs, interviews, audio minutes (STT), interview minutes (voice), LLM calls and tokens (input, output, cache read, cache write) by provider/model.
  2. Raw bill by provider and service, straight from billing (GCP export rows, Anthropic, OpenAI), with usage quantity and $ (e.g. "Speech-to-Text: 412 min, $6.59").
  3. Unit costs: $/audio minute, $/interview minute, effective $/1M tokens, $/run.
  4. Per-session average: variable only, then variable + fixed.
  5. Per-active-user average for the window and normalized to a month: variable only, then variable + fixed (platform/base infra).
  6. Fixed/base infra listed on its own (what it is, $).
  7. Design estimate next to measured; scenario table.
- Credentials: owner's gcloud ADC; Anthropic/OpenAI admin keys from env vars or Secret Manager.

### 2. GA4 (prod web)
- Analytics module loads gtag dynamically only when measurement id present and consent not declined; every failure is a silent no-op.
- Page views from `Layout` route changes with templated path; named events via `track(name, enumParams)`; one global click listener for `data-track`.
- Never send email, uid, titles, goals, file names, transcript/report text, session ids, request ids.
- Cookie banner component; consent stored in localStorage.
- CSP additions for googletagmanager.com and google-analytics.com in `onolys/web/firebase.json` (single source; keep `"; "` directive format) + CSP tests.
- Prod deploy passes `PROD_VITE_GA_MEASUREMENT_ID`.
- Privacy policy + user-visible model-name scrub.

### 3. Feature flags
- Firestore `feature_flags/{name}` `{enabled: bool, users_on: [emails], users_off: [emails]}`; client rules stay deny.
- API: flags service with ~60s in-memory cache; `GET /v1/me` returns `{flags: {name: bool}}` for the caller; `require_flag(name)` dependency → 403.
- Web: `useFlags()` from `/v1/me`; gated UI hidden; gated routes redirect to `/new`.
- `ai_interview`: gate "Start AI Interview" on `/new`, `/interviews/*` routes, interview API endpoints. Seed `enabled: true`.
- OpenAPI regen (`npm run gen:api`).

## Builder-check resolutions (my calls unless noted)

| Question | Resolution |
|---|---|
| Script home | `scripts/cost_report/cost_report.py` as a standalone uv script with PEP 723 inline deps (google-cloud-bigquery, google-cloud-firestore, httpx); not a workspace member; README in that folder |
| STT cost per session | Real Speech-to-Text $ from billing export, split across sessions by recording duration (`sessions/{sid}/recordings/*` duration) |
| Gemini Live cost per interview | Real Vertex AI $ from billing export, split by `interviews/{id}.duration_s`; interview linked to its session via `session_id` |
| Billing export location | One dataset per env, owner-created: `onolys.onolys_prod_billing`, `onolys-staging.onolys_staging_billing`, `onolys-eval.onolys_eval_billing`. Script picks dataset by `--env` and also filters `project.id`. Tables may take up to a day to appear after enabling |
| Active user | uid with ≥1 session or interview created in the window |
| Fixed cost split | All billed $ not attributed as variable ÷ active users |
| Design estimate | Constants in the script: 20 min audio, ~40k input / ~4k output tokens per run, 10 min interview, daily caps from `onolys/api` config defaults (`SESSION_CAP_DAY`, `AI_CAP_DAY`); printed with source |
| Envs | `--env prod|staging|eval|all`. Prod: full breakdown (layers 1-7). Eval: layers 1-3 plus eval Firestore — the eval backend already stores per-cell `usage` and `usage_cost_usd` (`eval/backend/src/onolys_eval_backend/eval_cells.py:67-71`), so show cost per eval run, per model, and average per transcript, raw totals before averages. Staging: full breakdown (layers 1-7) like prod, reading the staging project's own Firestore (separate database, same schema as prod) |
| Admin keys | Not in Secret Manager today (only normal `anthropic-api-key-<env>` / `openai-api-key-<env>`). Owner stores org-level admin keys once in project `onolys` as secrets `anthropic-admin-api-key` and `openai-admin-api-key`; script reads them via owner gcloud creds (env var override `ANTHROPIC_ADMIN_API_KEY` / `OPENAI_ADMIN_API_KEY`). Per-env split: owner has one Anthropic workspace and one OpenAI project/workspace per env; script groups provider cost by workspace and maps workspace → env via a small config (workspace ids filled in once). |
| GA CSP | Add `https://www.googletagmanager.com` to `script-src` and `connect-src`; `https://*.google-analytics.com https://*.analytics.google.com` to `connect-src` and `img-src`; no `unsafe-inline` (gtag loaded as external script, config via JS). Eval inherits the hosts: accepted, harmless (no id there) |
| GA code location | `onolys/web/src/app/analytics/` (not `@ds`, so eval web is untouched) |
| Event list | Defined in the GA PRD from the main flows (auth, `/new` chooser, upload/session create, run, report sections, tips, interview, delete, settings) |
| Consent | Banner shown on every page until answered; choice in localStorage; Settings page has an analytics toggle to change it; Decline/revoke sets consent denied and deletes `_ga*` cookies |
| Scrub scope | Everything a user can see: web UI, legal pages, API error messages, engine-generated report text. Internal docs/infra untouched. Privacy "last updated" date bumped |
| Flag email source | Verified `email` claim from the Firebase ID token (plumb into `AuthUser`), lowercased |
| Flag defaults | Each flag has a code default; missing doc or read error → code default. `ai_interview` code default = on. No seeding needed; owner adds the doc only to change behaviour |
| Interview gating | Gate `GET /scenarios` and `POST /interviews`; leave `GET /interviews/{id}`, `/end`, and the voice websocket open so in-progress interviews finish; past "AI interview" badges and their sessions/reports stay visible |
| `/v1/me` auth | Works for unverified users too (`current_user_unverified_ok`) |
| Web loading | `useFlags()` uses cached `/v1/me`; on error use code defaults; gated routes wait for flags before redirecting |
| Docs | Update `docs/onolys/reference/data-model.md`, `public-api.md`, `configuration.md` per docs rules |
| PR shape | One branch, three sub-projects in order billing → GA → flags |

## Goals, non-goals, anti-goals
- Goals: owner can run one command and see real $ per session/user/month for prod and eval; prod GA shows screens, steps, clicks per (hashed) user; flags flip per user or globally without deploy.
- Non-goals: orgs/teams, payments/Stripe, monthly caps, budget alerts, admin UI, Google Sheet/dashboards, GA in staging/eval, Jev billing.
- Anti-goals: any PHI or free text in GA; a GA or flag-read failure breaking the app; vendor/model names visible to users; script that writes to prod.

## Open risks
- Billing export only starts from enable date; first month partial.
- Firestore `cost_usd` uses LiteLLM price map; cache pricing may be off (`onolys/infra/prices.yaml` says "no cache surcharge"). Mitigated by scaling to real totals.
- Few prod sessions → noisy averages; design estimate shown alongside.
- GA cookie banner/consent may not satisfy EU law if EU users arrive.

## Owner tasks
1. ~~Enable billing export~~ done (datasets per env).
2. Create Anthropic Admin API key (and OpenAI admin key if used).
3. GA4: property "onolys" (id 564391435) already linked to Firebase prod; use stream for web app onolys-app, measurement id G-GNVQV01G8F; turn off enhanced measurement and Google signals.
