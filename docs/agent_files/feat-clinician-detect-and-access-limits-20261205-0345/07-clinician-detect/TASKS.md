---
status: draft
summary: 8 tasks - engine detect_clinician, error code, transcribe and upload paths, picker/flag deletion (API, web), alert line, contracts and docs
date: 2026-12-05
---
# Tasks: Clinician auto-detect, remove speaker picker (SP07)
Source of truth: 07-clinician-detect/PRD.md. One cheap classifier call picks the clinician before the transcript is stored; the speaker picker, its endpoints and `speaker_confirmed` are deleted. Lands after SP04/05/06; rebase onto them. Tests first in every task.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Engine `detect_clinician`, prompt, stub | - | todo |
| 2 | `clinician_detection_failed` code + failure mapping | 1 | todo |
| 3 | Transcribe path: detect, one write, start run | 1, 2 | todo |
| 4 | Upload path: detect inline in `PUT /transcript` | 1, 2 | todo |
| 5 | API deletions: picker, endpoints, `speaker_confirmed` | 3, 4 | todo |
| 6 | Web deletions: `features/speakers`, speaker step | 5 | todo |
| 7 | Alert line in `alerts.tf` | 2 | todo |
| 8 | Regenerate contracts, docs, final greps | 5, 6, 7 | todo |

## Task 1 — Engine `detect_clinician`, prompt, stub
What it is / what it means: A reusable engine function that decides which of two speakers is the clinician (R1-R3, R10, decisions 2-4).
What changes at a high level: New `instructions/detect_clinician.md` in the protocol dir; `Engine.detect_clinician(turns, *, llm, model="cheap", metrics=None, deadline=None) -> ClinicianDetection` using one `llm.decide` call (choices clinician/client). Pure prep: drop `unknown` turns, top-2 speakers by words, first 10 turns, per-turn char cap, neutral A/B labels mapped back by code, `InputError` if under 2 speakers. Export in `public.py`; fixture client answers the decision (first speaker = clinician unless stub hint says otherwise); `CHANGELOG.md` entry.
Done when: engine tests pass for window = first 10 turns of top-2 speakers (all if fewer), A/B mapping returns an existing label in both outcomes, `unknown` dropped, under-2 speakers raises, rendered prompt contains no real labels, probabilities returned.

## Task 2 — `clinician_detection_failed` code + failure mapping
What it is / what it means: A new permanent system error so failed detection is distinct and auto-refunded (R6, decision 6).
What changes at a high level: Add the code to `ERROR_CODES`, `KIND_BY_CODE` (permanent_internal), `PUBLIC_MESSAGES` ("We could not tell who spoke as the clinician. Upload again."), `tasks/errors.py`, `web api/errors.ts`, error contract enum source. A wrapper in `pipeline/engine.py` (shared with SP01) maps failures: transient (timeout, rate limit, unavailable, 5xx/529) propagates; `LLMBadOutput`, 4xx, `FixtureMiss`, `InputError` become `PermanentError("clinician_detection_failed")`; SP06 credit code passes through. No handler-level retry.
Done when: unit tests cover each row of the R6 table, and a test shows the code is not `user_file` so SP04's refund rule refunds it.

## Task 3 — Transcribe path: detect, one write, start run
What it is / what it means: After STT, detect the clinician and store roles in the same write as `awaiting_input` (R4, R7, decision 1).
What changes at a high level: In `make_transcribe_handler`, after `coded_input_error` and before `put_transcript`, skip if every turn has a role, else detect via `run_sync` with `TASK_DEADLINE_S`. `advance` gains `extra_fields` and writes `clinician_speaker` and `clinician_detection {speaker, model, metrics}` in the same transaction as `awaiting_input` + `transcript_ready`, guarded `only_from=(transcribing,)`. After commit, `first_run_hook` calls `maybe_start_first_run` (SP05 `start_run`: running or `queued`), never inside the transaction. `read_transcript` projects roles from non-null `clinician_speaker`.
Done when: tests prove an unlabelled transcript gets one write with roles, detection and `awaiting_input` and the run starts (or queues when busy); a fully-roled transcript makes zero LLM calls; redelivery after `awaiting_input`/`queued`/`running` makes zero LLM calls and one `first_run_hook`; transient failure retries then fails as `upstream_unavailable`; `LLMBadOutput` gives `clinician_detection_failed`, no transcript stored, SP04 refund applied; cancel during detection stays `cancelled`.

