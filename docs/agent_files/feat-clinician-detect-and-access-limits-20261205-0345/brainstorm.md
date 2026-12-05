---
status: approved
summary: Clinician auto-detect, monthly caps, run queue, access flags, tips/UI tidy, credits alert — 8 small PRs
date: 2026-12-05
---

# Brainstorm: clinician auto-detect + access and limits

## TL;DR
Remove the manual "who is the clinician" step: one LLM call on the first 10 turns picks the clinician and the run starts on its own (Claude in prod; frontier models + Jev compared in eval as a separate metric). Alongside: monthly caps (upload 10, interview 5) charged at the submit/start click, held sessions wait and auto-start, an email allowlist and per-coding-type flag built on the existing Firestore feature flags, tips trimmed to 3 in the product, and an immediate alert for provider-credit errors. Shipped as 8 small PRs so each is easy to review. No dead code, no legacy compat (product is not public yet).

## Problem
Owner (sole operator, pre-launch) wants: fewer clicks per session, limits that match a monthly plan, sessions that never stall waiting on a button, control over who can use the product and which coding types, and to be told immediately when provider credits run out.

## Decision log
| # | Decision | Alternative rejected | Why | By |
|---|---|---|---|---|
| 1 | 8 separate PRs in the order below | One big PR / 4 PRs | Easy to review and track | Owner |
| 2 | Always auto-confirm the detected clinician; delete the speaker picker (web SpeakerGate, GET /speakers, POST /speakers/confirm) entirely | Confidence threshold; picker as fallback | Owner will measure in eval and remove the feature if it fails; picker would be dead code | Owner |
| 3 | Detection failure = session fails like any system failure (transient errors retried via Cloud Tasks; permanent → failed, unit refunded) | Fall back to picker | Picker is removed | Claude |
| 4 | Detection input: short explanation of the setting + first 10 turns, then ask about a speaker's first line: clinician or client? 2 speakers always | Whole transcript | Cheap, enough signal | Owner |
| 5 | Detection is its own small call after transcription; does not share the coding prompt cache | Reuse coding warm-up cache | Different prompt prefix; roles don't exist yet | Owner |
| 6 | Prod uses Claude (existing prod route). Eval compares frontier models + Jev (Jev via `ctx.llm.decide` with choices clinician/client) | Frontier only | Jev's decide() takes free-form choices and returns probabilities | Owner (verified by Claude) |
| 7 | Eval scores detection on dataset transcripts with role labels hidden, against manifest `clinician_labels`; separate from coding metrics | Score from audio | Datasets hold no audio | Owner |
| 8 | Uploaded transcripts whose every turn already has a role skip detection (existing `inferred_clinician_speaker`) | Always detect | Already known | Claude |
| 9 | Remove `speaker_confirmed` flag and "Confirm speaker" timeline step; a non-null `clinician_speaker` is the signal | Keep flag | No dead code | Claude |
| 10 | Caps: calendar month UTC only. Upload (coding) 10/month, interview 5/month. Delete day caps and day windows completely (no unused week/day settings) | Keep day/week unset | No dead code; easy to re-add | Owner |
| 11 | Two independent limits. An interview's own coding run never counts toward the upload limit (keeps today's `counted=False` exemption) | Shared pool | Owner | Owner |
| 12 | Upload charged at the submit click (upload/transcript submit), interview at the start click | Charge at run start (today) | Owner | Owner |
| 13 | Refund upload unit on system failure anywhere before the report, on `speakers_not_separated`, and on detection failure. User cancel/delete after submit = no refund | Today's cancel-state rules | Simple, owner's rule | Claude (owner approved default) |
| 14 | Interview: keep refund when ended/abandoned under `AI_ABANDON_COUNT_SECONDS`; remove the max-3-refunds-per-day cap | Keep cap | Owner | Owner |
| 15 | Keep 1 active run per user. Held session shows status "Waiting" (chip + timeline line), Start button removed, auto-starts when the user's other run is released (finish/fail/cancel); 15-min sweep as backup. Wait stays excluded from elapsed (already true via `waited_ms`) | Manual Start | Owner | Owner |
| 16 | Allowlist = feature flag `app_access` (Firestore `feature_flags/app_access` = `{enabled: true, memberOf: [emails]}`; flag model simplified per SP03 Decision 10). Anyone can still sign in; not-listed users see a "You don't have access yet" page and the API refuses them | Secret like eval; Identity Platform blocking function | Reuse existing flags, minimal | Owner |
| 17 | Per-coding-type flag `coding_miti` (default on) gates session create/run; chooser hides upload options when off; if all types off, chooser shows "No session types available. Contact us." Future types get their own flag | Multi-valued setting | Flags are boolean | Owner |
| 18 | Tips: engine keeps 7 (`keep` 5→7 in every pipeline.yaml that has it, incl. `tips.validate` in oneshot-single; proposal cap `MAX_TIPS_PROPOSED` already 7). New pipeline setting `show: 3` next to `keep`; the product serves only the first `show` tips (model ranks best-first), applied wherever the product serves the report; eval ignores `show` and shows all kept tips | keep: 3 | Owner | Owner |
| 19 | Remove the "N utterances, M from the practitioner. Each code shows the reason it was given." line in report section and coded-transcript dialog; keep the button | — | Owner | Owner |
| 20 | Provider credit/billing errors get their own internal code `provider_credits_exhausted` (permanent, not retried; user still sees the generic "Something went wrong"; unit refunded). One new prod alert policy whose log filter lists the immediate-alert codes; adding a code later = one line in `alerts.tf`. Uses the existing email channel | App-side `alert: immediate` field + list | One list in one place | Owner |
| 21 | "Waiting" is a new session state (`queued` in API, shown as "Waiting"); time in it adds to `waited_ms` so it stays out of elapsed | awaiting_input + flag | Clear state | Claude |
| 22 | Any run release (finish, fail, cancel, delete, compensate) auto-starts the user's oldest queued session; 15-min sweep is backup. Retries that hit the 1-active-run limit also queue instead of 429 | Only finish triggers | No stalls | Claude |
| 23 | Remove `POST /sessions/{id}/runs` (manual start) entirely; product has no re-run (already 409 `rating_final` once a report exists). `POST /sessions/{id}/retry` after failure stays free (existing max 3). Re-runs live only in eval | Keep endpoint | Dead once auto-start lands | Owner |
| 24 | Cap checked at submit; over cap = submit refused (429 `monthly_cap_reached`, renamed from `daily_cap_reached`; same for interview `interview_cap_reached` text "this month"). A session is never held for cap; remove cap-hold UI | Hold for cap | Simpler | Claude |
| 25 | "Submit" = audio upload complete and transcript upload; interview = create. Unit is spent at submit even if the session then queues | — | — | Claude |
| 26 | Failure after the report is published (e.g. `tips_failed`) = no refund; tips failure never blocks the report (already true: report publishes with `tips_failed`) | Refund | Report delivered | Owner |
| 27 | Day caps, day overrides, `usage/{uid}_{date}` code deleted; old Firestore docs ignored; breaking API/OpenAPI/contract changes accepted (incl. removing `speaker_confirmed`); no migrations | Migrate | Not public | Owner |
| 28 | Interview abandon refund (<`AI_ABANDON_COUNT_SECONDS`) has no per-day or per-month cap; abuse accepted | Cap refunds | Allowlist limits users | Owner |
| 29 | Detection: engine public function with prompt in protocol config (`onolys/engine/src/onolys_engine/config/protocols/miti-4.2.1/`), called by the API transcribe handler after `check_transcript`. Asks about the first speaker in turn order; fewer than 10 turns → use all. Uses the session's preset, cheap tier; cost via existing metrics. Saves `clinician_detection` {speaker, model} on the session doc for spot-checks | Pipeline step | Runs before roles exist | Claude |
| 30 | Skip detection only when every turn already has a role. Eval coding runs keep manifest labels; eval detection is its own job | — | — | Claude |
| 31 | Access gate also covers voice routes; non-listed users can't create sessions so own-doc Firestore reads expose nothing; up to 60s flag-cache lag accepted | Instant | Existing cache | Claude |

