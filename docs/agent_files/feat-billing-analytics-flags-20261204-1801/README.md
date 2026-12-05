---
status: draft
summary: Index of three sub-project PRDs (cost report, prod GA4, feature flags) for branch feat/billing-analytics-flags, with locked decisions, consolidated open questions and owner tasks
date: 2026-12-04
---

# Billing, analytics, feature flags — design index

Brief and decision log: [brainstorm.md](brainstorm.md) (approved, locked).

| # | Sub-project | Folder | Scope (one line) | Depends on | Build order (01 → 02 → 03; no hard deps) |
|---|---|---|---|---|---|
| 01 | Cost report | [01-cost-report/](01-cost-report/PRD.md) | Local read-only uv script (no UI): 7 layered real-cost views (GCP billing export, Anthropic/OpenAI cost APIs, Firestore usage) for prod/staging/eval | none | 1st |
| 02 | GA4 on prod web | [02-ga4-prod/](02-ga4-prod/PRD.md) | PHI-safe gtag (templated page views, enum-only events, `data-track` clicks, hashed user id), consent banner, CSP, privacy rewrite, vendor/model-name scrub | none | 2nd |
| 03 | Feature flags | [03-feature-flags/](03-feature-flags/PRD.md) | Firestore `feature_flags/{name}` (global + per-email), `GET /v1/me`, `require_flag` 403, web `useFlags()`; first flag `ai_interview` (default on) | none | 3rd |

## Dependency note

No hard dependencies. Order only reduces merge conflicts. Files shared between 02 and 03:
- `NewSessionChooser.tsx`
- `routes.tsx`
- `NewInterviewPage.tsx`
- `InterviewPage.tsx`
- `docs/onolys/reference/configuration.md`

03 rebases on 02 and keeps the `data-track` attributes (`start_interview`, `new_session`) when wrapping or hiding. New 03 routes must be added to `ROUTES` (02's templating test fails otherwise). One branch, three sub-projects.

## Locked decisions

- Client = individual user, no orgs; price per user per month; also report per-session cost.
- Order billing → GA → flags (owner).
- Cost output = script (terminal table + CSV), windows `--since`/`--day`/`--month`; local read-only script only, no UI, Sheet or dashboard; off-the-shelf tools (Langfuse, Helicone, Vantage) rejected (transcript privacy).
- Real totals from provider billing (GCP export, Anthropic and OpenAI admin cost APIs); Firestore only splits $ per user/session; billing export assumed on, no fallback mode. Envs: prod, staging, eval. Averages only, no per-user rows.
- Cost report: failed runs counted in all totals and shown on their own line (count + $); per-session average per completed session (true cost of a useful session) and per attempted session. Interviews: own count, minutes and $ in every layer; `--scenario` takes interviews as a separate input, counted inside sessions (`interviews <= sessions`).
- GA loads only when `VITE_GA_MEASUREMENT_ID` set (prod deploy only); templated page views (query strings stripped except allowlisted `utm_*` and `ref`, all page views), named events, `data-track` clicks, enhanced measurement off; `user_id` = hash of uid.
- Cookie banner: tracking on by default, Accept/Decline, Decline remembered and stops GA.
- Privacy policy gets analytics/cookies section; no AI model/vendor or cloud vendor names anywhere user-visible ("third-party frontier AI model providers… contracts prohibit training", "cloud hosting provider"); the only vendor named is Google Analytics; policy date bumped. Hashed user id in GA confirmed OK with lawyer (owner), no GA user-deletion step.
- Flags in Firestore `feature_flags/{name}`: `enabled` + `users_on` / `users_off` email arrays (lowercased compare); precedence `users_off` > `users_on` (off wins if both) > global > code default; served by `GET /v1/me` (~60s API cache); web hides UI, API returns 403.
- `ai_interview` wired into UI + API, code default on, no seeding; gate `GET /scenarios` and `POST /interviews` only so in-progress interviews finish.
- Monthly caps and budget alerts deferred.

## Consolidated Risks / Open Questions

### Open
- None remain (all owner-answered 2026-12-04; see Resolved and Deferred below).

### [DEFERRED]
- 01: [DEFERRED] SKU/service mapping for `categories.toml`: fill from real export rows after the owner runs a few sessions and interviews; ship initial mapping and warn when uncategorized > 2%.
- 01: [DEFERRED] Splitting semi-variable infra (storage, logging, Cloud Run request CPU) from truly fixed; v1 divides all non-LLM/STT/voice $ by active users, overstating per-user cost at low volume.
- 01: [DEFERRED] No ruff/lint job covers `scripts/`.
- 02: [DEFERRED] API payloads (`report.models`, `run_info.provider`, `litellm_id`) carry model ids visible in devtools; changing needs contract change shared with eval.
- 02: [DEFERRED] Guard for LLM-generated report/tips text containing vendor names (tips config contains none).
- 03: [DEFERRED] Cross-check web `FLAG_DEFAULTS` equals API `FLAG_DEFAULTS` (needs shared generated artifact).
- 03: [DEFERRED] Admin UI; shorter TTL knob (`FLAG_CACHE_TTL_S`) if 60 s proves too slow.

### Resolved (notable)
- 01: each project is on its own billing account (verified 2026-12-04), so each dataset gets its own export; keep per-dataset table discovery + `project.id` filter + `--billing-dataset` override.
- 01 (owner, 2026-12-04): `--scenario` interviews are a separate input, counted inside sessions; `interviews <= sessions` enforced.
- 02 (owner, 2026-12-04): query allowlist `utm_*` + `ref` on all page views; no AI or cloud vendor named (only Google Analytics); hashed user id OK per lawyer, no GA user-deletion step.
- 03 (owner, 2026-12-04): map-key `.`/`@` question obsolete; storage is `users_on`/`users_off` arrays.
- 01 (owner, 2026-12-04): verify Anthropic/OpenAI API shapes and units against docs during implementation, warn when provider $ and Firestore estimate differ > 10x; Chirp 3 retry billing is the implementer's call (default weight by audio duration); eval Firestore uses the default database (verify in `eval/infra`); failed runs counted in all totals and on their own line (re-confirmed).
- 02 (owner, 2026-12-04): cleaned `page_location`/`page_title` passed explicitly on every event; enhanced measurement already turned off in GA admin (DebugView check after deploy); full documented GA4 host set added to CSP up front, post-deploy console check; tracking on by default (no EU customers, lawyer approved); first-view referrer = origin only; banner is the standard bottom-of-page cookie notice and Settings gets an inline on/off switch; analytics e2e runs nightly only.
- 03 (owner, 2026-12-04): verified-email rule uses the `email_verified` claim in the verified Firebase ID token (no extra lookup or store); overrides apply only when true, unverified callers get global/default, web only hides UI from `/v1/me`, API enforces `require_flag`. OpenAPI `403 feature_disabled`: regenerate, fix tests only if they assert wording. `require_flag` on `GET /scenarios` accepted, `ErrorCard` message must read sensibly. Cache clock injection is the implementer's call.

## Owner tasks

1. Enable billing export: done (datasets per env).
2. Create Anthropic Admin API key (and OpenAI admin key if used); store as `anthropic-admin-api-key` / `openai-admin-api-key` in project `onolys`.
3. GA4: property "onolys" (id 564391435) already linked to Firebase prod; use stream for web app onolys-app, measurement id G-GNVQV01G8F; turn off enhanced measurement and Google signals.

Further owner steps are listed in each PRD's Manual steps section (01: IAM grants, `--doctor` config fill, confirm export type; 02: GA admin settings, repo var, custom dimensions, DebugView check, lawyer sign-off; 03: none required).
