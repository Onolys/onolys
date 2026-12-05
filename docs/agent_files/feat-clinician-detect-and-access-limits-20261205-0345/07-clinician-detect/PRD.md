---
status: approved
summary: One cheap classifier call on the first 10 turns picks the clinician before the transcript is stored; speaker picker, endpoints and `speaker_confirmed` deleted
date: 2026-12-05
---
# PRD: Clinician auto-detect, remove speaker picker (SP07)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (PR 7 of 8, Phase 3)
**Depends on:** SP04 (permanent system error codes refund automatically), SP05 (`maybe_start_first_run` wraps SP05's single `start_run` transaction: it starts the run or moves the session to `queued` "Waiting"). Brief `../brainstorm.md` #2-#9, #29, #30 locked.
**Owns:**
- Engine: `onolys/engine/src/onolys_engine/config/protocols/miti-4.2.1/instructions/detect_clinician.md` (new), `implementation/core/engine.py` (new method), `implementation/core/fixtures.py` + fixture data (stub reply), `public.py` export, `CHANGELOG.md`.
- API: `transcription/transcribe.py`, `sessions/{inputs,lifecycle,models,state}.py`, `routes/{transcript,sessions}.py`, `pipeline/{start,reservations,engine}.py`, `utils/{constants,transcript_input,errors}.py`, `tasks/errors.py`, `app.py`, `tools/gen_contracts.py`, `utils/api_docs.py`.
- Infra: `infra/modules/environment/alerts.tf`: one line adding `clinician_detection_failed` to SP06's `immediate_alert_codes` list (SP06 owns the list; add to the `infra.md` alert note and tftest filter assertion).
- Web: delete `features/speakers/`; `features/session/{SessionPage.tsx,slots.tsx,timeline.ts}`, `api/statusListener.ts`, `api/errors.ts`.
- Generated: `onolys/api/openapi.json`, `docs/contracts/public/` (delete `transcript/{speakers-view,confirm-request,confirm-response}.schema.json`, edit `session-detail`, `transcript-view`, error enum), `web/src/api/schema.d.ts`.
- Docs: `docs/README.md` (step 3), `docs/onolys/reference/public-api.md`, session-lifecycle/data-model concepts.
- **Shared:** `pipeline/engine.py` with SP01 (`Engine.tips_show`; additive, trivial merge); `SessionPage.tsx`, `timeline.ts`, `api/errors.ts`, `sessions/{inputs,lifecycle}.py` with SP04/SP05 (rebase after them); `routes/transcript.py` with SP04 (`PUT /transcript` charge); `pipeline/start.py` with SP05 (`maybe_start_first_run` caller).

## TL;DR
After the transcript exists, one cheap-tier classifier call looks at the first 10 turns and says whether the first speaker is clinician or client. The answer is written with the transcript in ONE write, then (post-commit) `maybe_start_first_run` starts the run or queues it (`queued`, SP05). No picker, no `GET /speakers`, no `POST /speakers/confirm`, no `speaker_confirmed`. Failure = ordinary system failure (retry, then failed + refund).

## Problem
After transcription the session stops at `awaiting_input` until the user picks the clinician. Brief #2: auto-confirm always, measure in eval (SP08), delete the picker if it fails.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| Zero clicks upload to report | Confidence threshold / picker fallback (#2) |
| Engine function reusable by eval with any model | Eval metric itself (SP08) |
| Idempotent under Cloud Tasks redelivery | Detecting >2 roles or re-detecting after a run |
| Delete picker + flag completely | Changing eval coding runs (manifest labels) |

## Requirements
**R1 Engine function.** `Engine.detect_clinician(turns, *, llm, model="cheap", metrics=None, deadline=None) -> ClinicianDetection` (`speaker`, `first_speaker_is`, `probabilities`, `model`). Prompt file `instructions/detect_clinician.md` in the protocol dir, read like other protocol prompts. One `llm.decide` call, one question `first_speaker`, choices `clinician`/`client` (works on Claude via `litellm.adecisions` and on Jev). Returns probabilities so eval can score calibration. `model` is the route tier, so the session preset picks the actual model.
**R2 Pure input prep (code, not model).**
- Drop `unknown` turns. Candidate pair = the 2 speakers with most words (extra small speakers allowed by `check_transcript` are ignored). Fewer than 2 distinct speakers: raise `InputError` (caller maps it, R6).
- Window = first 10 turns of the pair (all if fewer), text truncated to `SAMPLE_MAX_CHARS`-style cap per turn.
- Labels shown to the model are neutral `A`/`B` in first-seen order, mapped back by code. The model chooses between existing speakers only; no name is ever generated (mission "never invent"). Question: "Is speaker A the clinician or the client?" Result speaker = A if `clinician`, else B.
**R3 Prompt.** Short setting explanation (counseling session, one clinician, one client; clinician typically asks, reflects, invites change; client describes their own situation) + window. Own call, no cache breakpoint, no shared prefix with coding.
**R4 Transcribe path.** In `make_transcribe_handler`, after `coded_input_error` and before `put_transcript`: if every turn has a role (`inferred_clinician_speaker`), skip; else detect (via `run_sync`, deadline `TASK_DEADLINE_S`). `advance` then writes `clinician_speaker` and `clinician_detection {speaker, model, metrics}` in the SAME transaction as `awaiting_input` + `transcript_ready` (`advance` gains `extra_fields`, already supported by `transition_plan`). After that commit, `first_run_hook` runs as today and calls `maybe_start_first_run` (SP05 `start_run`, from `awaiting_input` to `running` or `queued`; never inside the detection/advance transaction).
**R5 Upload path.** `PUT /transcript` never runs `check_transcript` [verified: grep 'check_transcript' → only `transcribe.py`]. `persist_transcript` runs detection after `validate_coded_input`, before the SP04 charge+store transaction; `store_transcript` takes the detected speaker (no more `speaker_confirmed` flag). After the SP04 transaction commits, `maybe_start_first_run` is called (same post-commit rule as R4). A failed detection writes and charges nothing; the PUT returns 503 `upstream_unavailable` (transient) or 502 `clinician_detection_failed` and the user re-submits. Fewer than 2 speakers: 422 `speakers_not_separated`.
**R6 Failure mapping.**

| Failure | Meaning | Handling |
|---|---|---|
| `LLMTimeout`, `LLMRateLimited`, `LLMUnavailable` w/o status, 5xx/529 | transient (`is_transient`) | propagate; `classify` -> `upstream_unavailable`; Cloud Tasks retries to `MAX_ATTEMPTS`, then failed |
| `LLMBadOutput` after engine retry, 4xx, `FixtureMiss`, `InputError` | permanent | `PermanentError("clinician_detection_failed")`; kind `permanent_internal`; failed |
| Credits exhausted (SP06) | permanent system | SP06 code passes through |

`clinician_detection_failed` is new: `ERROR_CODES`, `KIND_BY_CODE` (permanent), `PUBLIC_MESSAGES` ("We could not tell who spoke as the clinician. Upload again."), error contract enum. It is not `user_file`, so SP04's refund rule refunds it [per SP04 R5]. Transcribe-path failure leaves the session `transcribing` -> `failed`, no transcript stored.
**R7 Idempotency.** (a) Detection precedes the single atomic write, so a redelivery either sees the session already past `transcribing` (`awaiting_input`, `queued` or `running`: existing branch `finish` + `first_run_hook`, roles already set, no LLM call; `start_run` is a no-op unless the session is still `awaiting_input`) or re-runs the chain and detects again (one extra cheap call; accepted). (b) `maybe_start_first_run` is idempotent because SP05's `start_run` re-reads session state and `active_runs` in its own transaction. (c) The atomic write is guarded by `only_from=(transcribing,)`, so a cancelled/deleted session is never overwritten.
**R8 Deletions** (each grep-verified when implemented):
- API: `speakers_router`, `get_speakers`, `confirm_speakers`, `SpeakerInfo/SpeakersView/ConfirmRequest/ConfirmResponse`, `lifecycle.confirm_speaker`, `SPEAKER_CONFIRM_STATES`, `speaker_samples` + `SAMPLE_MAX_CHARS` use + `test_speaker_samples.py`, `SessionDoc/StatusDoc.speaker_confirmed`, `SessionDetail.speaker_confirmed` (`routes/sessions.py:89,276`), `"speaker_confirmed"` in `FLAGS`, `_READY_FIELDS`, `start.py:113`, `read_transcript`'s `speaker_confirmed` gate (roles now project from non-null `clinician_speaker`), `app.py` router include, `gen_contracts.py`/`api_docs.py` refs.
- Web: `features/speakers/`, `SpeakerGateSlot`, `speaker` StepKey and "Confirm speaker" label in `timeline.ts`, `speaker_confirmed` in `statusListener.ts`/`SessionPage.tsx`; tests (`SpeakerGate.test.tsx`, speaker parts of `slots/timeline/SessionPage/statusListener/useSessionStatus*` tests).
- Contracts/docs/firebase rules test fixture (`onolys/firebase/tests/rules.test.mjs`).
**R9 Eval.** No change. Eval coding uses manifest `clinician_labels` through `RunRequest.speaker_map` [verified: grep 'onolys_api' eval/backend/src → Firestore doc helpers only; no `speaker_confirmed`]. The eval backend's own `/v1/uploads/{id}/speakers` flow (`eval/backend/.../uploads`) is a separate eval feature and stays.
**R10 Stub mode.** Fixture client answers the detection decision (first speaker = clinician unless the stub hint says otherwise) so staging/dev/emulator flows and tests stay offline.

## Architecture
```
STT finished -> check_transcript -> coded_input_error
   -> roles on every turn?  yes: skip
                            no : Engine.detect_clinician(turns, llm(session.preset), "cheap")
   -> advance(to=awaiting_input, flags={transcript_ready}, extra={clinician_speaker, clinician_detection})   # one txn
   -> finish(step) -> maybe_start_first_run -> SP05 start_run txn, post-commit: awaiting_input -> running (run task enqueued) | queued "Waiting"
PUT /transcript -> decode -> validate -> [detect] -> SP04 txn (charge + store + state) -> maybe_start_first_run (SP05 start_run: running | queued)
```
Cost: the `MetricsCollector` snapshot (same shape as `run_info.metrics`) is stored in `clinician_detection.metrics` and logged; no new cost plumbing.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Detect before the atomic write | Detect, then one write with roles | Write transcript, then detect in a second step | No half-ready state; redelivery simple; no new session state |
| 2 | Call type | `llm.decide`, choices clinician/client | Free-text/JSON chat call | Same API as Jev for SP08; probabilities for free |
| 3 | Labels sent to model | Neutral A/B, mapped by code | Real labels | Cannot invent identities; no PII/injection via labels |
| 4 | >2 speakers | Top-2 by words | Fail; send all | `check_transcript` allows extras; keeps "2 speakers" prompt |
| 5 | Upload path | Inline in `PUT`, before charge | Queue a task | One short call; failure costs the user nothing |
| 6 | Error code | New `clinician_detection_failed` | Reuse `internal_error` | Distinct in logs/alerts; auto-refund by kind |
| 7 | Stored | `clinician_detection {speaker, model, metrics}` | Speaker only | Spot-check + cost (#29) |

## Risks / Open Questions
- [RESOLVED: default - neutral A/B labels; real-label comparison deferred to SP08 via the same function]
- [RESOLVED: default - uploads run only the 2-speaker rule (422 `speakers_not_separated`), not full `check_transcript`]
- [RESOLVED: one LLM call (~1-3 s) on `PUT /transcript` accepted, 30 s deadline (owner)]
- [RESOLVED: `clinician_detection_failed` is added to the immediate-alert code list in `alerts.tf` by one line here; SP06 owns the list (owner)]
- [RESOLVED: decide() retries bad output once and transient errors within route limits; handler adds no extra retry]
- [DEFERRED] `scripts/cost_report` reading `clinician_detection.metrics`.
- Risk: wrong detection on diarization noise -> wrong report. Mitigation: SP08 measures; owner removes feature if it fails (#2).
- [RESOLVED: aligned with SP05 — SP05 now exists; `maybe_start_first_run` kept as the caller name and wraps `start_run` (run or `queued`), called post-commit after the awaiting_input write; R7 redelivery now tolerates `queued`/`running`, no new session state needed here]
- Merge: SP04/05 touch the same files; rebase this PR last.

## Acceptance Criteria
- Engine tests: window = first 10 turns of top-2 speakers (all if fewer); A/B mapping returns an existing label in both outcomes; `unknown` turns dropped; <2 speakers raises; prompt has no real labels (fixture client).
- Transcribe test: unlabelled transcript -> one write sets `clinician_speaker`, `clinician_detection`, `awaiting_input`; run starts (or `queued` when another run is active); fully-roled transcript makes zero LLM calls; redelivery after `awaiting_input` makes zero LLM calls and one `first_run_hook`.
- Failure tests: transient -> retried, exhausted -> `upstream_unavailable` failed; `LLMBadOutput` -> `clinician_detection_failed`, no transcript stored, SP04 refund applied; cancel during detection leaves `cancelled`.
- Upload tests: detection failure writes/charges nothing; success stores roles and starts the run (or queues it when busy).
- `terraform test`: the immediate-alert filter lists both `provider_credits_exhausted` and `clinician_detection_failed`.
- Grep checks return 0 matches outside history docs: `speaker_confirmed`, `SpeakerGate`, `speakers/confirm`, `getSpeakers`, `confirmSpeakers`, `speaker_samples`, "Confirm speaker".
- `openapi.json`, `docs/contracts/public`, `schema.d.ts` regenerated; contract tests pass; web timeline shows no speaker step; eval tests unchanged and green.
