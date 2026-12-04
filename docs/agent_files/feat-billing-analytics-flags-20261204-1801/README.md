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

### [OPEN]
- 01: [OPEN] Real service and SKU descriptions for Speech-to-Text, Vertex Gemini Live (audio tokens) and Gemini API unseen; fill `categories.toml` from first export rows; warn when `other` > 2% of cost.
- 01: [OPEN] Verify at implementation: Anthropic `cost_report` / `usage_report/messages` shapes, amount units (cents vs USD), `group_by` workspace, daily-only buckets; OpenAI `organization/costs` `group_by` project. Guard: warn when provider $ and Firestore estimate differ by >10x.
- 01: [OPEN] Whether Chirp 3 bills retried transcription twice; default weight is duration only (retry cost amortized).
- 01: [OPEN] Eval Firestore database id (default assumed); verify in `eval/infra`.
- 02: [OPEN] Do config-level `page_location`/`page_title` override auto events (`first_visit`, `session_start`)? Verify in DebugView; fallback pass explicitly on every `track` and `set`.
- 02: [OPEN] Enhanced measurement left on emits history-change page views with raw URLs. Mitigation: owner manual step + DebugView check; cannot be disabled from code.
- 02: [OPEN] Real GA hosts beyond locked list (e.g. `stats.g.doubleclick.net`, `www.google.com`) may be needed; CSP has no report-uri, check console post-deploy; stub e2e cannot catch this.
- 02: [OPEN] Default-on consent may not satisfy EU law if EU users arrive (locked; switch is one condition in `consent.ts`).
- 02: [OPEN] First-view `page_referrer` = referrer origin only (default) vs blank.
- 02: [OPEN] Settings toggle inline (default; single boolean) vs modal per design-rule 2.
- 02: [OPEN] Analytics e2e project (own build, dummy id, port 4174, stubbed gtag.js/collect) adds CI time vs 5-min rule; default full suite + nightly, not PR smoke.
- 03: [OPEN] OpenAPI shape of `403 feature_disabled` enum addition: confirm `test_authenticated_operations_document_email_verification_failure` and `test_public_contract` need only regeneration; adjust if they assert the 403 description.
- 03: [OPEN] Whether `require_flag` on `GET /scenarios` breaks `NewInterviewPage` mid-session when flag flipped off (user sees 403 card). Accepted; confirm `ErrorCard` message reads sensibly.
- 03: [OPEN] API cache clock injection: `TTLCache(timer=...)` fed by `app.state.clock`, or real time with patched timer in tests. Pick during implementation.

### [DEFERRED]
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

## Owner tasks

1. Enable billing export: done (datasets per env).
2. Create Anthropic Admin API key (and OpenAI admin key if used); store as `anthropic-admin-api-key` / `openai-admin-api-key` in project `onolys`.
3. GA4: property "onolys" (id 564391435) already linked to Firebase prod; use stream for web app onolys-app, measurement id G-GNVQV01G8F; turn off enhanced measurement and Google signals.

Further owner steps are listed in each PRD's Manual steps section (01: IAM grants, `--doctor` config fill, confirm export type; 02: GA admin settings, repo var, custom dimensions, DebugView check, lawyer sign-off; 03: none required).
