---
status: in-progress
summary: Stage 04 rules and reliability findings, with remaining changes on fix/audit-final
date: 2026-12-01
---
# Tasks for 04 Rules and reliability

Use [06 Audit](../PRD.md), the [master tasks](../TASKS.md), the [ranked report and approved defaults](../../../chore-audit-20261201-0350/report.md) and `docs/rules/*.md`. Stage 03a merged in #171. Tasks with linked merged PRs shipped individually. The remaining changes are implemented on `fix/audit-final` for one PR covering stages 04 and 05. GitHub CI and merge are pending for that PR.

Source recheck on main at `03664d29` (stage 03 U01–U08 merged, U07 in #153 after this recheck; U09–U16 pending). Findings are the 76 with fix group "04 Rules and reliability": 72 in the original table plus F-194, F-195, F-197 from the independent verification table. At that recheck, F-064 and F-132 were closed and F-009 and F-108 were partly closed. Every other finding was still open at its cited lines, though line numbers may have drifted; for every task, re-read the cited lines first and drop any part an earlier PR already changed. U-numbers below are stage 03 tasks that touch the same files; 03a already gates all of stage 04, so those entries matter only if the gate is relaxed or a rebase is needed.

## Findings already closed at the source recheck

| Finding | Status | PR and evidence |
| --- | --- | --- |
| F-064 | Closed | [#106](https://github.com/Onolys/onolys/pull/106) · `56cca4b5`. The 499-run emulator check passes in budget (see the [stage 01 closure](../security-closure.md)). |
| F-132 | Closed | [#132](https://github.com/Onolys/onolys/pull/132) · `61976715`. Core `run.py` and the unused `config.py` sha path are gone; `runs/create.py` uses the strict `engine_identity`. |
| F-009 (partly) | Open, API schema only | [#140](https://github.com/Onolys/onolys/pull/140) · `a8d4f03b` removed the web rating card and its `coded_span`. R05 removes the API card `coded_span`. |
| F-108 (partly) | Open, one default | [#149](https://github.com/Onolys/onolys/pull/149) · `5132d8e6` made `max_audio_s` come from the STT map and raise when missing, and `audio/rules.py` no longer swallows preset errors. `audio/validate.py` still defaults `settings or Settings()` (R04). |

## Tasks

| Task | Scope | Findings | Depends on | Status |
| --- | --- | --- | --- | --- |
| R01 | Product API: fence stale worker effects | F-194 | 03a | done · [#174](https://github.com/Onolys/onolys/pull/174) |
| R02 | Product API: upload cleanup race | F-004 | 03a | done · [#176](https://github.com/Onolys/onolys/pull/176) |
| R03 | Transcription client, language rule and conflicting speaker roles | F-007, F-109, F-195 | 03a | done · [#179](https://github.com/Onolys/onolys/pull/179) |
| R04 | Product API: hidden errors, silent defaults and optional queue | F-108, F-110, F-164, F-165 | R01, R02 | done · [#181](https://github.com/Onolys/onolys/pull/181) |
| R05 | Rating card single validation and `coded_span` removal | F-009, F-111 | 03a | done · [#177](https://github.com/Onolys/onolys/pull/177) |
| R06 | Product API: state literals, aliases and handler stage | F-024, F-130, F-139 | R01, R03, R04 | implemented · CI and merge pending |
| R07 | Product API: text, private imports, logging and small fixes | F-106, F-131, F-140, F-166, F-167, F-189 | R06 | implemented · CI and merge pending |
| R08 | Product API: tests and wheel contents | F-025, F-107, F-190 | R05, R07 | implemented · CI and merge pending |
| R09 | Product API: data models into feature folders | F-051 | R08, R12 | implemented · CI and merge pending |
| R10 | Engine: tips and reflection failure handling | F-008, F-168 | 03a | done · [#173](https://github.com/Onolys/onolys/pull/173) |
| R11 | Engine public surface | F-113 | R07, R10 | implemented · CI and merge pending |
| R12 | Engine: registries, literals, prompt assets and change-goal cap | F-052, F-114, F-143, F-169 | R11 | implemented · CI and merge pending |
| R13 | Engine wheel contents | F-071 | R12 | implemented · CI and merge pending |
| R14 | Eval backend: cell usage across retries and failure logs | F-073, F-197 | R11 | implemented · CI and merge pending |
| R15 | Eval backend: gold, span and unavailable-state errors | F-006, F-072, F-134 | R03, R14 | implemented · CI and merge pending |
| R16 | Eval backend and core: typed unavailable states and source decoding | F-162 | R15 | implemented · CI and merge pending |
| R17 | Eval dataset manifest: label coverage, notes, gold sha and text | F-039, F-119, F-133 | R16 | implemented · CI and merge pending |
| R18 | Eval backend and core: literals and engine-declared change goal | F-017, F-171 | R12, R17 | implemented · CI and merge pending |
| R19 | Eval backend image contents | F-170 | R17 | implemented · CI and merge pending |
| R20 | Eval backend: feature layout | F-053 | R14–R19 | implemented · CI and merge pending |
| R21 | Product web and API: upload limits and constants | F-036, F-153 | R04, U11, U13 | done · [#182](https://github.com/Onolys/onolys/pull/182) |
| R22 | Product web: hidden errors and upload retries | F-117, F-118, F-173 | U11, U12 | done · [#180](https://github.com/Onolys/onolys/pull/180) |
| R23 | Design-system table wrapping | F-037 | U12 | implemented · CI and merge pending |
| R24 | Product web: wording, test hygiene and button labels | F-155, F-156, F-175, F-177 | R21, R22 | implemented · CI and merge pending |
| R25 | Eval web: design-system tokens and controls | F-040, F-041, F-123 | U14, R23 | implemented · CI and merge pending |
| R26 | Eval web: query hooks and router | F-043, F-054 | R25 | implemented · CI and merge pending |
| R27 | Eval web: constants and boot configuration | F-044, F-120 | U07, U15, R26 | implemented · CI and merge pending |
| R28 | Eval web: errors, display and structured values | F-121, F-181, F-182, F-183, F-184, F-192, F-193 | R27 | implemented · CI and merge pending |
| R29 | Structured failed-combo code | F-185 | R16, R28 | implemented · CI and merge pending |
| R30 | Eval web: feature folders and test layout | F-057, F-095, F-122 | U10, U15, R25–R29 | implemented · CI and merge pending |
| R31 | CI: mobile upload emulator failure | F-063 | U09 | done · [#178](https://github.com/Onolys/onolys/pull/178) |

Task count: 31. Finding count: 76.

Original implementation order and pairs (two at a time, different areas, no shared files or prerequisite): R01+R10, R02+R05, R03+R31, R04+R22, R06+R21, R07+R23, R08+R25, R11+R24, R12+R26, R13+R27, R09+R14, R15+R28, R16 alone, R17+R29, R18+R19, R20+R30. Engine tasks R10–R13 run in series because each bumps the engine version and changelog. R09 touches every product API feature, so it runs after R01–R08 and R12. Stage 03 file overlap: U07 (Terraform, eval Firebase config) with R27; U09 (workflows) with R31; U10 (web build config) with R30; U11 (authenticated fetch, auth pages) with R21 and R22; U12 (design-system tables, product report) with R22 and R23; U13 (product web catalog, shared helpers) with R21; U14 (eval web design-system reuse) with R25; U15 (eval web config, API types, test setup) with R27 and R30.

## R01 — Product API: fence stale worker effects

Fix: run claiming increments the attempt (`onolys/api/src/onolys_api/tasks/claims.py:63-85`), but completion and failure writes in `tasks/runner.py:194-215,241-264` and report publication in `sessions/publication.py:46-58` still apply after a lease is reassigned (F-194). Check the current run and lease attempt in the same transaction as every run and session mutation.

Single source: one attempt check shared by the claim, complete, fail and publish paths.

Preserve: one-time charges, retry counts, progress resets, cancel handling and existing result shapes. Verify with tests for lease expiry, reclaim, late failure and late publication in the product API CI jobs.

Verification covers late completion, retry, failure, progress and metrics after reclaim, plus the usage rollback and publication artifact race. The Firestore emulator exercises these cases in product API CI.

## R02 — Product API: upload cleanup race

Fix: `audio/uploads.py:41-57` clears the session-wide audio prefix after reserving an upload, so a delayed request can remove a newer reservation's object (F-004). Delete only the superseded object through the upload lifecycle.

Single source: the upload lifecycle owns object cleanup, keyed by upload id.

Preserve: stray-object cleanup after delete, the completion guard, the 409 rules and the signed-URL contract. Verify with a regression test for the interleaved reservation and cleanup order.

## R03 — Transcription client, language rule and conflicting speaker roles

Fix: `transcription/google_chirp.py:108,113` call `self.client(...)` but the method is `_client` (F-007); add a unit test that drives `_SdkBackend` with a stubbed `SpeechClient` (rule 17 allows a lowest-layer fake). `transcription/transcript.py:280` defaults an unknown language to `"en"` while the STT path keeps the session language (F-109); keep unknown (or `auto`) for both. Role inference accepts one speaker labeled both clinician and client (`transcript.py:107-120`) and eval accepts it (`eval/backend/.../eval_sessions.py:88-95`); the engine then gives every turn of that speaker the clinician role (F-195). Reject contradictory explicit roles at input validation and route ambiguous inputs through the existing role confirmation where supported.

Single source: one role validation used by product and eval input.

Preserve: clean transcripts, existing role confirmation, STT language handling. Verify with product API and eval backend tests for contradictory and clean transcripts.

## R04 — Product API: hidden errors, silent defaults and optional queue

Fix: `audio/validate.py:133` still defaults `settings or Settings()`; make `settings` required (F-108). Drop the `queue is None` branches in `pipeline/start.py`, `audio/uploads.py`, `voice/service.py`, `email/service.py`, `sessions/deletion.py` and `_NoQueue` in `app.py`; always build a queue (in-process locally) and one queue-name format (F-110). Log `exc_class` (no text) and narrow the excepts in `voice/relay.py:133`, `tasks/runner.py:271`, `sessions/sweep.py:134-140`, `data/routes.py:50` and `email/providers.py` (F-164). Require `schema_version`, `run_info` and `n_runs` from engine output and fail the run when missing (F-165).

Single source: one queue construction; one failure-logging rule.

Preserve: existing error codes, relay close codes, local startup. Verify with product API tests for each narrowed path and for a missing engine field.

## R05 — Rating card single validation and `coded_span` removal

Fix: remove `coded_span` from the card schema and validation in `rating/validate.py:105-112,208`; the web card is already gone (#140) (F-009). Keep JSON-schema validation plus the one extra order check and delete the hand-written duplicate in `_pack_issues`; drop the legacy "pack" naming (F-111).

Single source: the schema alone checks limits.

Preserve: accepted rating inputs, issue codes the web maps, no-rating handling. Exposing the actual span at upload and retry is stage 05. Verify with product API rating tests.

## R06 — Product API: state literals, aliases and handler stage

Unify: state and other literals in `data/models.py:23-25,114`, `tasks/errors.py:62-63,82`, `tasks/runner.py:176`, `pipeline/start.py:47-48,154,234`, `transcription/transcript.py:274`, `pipeline/presets.py:22`, `auth/deps.py:32-33`, `email/providers.py:73,171`, `pipeline/run.py:60` move to `constants.py` (use `SESSION_*`, `TRANSCRIPT_ID`, `LOCAL_ENVS`) (F-024). Put `stage` and the name pattern on `HandlerSpec` (F-130; confirm rule 3 covers the task runner). Delete re-export aliases in `audio/rules.py`, `transcription/providers.py`, `transcribe.py`, `transcript.py`, `__init__.py`, `data/local_blobs.py`, plus the duplicate `STEP` and `DEADLINE_S`/`RUN_DEADLINE_S` (F-139).

Single source: `constants.py`, one name per value.

Preserve: persisted state strings and failure kinds. Verify with product API tests and the typecheck.

## R07 — Product API: text, private imports, logging and small fixes

Fix: add the owner decision for engine imports beyond `Engine.run` (`pipeline/engine.py`, `pipeline/presets.py`, `transcription/providers.py`, `tasks/errors.py`, `logs.py`) (F-106). Default: amend rule 5 to name the sanctioned helpers, and drop imports that have a plain alternative. Merge `sessions/sweep_scan.py` into `sweep.py` and fix the providers docstring (F-131). Correct misleading text in `sessions/routes.py:166`, `pipeline/run.py:17`, `usage/charge.py:5`, `data/models.py:120`, `audio/validate.py:4`, `voice/service.py:425`, `Dockerfile:2`, `docker-entrypoint.sh:2` (F-140). Replace private cross-module imports with one public helper each (F-166). Use `logs.emit` in api code (F-167). Fix the small items in F-189.

Single source: one logging path; one public helper per shared function.

Preserve: log event names and privacy filters. Verify with product API tests and lint.

## R08 — Product API: tests and wheel contents

Fix: delete the two patched `firestore.Client` tests in `tests/data/test_firestore_client.py` and keep the emulator test (F-025). Exclude `static/redoc.standalone.js` and the docs router from the wheel and image, serving them from local/test only (F-107). Add `tests/email/__init__.py`, delete the emulator smoke test and mirror names for `ids.py`, `http.py`, `sessions/publication.py` (F-190).

Single source: n/a.

Preserve: local and test docs route. Verify with the product API CI jobs and the image smoke check.

## R09 — Product API: data models into feature folders

Fix: move each Doc model and its named ops from `data/models.py:264-354` and `data/docs.py` into its feature folder (rating, run, report, API key, usage, interview); keep `data/` for generic store, blobs and paths (F-051, owner default OD-8).

Single source: one feature folder per document type.

Preserve: stored document shape and import direction rules. Verify with the product API CI jobs and the repository import checks.

## R10 — Engine: tips and reflection failure handling

Fix: `steps/llm_tips.py:269-299` converts broad exceptions into a tips fallback; degrade explicitly for expected provider failures and propagate configuration and programming failures with context (F-008). Warn or raise where the reflection judge skips items or clips rationale without `text_truncated` (`steps/llm_reflections.py:114,118`), where `fewshot_block` skips malformed examples (`steps/prompt.py:97-98`), and record a "fixture" route when the client has no routes (`_route_facts`); narrow `_cost` to LiteLLM pricing errors (F-168).

Single source: n/a.

Preserve: reports that still publish with a tips fallback for provider outages. Bump the engine version and changelog and relock. Verify with engine tests, then product API and eval CI.

## R11 — Engine public surface

Fix: cut `public.py` to `Engine`, types and errors, delete unused exports (`Volley`, `ProtocolInfo`, `StageStatus`, `LLMClient`…) and give eval an explicit named helper set or move the logic behind `Engine` (F-113). Apply the R07 decision for the product API helpers.

Single source: the public package list.

Preserve: eval pipeline rebuilding and API engine calls. Bump the engine version and changelog. Verify with engine, product API and eval CI.

## R12 — Engine: registries, literals, prompt assets and change-goal cap

Fix: register rule kinds by name in `scoring/counts.py:70-86` and declare step needs in `@step` metadata so `loader.py` and `engine.py` stop hard-coding step names (F-052). Move literals in `steps/prepare.py:41`, `steps/oneshot.py:45-50` and `tools/live_check.py:31` to constants or pipeline `with:`; render the preamble in `evaluations/miti/prompts/{code,globals,reflections}.md` from one file; build the reflection label enum from the protocol group (F-143). Use part-mode prompts without override text, move shared assets out of `miti/`, make private helpers public, and keep one redaction pass (F-169). Apply the shared change-goal cap at `engine/request.py:29`, `onolys/api/src/onolys_api/data/models.py:163` and eval's use, covering the exact bound without truncating (F-114).

Single source: one protocol instruction file; one change-goal cap.

Preserve: report output for supported inputs. Bump the engine version and changelog. Verify with engine golden tests and eval CI.

## R13 — Engine wheel contents

Fix: package only the runtime fixtures (`fixtures/evaluation/{transcript,miti_result,report_no_rating}.json`) in the wheel. Move test data to `onolys/engine/tests/fixtures/` and schema writers to `onolys/engine/tools/` (F-071).

Single source: n/a.

Preserve: the golden and equivalence tests. Bump the engine version and changelog. Verify with engine CI and the image smoke check.

## R14 — Eval backend: cell usage across retries and failure logs

Fix: record incurred model usage once per attempt across storage retries in `cell_worker.py:135-168`, `eval_cells.py:179-191` and `scheduler/state.py:51-64`. Reconcile or remove stale-attempt report blobs when the finish transaction rejects the attempt, without removing a committed result (F-197). Log `cell_failed` (run id, code, exception class, no transcript content) for engine errors in `cell_worker.py:151-153` and `transcribe_failed` in `uploads/transcribe.py:106-110` (F-073).

Single source: one usage record per attempt.

Preserve: leases, budgets, run rollups and log privacy filters. Verify with eval backend tests for lease expiry and storage failure.

## R15 — Eval backend: gold, span and unavailable-state errors

Fix: represent labeled and transcript-only inputs explicitly in `eval_sessions.py:94-113`; fail the import with a source error when discovery advertised gold that is missing; validate the resolved span against the gold span (F-006). Log operation, failure class and safe identifiers in `catalog.py`, `read_runs.py:148` and `runs/routes.py:49-50`, and separate absent, invalid and infrastructure failures (F-072). Delete the library logging test, assert the set once and add a null-span scenario (F-134).

Single source: n/a.

Preserve: transcript-only runs, discovery responses and gold identity checks. Verify with eval backend and core tests.

## R16 — Eval backend and core: typed unavailable states and source decoding

Fix: `services.py` defaults an absent STT mapping (no longer after U05; recheck), `compare/loader.py:187-188` labels a missing report as a schema mismatch, `reports_routes.py:227-228` drops sessions with some errors, and `convert/hlqc.py:31` and `convert/phac.py:44` replace undecodable bytes (F-162). Use typed unavailable errors for runtime configuration, explicit reasons for missing results and per-session unavailable states for omitted metrics; handle decode errors and warnings explicitly.

Single source: one unavailable-state type.

Preserve: current report shapes for complete runs. Verify with eval backend and core tests.

## R17 — Eval dataset manifest: label coverage, notes, gold sha and text

Unify: have `upload.py` write label coverage and dataset notes into the bucket `manifest.json` from `mapping.yaml` and the manifest, and have the backend read them there; delete `LABEL_COVERAGE` (`summary/gold_view.py:25-36`), `DATASET_NOTES` (`metrics/lines.py:27-29`) and the sync test (F-039). Record `gold_sha256` per session id and refuse an upload that changes the sha of an existing id (F-119). Fix the text, `manifest.language` in `convert/pdf.py:305`, `labeled: []` for phac, and the "8 attempts" docstring (F-133).

Single source: the uploaded manifest.

Preserve: compare protection by `session_set_hash`, existing dataset ids and results. Re-uploading live datasets is an owner check. Verify with eval core and backend tests.

## R18 — Eval backend and core: literals and engine-declared change goal

Unify: dataset-id and doc-id patterns and manifest paths (`cli.py`, `read_runs.py`, `catalog.py`, `cell_worker.py`, `runs/models.py`, `compare/loader.py`), tolerances in `metrics/agreement.py:24-25` and other literals into package `constants.py`, using `contracts.Identifier` and `convert.manifest_path_for` (F-017). Have the engine declare "requires change goal" and read it in `runs/create.py:187` instead of the `oneshot` prefix (F-171).

Single source: one id pattern; engine metadata for the change-goal rule.

Preserve: accepted ids and run creation rules. Verify with eval backend and core tests.

## R19 — Eval backend image contents

Fix: stop copying all of `eval/core/src` into the service image (`eval/backend/Dockerfile:17`); split dataset-prep tools (`convert/`, `fetch.py`, `upload.py`, `cli.py`, `run.py`) out of the shipped package or exclude them (F-170).

Single source: n/a.

Preserve: the backend's use of metrics, summary, gold, manifest, contracts and adapters. Verify with the eval image build and smoke check in CI.

## R20 — Eval backend: feature layout

Fix: fold `repository/`, `services.py`, `storage.py`, `costs.py` and `runs/models.py` into feature modules (cells, runs, uploads, slots) so each feature has one file, and merge the thin delegates in `repository/cells.py:62-72` into `eval_cells.py` (F-053).

Single source: one module per feature.

Preserve: Firestore document shapes and public routes. Verify with the eval backend CI.

## R21 — Product web and API: upload limits and constants

Unify: build the messages in `src/api/errors.ts:13-21`, `features/upload/NewSessionPage.tsx:189-197`, `upload/precheck.ts:93` and `rating/miti-items.ts:17` from `GET /upload-limits`; extend it with transcript bytes, minimum words and text caps in the API (F-036). Move `MIN_PASSWORD_LENGTH`, `RESEND_COOLDOWN_SECONDS`, `HIGHLIGHT_MS` (and the `5s` in `styles/index.css`), `SUPPORTED_MAJOR` and the form `maxLength` values to `src/constants.ts` or `design-system/constants.ts` (F-153).

Single source: the API limits response; one constants file per layer.

Preserve: current messages when the API is unavailable, precheck behavior and existing upload flows. Verify with product web unit tests, API upload tests and browser CI.

## R22 — Product web: hidden errors and upload retries

Fix: count dropped instances in `report/codedRows.ts:47` and show a Notes line (F-117). Keep a typed error and retry only transient failures in `upload/uploader.ts:127`, covering cancellation, expired targets and terminal rejection (F-118). Log or surface the malformed-document defaults in `api/statusListener.ts:54,60`, `interview/live/controller.ts:140`, `SetupFallback.tsx:30`, `ReportIdDetails.tsx:8` and `auth/pages/Login.tsx:26-30` (F-173).

Single source: n/a.

Preserve: report display for valid data and existing upload phases. Verify with product web unit tests.

## R23 — Design-system table wrapping

Fix: make `design-system/ui/table.tsx` wrap by default (no `overflow-x-auto` wrapper, `whitespace-normal`, stacked layout under a breakpoint) (F-037). Callers that need horizontal scroll opt in.

Single source: one DS table.

Preserve: keyboard behavior and eval table state (see U12). Verify with product and eval web tests, builds and a browser check at mobile and desktop widths (rules 1 and 4).

## R24 — Product web: wording, test hygiene and button labels

Fix: use "coding"/"run" wording for the MITI run (`dashboard/chips.ts:19`, `api/errors.ts:30,63`, `settings/Settings.tsx:28`, `dashboard/NewSessionChooser.tsx:60`); rename the shadowing types and move `clock`/`recordingFile` to their owners (F-155). Strip planning ids from test names, move `tests/app/legal.test.tsx` to `tests/features/legal/`, and take the owner decision on `auth/testing.ts` (F-156). Delete the old-copy guards and replace the source scans with behavior tests or an eslint rule (F-175). Render the `UsageCount` value as text with a tooltip, not a data-labeled button (F-177).

Single source: n/a.

Preserve: user-facing copy outside the renamed terms and accessible names. Verify with product web tests and lint.

## R25 — Eval web: design-system tokens and controls

Fix: replace the hard-coded colors in `ui/ui.css`, `ui/chart/theme.ts`, `HeatmapGrid.tsx`, `run/run.css`, `comboPicker.css` and `charts.css` with DS tokens and read chart colors from CSS variables (F-040). Use DS `Select`, `Checkbox`, `Button`, `Table` (and a DS radio group if needed) for the raw controls, and delete the global element styles in `app.css` (F-041). Use a verb label and put the value beside it in `LaneTable.tsx:32`, `HeatmapGrid.tsx:94`, `UnitErrorDialog.tsx:18` (F-123).

Single source: DS tokens and components.

Preserve: chart readability in light and dark and table state. Verify with eval web tests and browser CI.

## R26 — Eval web: query hooks and router

Fix: move polling, backoff and cursor pages in `NewRun.tsx`, `Runs.tsx`, `compare/CompareApp.tsx`, `SessionRatings.tsx` and `ReasoningRollup.tsx` to `useQuery`, `refetchInterval`, `retry` and `useInfiniteQuery`; delete the hand-written loops and caches (F-043). Replace the query-string router (`evalNavigation.ts`, `Shell.tsx`, `Root.tsx`, `CompareLink.tsx`) with `useSearchParams`, `useNavigate` and `<Link>`, and delete the synthetic popstate (F-054).

Single source: react-query and react-router.

Preserve: poll cadence, deep links and back-button behavior. Verify with eval web tests and browser CI.

## R27 — Eval web: constants and boot configuration

Unify: literals in `NewRun.tsx`, `api.ts:154-160`, `Runs.tsx:30`, `compare/compareApi.ts:4` and `ComparisonHeader.tsx` move to `src/constants.ts`; have the backend serve limits it owns (for example in `/options`) (F-044). Validate `VITE_EVAL_API_URL` and the Firebase keys at boot and show a clear configuration error in `config.ts` (F-120).

Single source: `src/constants.ts` and backend options.

Preserve: current limits and hosting origin behavior; U07 and U15 change the same config. Verify with eval web tests and builds.

## R28 — Eval web: errors, display and structured values

Fix: keep `null` and render "n/a" for rationale counts in `compare/DeepDive.tsx:21` (F-121). Show server messages for `/me`, options, run-detail and clipboard failures, and log caught render errors in `ErrorBoundary.tsx` (F-181). Apply `NOTE` to caveats (F-182). Show unit codes and globals formatted with raw JSON as a secondary disclosure (F-183). Return label/value pairs from `sourceMedia.ts` instead of parsing `sourceLine` (F-184). Confirm that "Override coded portion" edits persistent configuration, and use the DS modal if so (F-192). Show authoritative counts in the delete dialog (F-193).

Single source: structured values from `sourceMedia.ts`.

Preserve: current layout and message codes. Verify with eval web tests.

## R29 — Structured failed-combo code

Fix: replace the `failed:` prefix inside `reason` (`compare/failedCombos.ts:9-10`, `ComparisonHeader.tsx:53`) with a structured `failed_code` from the backend compare loader, and select the history row by a data attribute instead of `title="different sessions"` (`runs.css:9`, `Runs.tsx:228`) (F-185).

Single source: the backend field.

Preserve: failed-combo display and history row styling. Verify with eval backend and web tests.

## R30 — Eval web: feature folders and test layout

Fix: group `Runs.tsx` into `history/`, `run/` and `new-run/` folders, put `authFetch` next to `api.ts` and the firebase.json test next to the hosting config (F-057). Move the 56 co-located tests to `eval/web/tests/…` mirroring `src`, and helpers to `tests/helpers/`, so `.jscpd.json:16` excludes them (F-095). Use `signedOutService()` from `testAuth.ts` in `sharedReact.test.tsx` or fold it into `Root.test.tsx` (F-122).

Single source: one test tree.

Preserve: test coverage and `tsconfig`, vitest and eslint include paths (U10, U15). Verify with eval web unit tests, lint, typecheck and the duplicate scan.

## R31 — CI: mobile upload emulator failure

Fix: `onolys/web/tests/e2e/mobile.spec.cjs:52` timed out waiting for the upload response at `helpers.cjs:145` in [product CI job 142382992956](https://github.com/Onolys/onolys/actions/runs/46571328225/job/142382992956); usage, upload-limit and session-creation requests returned 403 before it (the API can return `email_unverified`). Inspect the stored response and session restoration sequence from existing CI logs, show the first upload failure immediately and fix the cause (F-063). F-064 closed in #106.

Single source: one e2e sign-in and restore helper.

Preserve: the offline Auth startup from #107. Verify that the targeted mobile emulator spec reaches its layout assertions in product CI.
