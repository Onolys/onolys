---
status: done
summary: NEEDS_CHANGES — PR #86 full-branch review (dev-review personas + independent PRD and rules audits)
date: 2026-11-29
---
# Review — 2026-11-29 — full branch (PR #86)
Diff: origin/main...470a474d   Personas: Bug Hunter (PASS), Security (PASS), Architect (NEEDS_CHANGES); plus independent PRD/TASKS audit and rules 1-17 + design-rules audit.

## Verdict: NEEDS_CHANGES

Rule wins over PRD where they conflict (owner instruction: strictly follow docs/rules). Owner memory: remove all legacy/compat code, never ask.

## Must-fix — rules (Block)
- R5 scripts/ci/validate_staging_llm.py:13-14 imports onolys_engine.errors / onolys_engine.llm.routes; deploy-prod.yml mounts it. Export a public validation fn + ConfigError from onolys_engine.
- R5 api transcription/providers.py:65 and pipeline/fixtures.py:13-90 reach engine fixture folder via Engine.load(...).folder and match engine response-model names/prompt keys. Expose public engine fixture/stub API; one loader.
- R5/R14 engine/tests/tools/test_staging_llm_preflight.py tests a scripts/ci script; move.
- R1 engine/src/onolys_engine/models/ layer folder; api/src/onolys_api/routes/ layer folder → move into features.
- R9/R17 web/tests/api/firestoreListener.test.ts vi.mock firebase → Firestore emulator; drop resetFirestoreForTests from web/src/api/firestoreListener.ts:19.
- R9 web/tests/helpers/statusSource.ts in-memory onSnapshot fake → Firestore emulator.
- R9 api transcription/transcribe.py:105-119 bare-string handle branch for fakes.
- R10 api pipeline/run.py:56 MAX_PROGRESS redefined; raw state names (audio/uploads.py:67,84, pipeline/start.py:38-39, pipeline/reservations.py:35, pipeline/run.py:141); "miti" literal config.py:68, providers.py:65; "chirp_3" google_chirp.py:184; "demo-onolys" data/store.py:50; limits/TTLs in voice/relay.py:42-47, logs.py:47-49, data/models.py:17,35, data/blobs.py:16, auth/deps.py:56-57, routes/runs.py:59, http.py:67, voice/gemini_live_vertex.py:29, google_chirp.py:18, errors.py:17.
- R10 engine validate.py:12-13, models/result.py:25-34, models/report_base.py:10-16 constants outside constants.py.
- R10 web RetryButton.tsx:4, useSessionStatus.ts:49, progress.ts:19, SessionsPage.tsx:29, uploader.ts:38, interview/audio/dsp.ts:3-6; constants.ts:38-42 path helpers rewrite path strings (use generatePath from ROUTES).
- R10 infra/identity.tf:30 hardcoded custom_domain.
- R11 ERRORS dict in ~10 api routes/*.py + app.py:59; engine _CACHING (llm/models.py:13, llm/routes.py:46) and _MODES; usage-counter tuple engine.py:112 vs scoring/provenance.py:14; RunUsage/RunInfo twice (models/engine.py, models/run_info.py); Offset twice (result.py:38, report_base.py:18); LITELLM_LOGGERS api logs.py:54 vs engine constants.py:123; MITI disclaimer copied in 4 prompts; *_providers.default.yaml duplicating infra/<env>; web rating.schema.json hand copy.
- R15 web ConfirmDialog.tsx generic dialog → @onolys/common; CodedTranscriptDialog hand-rolled <dialog> → common Dialog; UsageBar.tsx:8 [&_meter] overrides → fix in package.
- R16 deploy-prod.yml:128-147,198-199,285-296 + check_config.sh:5-14 + scripts/ci/test_prod_rollback.sh historical-rollback compat (no PRD covers it); api tasks/errors.py:101-114 UPLOAD_FAILURE_CODES, :141-143 unused attempt param; pipeline/run.py:140-146 older-report branch; data/docs.py:384 uid-less records; sessions/sweep_scan.py:17 legacy case (+test_sweep_fairness.py:90-92); web statusListener.ts:12,18 optional fields for older docs; engine transcript.py alias shim; engine safe_log.py:12 logger named "miti"; infra variables.tf:188 legacy bucket name; seed-secrets.py:103 --env eval; test_seed_secrets.py:88-91 legacy guard; environment.tftest.hcl:215-227,342 eval guards; domains.tf:1,12-13 migration comments; api/pyproject.toml:74 transitional comment, :122-129 orphan [tool.mutmut] + test_dev_script_and_image.py:173 + .gitignore mutmut lines; web constants.ts:47 stale comment; usage/singleConsumer.test.ts:19-21 guard test; firestore.indexes.json eval_runs override + firestore.rules eval comments.
- R17 engine/pyproject.toml:10 unused tenacity; api data/store.py:47-55 re-implements SDK emulator handling; config.py:141-200 manual range checks (use Field constraints); data/blobs.py:198-207 os.environ bypassing Settings; auth/deps.py:57,146-156 hand-rolled bounded set (cachetools); engine litellm_client.py:304-317 custom backoff; web upload/config.ts SP01_GATE never-set branch; infra seed-secrets.py:69-97 hand-rolled Secret Manager REST client; web/vite.config.ts:11-25 custom theme-init plugin (02 D11 says copy to public/).

## Must-fix — PRD/TASKS
- 03 R9 scripts/ci/test_workflow_run_guard.py still exists; dead tooling tests test_verify_staging_release.cjs, test_hosting_targets.sh, test_required_gate.py.
- 01 R3 spec ids: web report/sample.ts:3 and full rule-12 list (google_chirp.py:5, api tests/audio/test_validate.py:48, upload/config.ts Sp01Gate, SetupFields.tsx:4, InterviewPage.tsx:183, rules.test.mjs:28,153, infra *.tf/*.yaml headers, seed-secrets.py:2, engine fixtures expected.yaml:727 + README.md:32, api/README.md:21,24, api/tests/tasks/test_errors.py:323 `_d6`).
- 01 R7 dead fallbacks: pr_preview.sh:18-19 defaults, _deploy-cloudrun.yml:7,90-91 vars fallbacks.
- 06 AC per-job before/after CI times missing from PR body; ci.yml timeout-minutes 10 → 5.
- 06 R7 tests root: mirror source (test_safe_log, 4 logging files → test_logs.py, contracts/quickstart/dev-script/factory tests); test_config.py prune to PRD shape; leaf contracts allow_indirect_imports=true.
- 08 R5 nightly.yml:41-42,69 manual firebase-tools install → setup-emulators action.
- Docs: docs/README.md:7 design-rules row; 02 PRD/TASKS v0.4.1; 06/08 TASKS "hosted pending" statuses; deploy-staging.yml:136 stale comment.

## Notes (Flag)
- R2 files > ~400 lines: ReportView.tsx 513, voice/relay.py 496, data/docs.py 407, litellm_client.py 405.
- R6 api/scripts/measure_validate_memory.py → api/tools/.
- R7 SttAdapter Protocol + BaseSttAdapter; LocateConfig/FuzzyConfig seam with one constant; TokenVerifier injection seam never used; inheritance >1 level (report models, InputError chain, LLMRateLimited chain).
- R8 data/docs.py create_session, get_idempotency, put_transcript wrappers carry logic.
- R14 api tests/routes vs feature route tests; web tests/helpers/*.test.ts.
- Design D6 UtteranceLink [n] button label; ReportView.tsx:481 report ID not copyable.
- Bug: infra/scripts/seed-secrets.py:104 default --project onolys with --env staging targets prod project.

## Not changed (owner / post-merge)
- infra/identity.tf retired_authorized_domains: live apply pending (09 Tasks 10-12); delete after apply.
- engine-v1 tag, 09 Tasks 10-12, Firefox/WebKit nightly, owner visual glance.

## Next step
dev-code light mode over this list, then re-review, then dev-ship (PR open → push directly).
