---
status: draft
summary: Scoped stage 02 PRs covering all 34 ranked dead-code and compatibility findings
date: 2026-12-01
---
# Tasks for 02 Dead and compatibility

Use [06 Audit R11](../PRD.md), the [master tasks](../TASKS.md), and the [ranked report and approved defaults](../../../chore-audit-20261201-0350/report.md). Start implementation after stage 01 merges. Each row is a scoped PR. Branch each PR off current main, and merge the prerequisite and any PR that touches the same files before starting the dependent PR. Use the existing product, eval and repository CI gates.

| Task | Scope | Findings | Depends on | Status |
| --- | --- | --- | --- | --- |
| D01 | Product API persistence and public errors | F-023, F-065, F-066, F-138 | 01 | done · [#128](https://github.com/Onolys/onolys/pull/128) |
| D02 | Product API runtime helpers | F-135, F-136, F-137 | D01 | done · [#131](https://github.com/Onolys/onolys/pull/131) |
| D03 | Engine report and coded-span contract | F-067, F-070, F-083, F-174 | D02 | done · [#133](https://github.com/Onolys/onolys/pull/133) |
| D04 | Engine routes and inactive runtime paths | F-068, F-069, F-142 | D03 | done · [#136](https://github.com/Onolys/onolys/pull/136) |
| D05 | Product routes, rating UI and exports | F-081, F-084, F-085 | D03 | done · #140 (+ #143 follow-ups) |
| D06 | Shared design-system exports | F-082 | D05 | done · #142 |
| D07 | Eval signed recordings and transcript intake | F-090 | 01 | done · [#127](https://github.com/Onolys/onolys/pull/127) |
| D08 | Eval MITI endpoint and run display | F-091, F-092, F-180 | D07 | done · [#130](https://github.com/Onolys/onolys/pull/130) |
| D09 | Eval repository, runtime settings and indexes | F-074, F-075, F-144, F-145 | D08 | done · [#132](https://github.com/Onolys/onolys/pull/132) |
| D10 | Eval dataset formats and CLI | F-088, F-089, F-178 | D09 | done · [#134](https://github.com/Onolys/onolys/pull/134) |
| D11 | Eval compare fixtures and old gold guards | F-179 | D10 | done · #138 (+ #139) |
| D12 | Eval web exports and CSS | F-093, F-094 | D08, D06 | done · #144 |
| D13 | Release and E2E setup | F-035, F-176 | D05, D09, D12 | done · #145 |

## D01 — Product API persistence and public errors

Use production persistence to seed tests that previously called test-only writers. Remove unused usage fields, API error codes and the unused product engine setting. Delete obsolete idempotency, charging, email-task and limit fallbacks for the retired formats. Regenerate affected API contracts and web types. Emulator tests should cover persisted ratings and reports through supported operations, key rotation, usage reservation and retry, and email-task dispatch. Check that supported error codes still appear in the generated contract.

D01 merged as `d55140ba` on a passing product API emulator run and green product, eval and repository gates. The pinned Lychee archive download was restored in [#129](https://github.com/Onolys/onolys/pull/129), merged as `bd308fa3`, with the checksum and offline scan verified by CI.

## D02 — Product API runtime helpers

Remove retired logging marks, test-only entry points and dead runtime symbols. Recheck F-135 against the shared logging implementation from #112. Preserve active privacy filtering and the marker used to install one handler. Recheck the voice relay and its constants after #119, and retain authentication before upgrade and the tested reconnect flow. Use one maintained constant at each retained site. Exercise API logging privacy, voice admission, audio validation and transcription, task dispatch and usage through their production entry points.

D02 merged as `272ed4c7` with green product, eval and repository gates. The product API emulator exercised the production dispatch, storage, usage and logging paths. See the [implementation record](../../../fix-audit-dead-api-runtime-20261201/README.md).

## D03 — Engine report and coded-span contract

Remove the rated, partial and comparison-only report fields and fixtures. Keep current report evidence links and replace the obsolete inline-reference parser with the structured evidence source. Remove the report-major compatibility branch and the indicated browser shims where the supported browser matrix allows it. Delete random-window provenance and unused request seeds, including eval callers that still pass seeds. Update generated schemas and types, web samples and affected docs. Bump the engine version and changelog and relock. Cover whole-session and explicit turn and millisecond spans, evidence references, and current report rendering in engine, API, eval and product web jobs.

## D04 — Engine routes and inactive runtime paths

Remove route aliases and retired per-task routes, unused recording/response-format env knobs and fixture mode switches. Use the fixture client directly in tests. Delete inactive metrics, report configuration, warnings, preset branches, test-only helpers, fixture metadata and the unused dev dependency identified in F-142. Reconcile definitions that D03 already removed. Bump the engine version and changelog and relock. Verify current route selection, supported model payloads, fixture-driven MITI runs, and generated warnings and output. Update route and local setup docs in the same PR.

D04 merged as `bdfa6ce4` with green product, eval and repository gates. The `google-cloud-secret-manager` dev dependency stays because the infra script tests import it. See the [implementation record](../../../fix-audit-engine-runtime-20261201/README.md).

## D05 — Product routes, rating UI and exports

Remove the E2E-only rating flag and obsolete rating UI. Keep normal change-goal entry and recovery for a failed interview save if the supported flow needs it. Drop the old sample-report alias and retire the listed report, timeline and session exports after D03 changes their callers. Update affected docs and fixtures. Check the supported sample and not-found routes, dashboard and report rendering, signed recording, and the interview change-goal path through product web and browser CI.

## D06 — Shared design-system exports

Scan both apps and tests before trimming the design-system public surface. Remove unconsumed components, CSS and assertions that only keep them alive. Keep any internal helpers used by retained components available at their private source. Check product and eval typechecking and builds, and test retained overlays, keyboard interactions and shared table behavior at supported widths.

## D07 — Eval signed recordings and transcript intake

Keep signed recordings as the sole recording intake and expose failure at the relevant upload stage. Remove the multipart recording branch while keeping multipart transcript and gold input. Recheck the ownership, body bounds and validation paths changed in #106 and #110. Test successful signed recordings, failed initiation or transfer, oversized or malformed requests, and successful multipart transcript and gold intake. Use synthetic fixtures and the existing emulator jobs.

D07 merged as `3028c640` with green product, eval and repository gates.

## D08 — Eval MITI endpoint and run display

Remove the single-value endpoint abstraction across run creation, history and compare. Keep history failures visible. Require the current session labels and unit metadata and consume structured run errors. Remove the old compare URL key and its guard test. Update the Firestore query/index contract for supported private and shared history queries if the endpoint field leaves those queries. Verify run creation and history, creator/shared visibility, selectors and compare plots, and current error output across eval backend and web CI.

## D09 — Eval repository, runtime settings and indexes

Remove the product-only index entries, keeping current eval history queries and #111's readiness preflight. Replace test-only repository calls with emulator-backed test helpers. Remove the reported dead settings and collapse duplicated defaults. F-075's `git_sha` now supplies logging through #112, so preserve the revision field in structured logs and converge its configuration readers. Preserve privacy and capacity limits. Verify catalog options, scheduler limits, release index parsing and logging via existing eval and repo CI.

## D10 — Eval dataset formats and CLI

Remove the old full-gold serialization shim and the duplicate single-engine run command, leaving supported fetch, conversion and upload tooling. Remove the reported inactive metrics, converter and origin options. Regenerate affected tracked dataset metadata and fixtures offline. Confirm full and partial gold remain meaningful and record fingerprint changes for the deferred owner re-upload. Apply the core dataset ID rule when changing transcripts or labels. Cover converters, manifest hydration, canonical gold output and dataset CLI commands in eval CI.

D10 merged as `41ee84da64dae683c4d6f4d2b853736ca27d05d1` ([#134](https://github.com/Onolys/onolys/pull/134)). Deferred owner re-upload: every real dataset's gold hash changes on re-convert (full gold now dumps the same keys as partial, adding null metadata keys; labels unchanged, so no new dataset ID). New runs on existing sessions get a new `gold_ref`/session id until re-upload, so Compare will not line up with old runs. Fixture fingerprints (sha256 of canonical gold, first 16 hex, old -> new): automisc-human/smoking-abc123 2d037db1bb78e8f4 -> a4483d11457a1166; casaa-miti-practice/clean 590ab769d98e8d92 -> 7204085145c4aade; casaa-miti-practice/unknown 7d5479ab37603cb2 -> 622b259e4ae01593; mi-tags-sample/mystery-video 97984d0613bcac90 -> c507c25d149179f8; mi-tags-sample/other-video 8893ba83446a6ace -> fe3c85ca71e72f8e; mi-tags-sample/synthetic-video 18ff1cb62a056080 -> 2f1dd2c5e7bfee4b; phac-en/alcohol 5e1481d2035de876 -> 3fb190c3af58abfe; phac-en/smoking 3571c935dd960e40 -> e5840fb801456c04; welivita-mi/counsel-chat-7 ecce4dcca2132365 -> 52c38896f6867f81; welivita-mi/red-123-somesub 606bafa5fb3a8951 -> 56e183001d260338. Real-dataset hashes need the local cache and are produced at re-convert time.

## D11 — Eval compare fixtures and old gold guards

Replace the historical compare-fixture adapter with current cell-shape fixtures, following D10's canonical gold format. Delete the frozen characterization suite and a gold schema with zero retained consumers. Keep converter behavior tests and real comparison assertions. Verify fixture loading, multi-run comparison, label coverage and missing-data behavior through existing eval tests with synthetic records.

## D12 — Eval web exports and CSS

Remove dead components, chart and API exports, stale CSS, and dependencies kept only by those exports or guard assertions. Update the lockfile. Retain chart behavior and responsive coverage for current views. Verify eval build and typecheck, focused chart and comparison tests, and the existing dependency guard in CI.

## D13 — Release and E2E setup

Reconcile the deployment and test setup with #108, #111, #115, #116 and the action-pins PR before changing it. Share release validation, explicit environment-scoped deploy inputs and E2E setup while preserving OIDC and artifact boundaries. Remove any remaining retired engine and web build settings. Keep a canonical app-host list and share the Hosting header policy while preserving environment-specific target selection and CSP behavior. Check actionlint, path routing, release and artifact verifier fixtures, Hosting configuration, the emulator browser journeys and job budgets. Keep the automatic staging and eval deploy workflows disabled as authorized.

## Closure

Record the merged PR, commit and applicable CI for each finding in the master tasks or its linked tracker. Verify any candidate closure from stage 01 against current source and tests. Carry those results forward when reviewing the subsequent duplicates and rules groups.