## Task 4 — Upload path: detect inline in `PUT /transcript`
What it is / what it means: Uploaded transcripts get roles before the charge, so a failure costs the user nothing (R5, decision 5).
What changes at a high level: `persist_transcript` runs the 2-speaker rule and detection after `validate_coded_input`, before the SP04 charge+store transaction; `store_transcript` takes the detected speaker instead of the `speaker_confirmed` flag. After commit, call `maybe_start_first_run`. Failed detection returns 503 `upstream_unavailable` (transient) or 502 `clinician_detection_failed`; under 2 speakers returns 422 `speakers_not_separated`. 30 s deadline.
Done when: route tests prove detection failure writes and charges nothing, success stores roles and starts the run (or queues when busy), under-2 speakers gives 422, and `check_transcript` is still not run on uploads.

## Task 5 — API deletions: picker, endpoints, `speaker_confirmed`
What it is / what it means: Remove the now-dead picker server side (R8 API list).
What changes at a high level: Delete `speakers_router`, `get_speakers`, `confirm_speakers`, `SpeakerInfo/SpeakersView/ConfirmRequest/ConfirmResponse`, `lifecycle.confirm_speaker`, `SPEAKER_CONFIRM_STATES`, `speaker_samples` and `test_speaker_samples.py`, `speaker_confirmed` on `SessionDoc/StatusDoc/SessionDetail`, in `FLAGS`, `_READY_FIELDS`, `start.py:113`, `read_transcript` gate; router include in `app.py`; refs in `gen_contracts.py`/`api_docs.py`; `rules.test.mjs` fixture.
Done when: impacted API tests updated and green; grep for `speaker_confirmed`, `speaker_samples`, `speakers/confirm` in `onolys/api` and `onolys/firebase` returns 0 outside history docs; eval tests untouched.

## Task 6 — Web deletions: `features/speakers`, speaker step
What it is / what it means: Remove the picker UI so upload goes to report with no click (R8 web).
What changes at a high level: Delete `features/speakers/`, `SpeakerGateSlot` in `slots.tsx`, the `speaker` StepKey and "Confirm speaker" label in `timeline.ts`, `speaker_confirmed` in `statusListener.ts` and `SessionPage.tsx`, `getSpeakers`/`confirmSpeakers`; remove speaker tests (`SpeakerGate.test.tsx`, speaker parts of slots/timeline/SessionPage/statusListener/`useSessionStatus*`).
Done when: updated web tests pass, timeline shows no speaker step, and greps for `SpeakerGate`, `getSpeakers`, `confirmSpeakers`, "Confirm speaker", `speaker_confirmed` return 0 in `onolys/web/src` outside history docs.

## Task 7 — Alert line in `alerts.tf`
What it is / what it means: Page on detection failures; SP06 owns the list (R, Owns).
What changes at a high level: One line adding `clinician_detection_failed` to `immediate_alert_codes` in `infra/modules/environment/alerts.tf`; update the `infra.md` alert note and the tftest filter assertion.
Done when: `terraform test` passes with the filter listing both `provider_credits_exhausted` and `clinician_detection_failed`.

## Task 8 — Regenerate contracts, docs, final greps
What it is / what it means: Bring generated artifacts and docs in line (R8, acceptance).
What changes at a high level: Run generators for `onolys/api/openapi.json`, `docs/contracts/public/` (delete `transcript/{speakers-view,confirm-request,confirm-response}.schema.json`; edit `session-detail`, `transcript-view`, error enum), `web/src/api/schema.d.ts`. Update `docs/README.md` (step 3), `docs/onolys/reference/public-api.md`, session-lifecycle and data-model concepts per docs rules.
Done when: contract tests pass; all grep checks (`speaker_confirmed`, `SpeakerGate`, `speakers/confirm`, `getSpeakers`, `confirmSpeakers`, `speaker_samples`, "Confirm speaker") return 0 outside history docs; eval tests green; link check passes.

Owner-only: spot-check `clinician_detection` on real sessions after release, and remove the feature if SP08 shows it fails (brief #2).