## Design — PRs in order
| PR | Scope | Main places |
|---|---|---|
| 1 Tips | `keep` 5→7 in every pipeline.yaml that has it (incl. `tips.validate` in oneshot-single); new `show: 3` setting next to `keep`; product serves only the first `show` tips wherever it serves the report; eval ignores `show` | `onolys/engine/src/onolys_engine/config/evaluations/*/pipeline.yaml`, `onolys/engine/.../steps/report/llm_tips.py`, product report route/serializer |
| 2 Text | delete the note line in both places; update tests | `onolys/web/src/features/report/ReportSections.tsx:316-345`, `CodedTranscriptDialog.tsx:127-132`, `onolys/web/tests/features/report/ReportView.test.tsx` |
| 3 Access | flags `app_access` (every flag off by default, no code defaults; seed `{enabled: true}` docs for dev/emulator/tests) and `coding_miti`; API gate on all user routes except `/me`, health, worker `/tasks`; web no-access page, chooser changes; name registry (API constants, `MeFlags`, web `FlagName`; per-flag default maps removed) | `onolys/api/.../flags/`, `utils/constants.py:54-55`, `routes/me.py`, `onolys/web/src/features/flags/`, `NewSessionChooser.tsx`, `app/routes.tsx` |
| 4 Caps | month window (`usage/{uid}_{YYYY-MM}`), `SESSION_CAP_MONTH=10`, `AI_CAP_MONTH=5`, per-user override `users/{uid}.limits.{eval,interview}.month`; delete day caps/windows; move upload charge to submit; new refund rules; remove `AI_REFUNDS_PER_DAY`; web "N of M left this month"; terraform env vars; docs | `onolys/api/.../usage/`, `pipeline/reservations.py`, `usage/charge.py`, `sessions/lifecycle.py`, `voice/service.py`, `utils/config.py:77-103`, `onolys/infra/modules/environment/services.tf`, `onolys/web/src/features/usage/` |
| 5 Queue | held session status "Waiting"; auto-start oldest held session of that user on run release; sweep backup; remove Start button and `concurrent_runs` user error text; remove `POST /sessions/{id}/runs` and web Start button | `pipeline/start.py`, `pipeline/run.py`, `sessions/sweep.py`, `WEB/features/dashboard/chips.ts`, `session/timeline.ts`, `SessionPage.tsx:256-265`, `WEB/api/errors.ts:38` |
| 6 Credits alert | detect credit errors (e.g. Anthropic "credit balance is too low", HTTP 402, OpenAI `insufficient_quota` 429 — must not be treated as a transient rate limit) → `provider_credits_exhausted`; alert policy in prod | `onolys/engine/.../llm/errors.py`, `onolys/api/.../tasks/errors.py`, `onolys/infra/modules/environment/alerts.tf` |
| 7 Detect | engine function `detect_clinician(turns)` + prompt in protocol config; called in the transcribe handler after `check_transcript`, writes `clinician_speaker`, then `maybe_start_first_run`; remove picker UI/endpoints/flag; timeline loses "Confirm speaker" | `onolys/api/.../transcription/transcribe.py`, `sessions/inputs.py`, `routes/transcript.py`, `WEB/features/speakers/`, `timeline.ts`, engine `llm/` |
| 8 Eval metric | detection job over dataset transcripts (labels hidden) per model combo incl. Jev; `clinician_detection_accuracy` metric in its own report section, independent of coding runs | `eval/core/src/onolys_eval/metrics/`, `eval/backend/.../reports/`, `matrix.py` |

PR 4 and 5 touch the same files: run one after the other. PR 7 before 8. Others independent.

## Goals, non-goals, anti-goals
- Goals: zero clicks between upload and report; limits per month; owner controls access by editing Firestore; immediate email on credit errors.
- Non-goals: blocking sign-in itself; admin UI for caps/flags; detection from audio in eval; budget alerts; week/day caps.
- Anti-goals: silently coding the wrong speaker with no way to find out (eval metric exists for this); charging users for our failures; leftover dead code or compat shims.

## Open risks
| Risk | Cheapest test |
|---|---|
| Detection wrong on real audio (diarization noise) | Run PR 8 eval; spot-check a few real sessions |
| Charging at submit then failing transcription leaves users short | Unit tests for every refund path |
| Auto-start races (two runs released at once) | Transaction test on release + start |
| Credit error bodies differ per provider | Capture real error payloads from each provider in a test fixture |
| `app_access` default closed locks out dev/staging | Seed docs in emulator/staging before merging PR 3 |
| Owner must create `feature_flags/app_access` in prod Firestore after PR 3 deploys, with `enabled: true` (and `memberOf` to restrict); closed for everyone until then | Owner-only task; checklist in PR 3 description |
