---
status: draft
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
| Environments covered: prod and eval (`--env prod|eval|all`) | Prod only | Owner |
| Assume billing export is enabled; no fallback mode | Firestore-only fallback until enabled | Owner will enable today |
| Off-the-shelf tools (Langfuse, Helicone, Vantage) not used | Adopt one | Mine: prompts contain transcripts (privacy), extra service, totals-only for FinOps SaaS |
| Show measured and design-estimate per-session cost side by side | Measured only | Owner: prod data is thin |
| Scenario calculator (users × sessions × interviews → cost, price at margin, worst case at daily caps) | None | Owner |
| GA only when `VITE_GA_MEASUREMENT_ID` set (prod deploy only) | Runtime env check | Owner (default) |
| Track: templated page views (no ids, no query, skip `/auth/action`), named step events, `data-track` clicks, enhanced measurement off | Autocapture | Owner (default); avoids leaking titles/goals/transcripts |
| `user_id` = hash of uid; GA's own cookie keeps the browser id | Also store hashed uid locally pre-login | Owner chose (a) |
| Cookie banner: tracking on by default, Accept/Decline, Decline remembered and stops GA | Opt-in (off until Accept) | Owner |
| Privacy policy: add analytics/cookies section; name no AI models or vendors ("frontier AI model providers… contracts prohibit training on your data"); scrub model names anywhere user-visible | Keep vendor names | Owner, per lawyer; owner confirmed no-training is true |
| Flags in Firestore `feature_flags/{name}`: `enabled` (bool, global) + `users` map keyed by lowercased email → bool. User entry > global > default | Remote Config, uid keys | Owner (default); emails are typeable by hand |
| Flags served by API `GET /v1/me` → `{flags}`; API caches ~60s; web hides UI and API returns 403 on gated routes | UI-only hiding | Owner chose (b) |
| `ai_interview` flag created, wired into UI + API, set `enabled: true` globally, no user overrides — nothing hidden today | Hide now; or don't wire | Owner |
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
- Output: totals by provider/service; $/session avg/p50/p90; $/user/month avg/max; fixed vs variable; measured vs design estimate; scenario table. Eval: totals by provider/service (no per-user).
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
- Firestore `feature_flags/{name}` `{enabled: bool, users: {email: bool}}`; client rules stay deny.
- API: flags service with ~60s in-memory cache; `GET /v1/me` returns `{flags: {name: bool}}` for the caller; `require_flag(name)` dependency → 403.
- Web: `useFlags()` from `/v1/me`; gated UI hidden; gated routes redirect to `/new`.
- `ai_interview`: gate "Start AI Interview" on `/new`, `/interviews/*` routes, interview API endpoints. Seed `enabled: true`.
- OpenAPI regen (`npm run gen:api`).

## Goals, non-goals, anti-goals
- Goals: owner can run one command and see real $ per session/user/month for prod and eval; prod GA shows screens, steps, clicks per (hashed) user; flags flip per user or globally without deploy.
- Non-goals: orgs/teams, payments/Stripe, monthly caps, budget alerts, admin UI, Google Sheet/dashboards, GA in staging/eval, Jev billing.
- Anti-goals: any PHI or free text in GA; a GA or flag-read failure breaking the app; vendor/model names visible to users; script that writes to prod.

## Open risks
- Anthropic/OpenAI cost APIs report by workspace/key: if prod and eval share one key, env split is impossible. Cheapest test: check whether prod and eval use separate keys/workspaces; if not, create one per env.
- Billing export only starts from enable date; first month partial.
- Firestore `cost_usd` uses LiteLLM price map; cache pricing may be off (`onolys/infra/prices.yaml` says "no cache surcharge"). Mitigated by scaling to real totals.
- Few prod sessions → noisy averages; design estimate shown alongside.
- GA cookie banner/consent may not satisfy EU law if EU users arrive.

## Owner tasks
1. Enable GCP billing export (standard usage cost) → BigQuery dataset `billing_export`.
2. Create Anthropic Admin API key (and OpenAI admin key if used).
3. Create GA4 property, turn off enhanced measurement, provide measurement id (GitHub var `PROD_VITE_GA_MEASUREMENT_ID`).
