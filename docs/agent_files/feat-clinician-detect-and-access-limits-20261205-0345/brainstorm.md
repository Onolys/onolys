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
| 16 | Allowlist = feature flag `app_access` (Firestore `feature_flags/app_access`, `enabled=false`, emails in `users_on`). Anyone can still sign in; not-listed users see a "You don't have access yet" page and the API refuses them | Secret like eval; Identity Platform blocking function | Reuse existing flags, minimal | Owner |
| 17 | Per-coding-type flag `coding_miti` (default on) gates session create/run; chooser hides upload options when off; if all types off, chooser shows "No session types available. Contact us." Future types get their own flag | Multi-valued setting | Flags are boolean | Owner |
| 18 | Tips: engine keeps 7 (`keep: 7` in every pipeline.yaml); product API returns the first 3 (model ranks best-first); eval shows all 7 | keep: 3 | Owner | Owner |
| 19 | Remove the "N utterances, M from the practitioner. Each code shows the reason it was given." line in report section and coded-transcript dialog; keep the button | — | Owner | Owner |
| 20 | Provider credit/billing errors get their own internal code `provider_credits_exhausted` (permanent, not retried; user still sees the generic "Something went wrong"; unit refunded). One new prod alert policy whose log filter lists the immediate-alert codes; adding a code later = one line in `alerts.tf`. Uses the existing email channel | App-side `alert: immediate` field + list | One list in one place | Owner |

## Design — PRs in order
| PR | Scope | Main places |
|---|---|---|
| 1 Tips | keep 7 in all pipeline.yaml; product report response slices to 3 (named constant); eval unchanged | `onolys/engine/config/evaluations/*/pipeline.yaml`, `onolys/engine/.../steps/report/llm_tips.py`, product report route/serializer |
| 2 Text | delete the note line in both places; update tests | `onolys/web/src/features/report/ReportSections.tsx:316-345`, `CodedTranscriptDialog.tsx:127-132`, `onolys/web/tests/features/report/ReportView.test.tsx` |
| 3 Access | flags `app_access` (code default closed; seed docs for staging/dev/emulator) and `coding_miti`; API gate on all user routes except `/me`, health, worker `/tasks`; web no-access page, chooser changes; 3-place registry (API constants, `MeFlags`, web `FLAG_DEFAULTS`) | `onolys/api/.../flags/`, `utils/constants.py:54-55`, `routes/me.py`, `onolys/web/src/features/flags/`, `NewSessionChooser.tsx`, `app/routes.tsx` |
| 4 Caps | month window (`usage/{uid}_{YYYY-MM}`), `SESSION_CAP_MONTH=10`, `AI_CAP_MONTH=5`, per-user override `users/{uid}.limits.{eval,interview}.month`; delete day caps/windows; move upload charge to submit; new refund rules; remove `AI_REFUNDS_PER_DAY`; web "N of M left this month"; terraform env vars; docs | `onolys/api/.../usage/`, `pipeline/reservations.py`, `usage/charge.py`, `sessions/lifecycle.py`, `voice/service.py`, `utils/config.py:77-103`, `onolys/infra/modules/environment/services.tf`, `onolys/web/src/features/usage/` |
| 5 Queue | held session status "Waiting"; auto-start oldest held session of that user on run release; sweep backup; remove Start button and `concurrent_runs` user error text | `pipeline/start.py`, `pipeline/run.py`, `sessions/sweep.py`, `WEB/features/dashboard/chips.ts`, `session/timeline.ts`, `SessionPage.tsx:256-265`, `WEB/api/errors.ts:38` |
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
