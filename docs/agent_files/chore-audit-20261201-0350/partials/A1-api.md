# A1 audit partial: onolys/api

- Agent: A1 (area `onolys/api`: `src/onolys_api`, `tests`, `tools`, `scripts`, `Dockerfile`, `docker-entrypoint.sh`, `pyproject.toml`, `.env.example`, `README.md`)
- Date: 2026-12-01
- Branch/worktree: `chore/audit` at `8db4403`
- Read: `docs/mission.md`, `AGENTS.md`, all `docs/rules/*.md`, objective.md, every file under `onolys/api/src` (static Redoc bundle skipped), tools, scripts, sampled tests.

## Tools run

| Command | Result |
|---|---|
| `.venv/bin/ruff check onolys/api` | All checks passed |
| `(cd onolys/api && lint-imports pyproject.toml)` | 4 contracts kept, 0 broken |
| `npx jscpd@4.0.5 --config .jscpd.json onolys/api` | 2 clones, 35 lines (0.26%), both in `pipeline/reservations.py` |
| `uvx vulture onolys/api/src onolys/api/tools --min-confidence 60` | 96 candidates; each grepped across `onolys/`, `eval/`; confirmed dead ones listed below |
| `npx pyright@1.1.390 --pythonpath .venv/bin/python onolys/api/src` | 132 errors; one real runtime bug (A1-01); rest typing noise |
| `uv export --package onolys-api --no-dev` + `uvx pip-audit -r ... --no-deps` | No known vulnerabilities (376 pins) |
| `pytest onolys/api/tests/transcription/test_google_chirp.py` (no emulator) | 15 passed; none touches `_SdkBackend` (confirms A1-01 is untested) |
| `python -c "... '_client' in dir(_SdkBackend)"` | `client` False, `_client` True |

No live runs, deploys, emulator tests or paid calls. Security (D5) and duplicates (D3) only noted as Info.

## Findings

| id | severity | confidence | dimension | area | rule/mission ref | evidence file:line | proposed fix | fix-PR group |
|---|---|---|---|---|---|---|---|---|
| A1-01 | S2 | high | D2, D6 | api | mission "What it does" (transcribes it) | `onolys/api/src/onolys_api/transcription/google_chirp.py:89` defines `_client`; `:108` and `:113` call `self.client(...)` (AttributeError on every real Chirp submit/poll; runner maps it to permanent `internal_error`). Tests use a FakeBackend only. | Call `self._client(endpoint)`; add a unit test that drives `_SdkBackend` with a stubbed `SpeechClient` (no STT emulator exists, rule 17 allows a lowest-layer fake). See A1-33 for CI type check. | Mission |
| A1-02 | S2 | high | D2, D6 | api | mission "coded_span in ms or turn indices"; principle 4 | `onolys/api/src/onolys_api/rating/validate.py:105-112`, `:208` accept and validate a card `coded_span` in seconds; web collects it (`onolys/web/src/features/rating/card.ts:52`); runs use only the session/run span (`onolys/api/src/onolys_api/pipeline/reservations.py:85,191`). The user's span is stored and silently ignored: whole session is coded. | Owner decision (below). Default: remove `coded_span` from the card schema and web card; span stays on `POST /sessions` / `POST /runs` only. | Mission |
| A1-03 | S2 | high | D1, D4 | api | coding rule 9 (one implementation per piece of logic), rule 16 | Test-only writers in `onolys/api/src/onolys_api/data/docs.py`: `put_rating_revision:189`, `get_rating:196`, `put_report:257`, `create_api_key:315`, `revoke_api_key:335`, `add_usage:347` (only writer of `UsageDoc.tokens`, `data/models.py:345`). Prod writes go through `rating/cards.py` txn, `sessions/publication.py` `publish_report`, `auth/deps.py` `rotate_api_key`, `pipeline/reservations.py`. Tests seed via the unused ones (`tests/helpers/document_builders.py:67,70`). | Delete these functions and `UsageDoc.tokens`; seed tests through the prod functions. | Dead |
| A1-04 | S2 | high | D1 | api | coding rule 10 (state names, limits, ids live in `constants.py`) | State literals outside constants: `data/models.py:23-25,114`; `tasks/errors.py:62-63`; `tasks/runner.py:176` (`"cancelled"`); `pipeline/start.py:47-48`, `:154` (`"current"`), `:234` (`"running"`); `transcription/transcript.py:274` (`("created",)`). Other literals: `pipeline/presets.py:22`, `auth/deps.py:32-33`, `email/providers.py:73,171`, `pipeline/run.py:60`, `tasks/errors.py:82` (engine limits hard-coded in text). | Move each into `constants.py` and import (use `SESSION_*`, `TRANSCRIPT_ID`, `LOCAL_ENVS`). | Rules |
| A1-05 | S2 | high | D1 | api | coding rule 19 (one source of truth for config) | Same values in three places: `onolys/api/src/onolys_api/config.py:75,103` (and the other `Field(...)` defaults) vs `onolys/infra/modules/environment/variables.tf:66-68,160-162` vs `onolys/api/.env.example`. STT ceiling 1200 s in `config.py:92` and `constants.py:177`; 20-min fallback `constants.py:122` vs `max_audio_s` in `stt_providers.yaml`. | One home per value: infra passes every deployed value; Settings keeps no duplicate default (or tf drops its default). Delete `constants.STT_TIME_LIMIT_S`. | Rules |
| A1-06 | S2 | high | D1 | api | coding rule 17 (no hand-rolled vendor SDK mocks when an emulator exists) | `onolys/api/tests/data/test_firestore_client.py:8,21` patch `firestore.Client` to assert constructor kwargs. | Delete the two patched tests (they test the SDK call shape); keep the emulator test at `:26`. | Rules |
| A1-07 | S2 | medium | D1 | api | coding rule 1 (by feature, not layer; "Don't: models/") | `onolys/api/src/onolys_api/data/models.py` holds every feature's documents (RatingDoc, RunDoc, ReportDoc, InterviewDoc, ApiKeyDoc, UsageDoc...); `data/docs.py` holds every feature's named operations. Medium: a shared persistence package may be the intended exception. | Owner decision. Default: keep `data/` for generic store/blobs/paths; move each Doc model and its named ops into its feature folder. | Rules |
| A1-08 | S3 | medium | D1 | api | coding rule 5 (engine = `Engine.run` + one public types module) | api calls engine functions beyond `Engine.run`: `pipeline/engine.py:20-21,72,101` (`make_client`, `LLMConfig`, `fixture_client`), `pipeline/presets.py:13,39` (`list_presets`, `PresetInfo`), `transcription/providers.py:14,66` (`fixture_transcript`), `tasks/errors.py:196` (`is_transient`), `logs.py:26`, `log_event` in 3 files. Rule is Block if read strictly; medium because these are exported from the public package. | Owner decision with A2: amend rule 5 to name the sanctioned helpers, or route them through `Engine`. | Rules |
| A1-09 | S3 | low | D1 | api | coding rule 3 (no if/elif on step kinds in the runner) | `onolys/api/src/onolys_api/tasks/runner.py:169` (`"stt" if spec.step == "transcribe"`); `tasks/queue.py:43-61` (name rule per kind). Low: rule 3 may cover only the engine pipeline runner. Confirm with owner. | Put `stage` and name pattern on `HandlerSpec`; runner reads them. | Rules |
| A1-10 | S3 | medium | D1 | api | coding rule 6 (dev tools not shipped) | Vendored Redoc (`onolys/api/src/onolys_api/static/redoc.standalone.js`, 907 KB) and `api_docs.py` ship in the wheel/image, but the docs router is mounted only in local/test (`app.py:247-248`). | Exclude `static/` and the docs router from the wheel (serve from `tools/` or dev-only extra). | Rules |
| A1-11 | S3 | low | D1 | api | coding rule 2 (split by feature, never by size) | `sessions/sweep_scan.py` is used only by `sessions/sweep.py:41`; `transcription/providers.py:1` says it holds word grouping, which lives in `transcription/__init__.py:103`. | Merge `sweep_scan.py` into `sweep.py`; fix the providers docstring. | Rules |
| A1-12 | S3 | high | D4 | api | coding rule 16 | 9 public error codes never emitted by api or engine: `errors.py:22,24,30,31,35,36,46,47,48` (`invalid_json`, `schema_violation`, `empty_assessment`, `duplicate_ids`, `too_many_turns`, `too_many_sections`, `missing_parameter`, `unknown_pack`, `input_rejected`); history comment `errors.py:50`; mirrored in contract schema and `onolys/web/src/api/schema.d.ts:709`. | Remove from `ERROR_CODES` and the contract; regenerate contracts and web types. | Dead |
| A1-13 | S3 | high | D4 | api | coding rule 16 | Dead setting/env var `prod_engine` / `PROD_ENGINE`: `config.py:83`, `.env.example:22`; never read in api (eval has its own). | Delete both. | Dead |
| A1-14 | S3 | medium | D6 | api | mission principle 3; coding rule 17 (no guards for settings prod never sets) | Silent 20-min fallback: `audio/rules.py:68-70` catches any preset error and publishes the default limit; `pipeline/presets.py:98-99` returns the default for an unknown provider/model; `audio/validate.py:131` (`settings or Settings()`) and `:206` (default when `max_audio_s`/`stt` missing). | Fail loudly (presets are validated at startup); make `settings` and `max_audio_s` required. | Rules |
| A1-15 | S3 | medium | D6, D2 | api | mission principle 2 (never invent) | `transcription/transcript.py:249-253` defaults an unknown upload language to `"en"`, while `transcription/__init__.py:177` says "never defaulted to English" and the STT path keeps the session language (`data/models.py:260`). Two rules for one value. | One rule: keep unknown (or `auto`) for both paths. | Mission |
| A1-16 | S3 | medium | D1 | api | coding rule 17 (no branches for settings prod never sets) | `queue is None` branches: `pipeline/start.py:75,178,245`, `audio/uploads.py:79`, `voice/service.py:109`, `email/service.py:184`, `sessions/deletion.py:159`; plus `_NoQueue` `app.py:72`. Deployed config always has a queue. Also two TASKS_QUEUE formats `tasks/queue.py:131`. | Always build a queue (InProcessQueue locally); drop the None paths and one queue-name format. | Rules |
| A1-17 | S3 | medium | D7 | api | judgement; coding rule 18 | Rating card validated twice: `rating/validate.py:56` (JSON schema: maxLength, min/max, additionalProperties) and `:72` (`_pack_issues` re-checks the same limits by hand); `:128-133` dedupe hides the overlap. Legacy "pack" naming `:72,:198`. | Keep schema validation plus the one extra order check; delete the rest. | Duplicates |
| A1-18 | S4 | high | D4 | api | coding rule 16 | Legacy handler marks nothing sets: `logs.py:51,213-214`; dead `has_handler` `logs.py:209` (tests only). | Delete. | Dead |
| A1-19 | S4 | high | D4 | api | coding rule 16 | Dead constants: `constants.py:158` (`AUDIO_CHECK_RESULTS`; code uses literals `audio/validate.py:183-187`), `:169` (`STUB_HINT_KEY`; literal used at `pipeline/engine.py:101`, `pipeline/run.py:178`, `transcription/transcribe.py:212`, `transcription/providers.py:104`), `:177`, `:243` (`STATUS_FIELDS`, tests only), `:347` (`SCENARIO_PUBLIC_FIELDS`; duplicated by `voice/service.py:312`). | Delete or use the constant at every literal site. | Dead |
| A1-20 | S4 | high | D4 | api | coding rule 16 | Dead symbols: `BlobStore.move` `data/blobs.py:52,146`, `data/local_blobs.py:94`; `TaskRunner.has` `tasks/runner.py:103`; `_Stop` `voice/relay.py:58,176`; `INPUT_SAMPLE_RATE` `voice/provider.py:31`; `error_responses` `errors.py:151`; `transcribe()` `transcription/providers.py:216` (tests only); `reserve_run` `usage/limits.py:196` (tests only); registry alias `"google_chirp"` `transcription/providers.py:182` (yaml uses `google`); `AudioRef.local_path_fn` `transcription/__init__.py:39,85` (never consumed; temp dir never removed); `UserDoc.prefs/expiry_days` `data/models.py:78-79`; `get_usage_doc` `data/docs.py:358`. | Delete each; move test-only helpers to `tests/helpers`. | Dead |
| A1-21 | S4 | high | D4 | api | coding rule 16; mission context (no users) | Back-compat text/handling: `data/docs.py:385` (older idempotency records), `usage/charge.py:49` ("released before this field existed"), `email/service.py:119` (keep task shape for queued deliveries), `config.py:92` ("old flat limit"). | Remove the compat handling and comments. | Dead |
| A1-22 | S4 | medium | D6 | api | mission principle 3; judgement | Errors swallowed without signal: `voice/relay.py:133` (any auth error, incl. 503 cert fetch, becomes 4401, no log); `tasks/runner.py:271-272`; `sessions/sweep.py:134-140`; `data/routes.py:50-51` (any error -> 404); `email/providers.py:127-128,156` (log shows `AdapterError`, original class lost). | Log `exc_class` (no text) and narrow the excepts. | Rules |
| A1-23 | S4 | medium | D6 | api | judgement | Silent defaults on engine output: `pipeline/run.py:256` (`schema_version` -> `""`), `:264` (`run_info` fallback to `report["run_info"]`), `pipeline/engine.py:113` (`n_runs or 1`). | Require the fields; fail the run if missing. | Rules |
| A1-24 | S4 | high | D7 | api | coding rule 10; judgement | Two names for one value: re-export aliases `audio/rules.py:8-28`, `transcription/providers.py:18-25`, `transcription/transcribe.py:41-43`, `transcription/transcript.py:12-15`, `transcription/__init__.py:18`, `data/local_blobs.py:13,16`; `STEP` `constants.py:317` and `transcription/transcribe.py:58`; alias `constants.py:321`; equal `DEADLINE_S`/`RUN_DEADLINE_S` `constants.py:311-312`; `FailureKind` `data/models.py:114` vs `Kind` `tasks/errors.py:62`. | Import from `constants.py` under one name; delete aliases. | Rules |
| A1-25 | S4 | high | D7 | api | judgement | Misleading text: `sessions/routes.py:166` ("no sweeper job is needed"; scheduler exists `onolys/infra/modules/environment/main.tf:78`); `pipeline/run.py:17` (`charging.should_refund`); `usage/charge.py:5` (eval reuses: it does not); `data/models.py:120` ("both repos"); `audio/validate.py:4`; `voice/service.py:425` ("30 seconds", configurable); `Dockerfile:2`, `docker-entrypoint.sh:2` (voice mode); `constants.py:291` ("Placeholders" shown to users as durations). | Correct each sentence. | Rules |
| A1-26 | S4 | high | D7 | api | judgement | Stale `api/` paths and job names: `onolys/api/README.md:10-12,20,29,33,45,50-51`; `onolys/api/pyproject.toml:63-64,114-115` (`api-emulator`, `nightly.yml api-nightly` do not exist: `prod-api-emulator`, `prod-nightly.yml`); `tools/measure_validate_memory.py:3`; `docker-entrypoint.sh:3`. | Rewrite to `onolys/api/...` and current job names. | Rules |
| A1-27 | S4 | medium | D7 | api | judgement (wrong layer) | Private cross-module imports: `pipeline/run.py:57` (`_run` from transcription), `voice/service.py:40` (`_refuse`), `api_docs.py:106` (`_STATUS_TEXT`). | Make one public helper each (e.g. `run_sync` in a shared module). | Rules |
| A1-28 | S4 | medium | D7 | api | judgement | Three logging paths: `logs.emit`; engine `log_event` at `rating/validate.py:134`, `transcription/__init__.py:145,159,163`, `voice/provider.py:455`; stdlib logger `pipeline/presets.py:21,78`. | Use `logs.emit` in api code. | Rules |
| A1-29 | S4 | low | D7 | api | judgement | Small sense issues: `config.py:156` `validate` shadows `BaseModel.validate`; `voice/relay.py:144` reloads voice YAML per connection (`app.py:139` loads it once); `email/service.py:122` sentinel `uid="-"`; `sessions/routes.py:100,238` `free_run` = `bool(interview_id)`; `api_docs.py:83-85` hand-kept status table; `rating/validate.py:241` twin of `is_no_rating`; `voice/service.py:214` variable-length tuple. | Rename/remove case by case. | Rules |
| A1-30 | S4 | low | D1, D7 | api | coding rule 14 | `onolys/api/tests/email/` has no `__init__.py` (siblings do); `tests/data/test_firestore_emulator.py:13` tests the emulator, not our code; no mirrored tests for `ids.py`, `http.py`, `sessions/publication.py`, `sessions/sweep_scan.py`. | Add `__init__.py`; delete the emulator smoke test; mirror names. | Rules |
| A1-31 | Info | high | D3 | api | coding rule 18 | `pipeline/reservations.py:21` (`start_first_run`) and `:113` (`start_run`) are near clones (jscpd: 2 clones, 35 lines). | For D3 auditor: one parameterized start transaction. | Duplicates |
| A1-32 | Info | high | D3 | api | coding rules 18, 19 | `_drop_pointer` `data/docs.py:76` = `sessions/publication.py:18`; identical refs `sessions/creation.py:64`, `pipeline/start.py:61`, `sessions/input_routes.py:126`; `usage/limits.py:142-154` vs `usage/routes.py:17-27`; `constants.py:12` "keep in sync" with web; `errors.py:20` mirrors hand-written contract enum. | For D3 auditor. | Duplicates |
| A1-33 | Info | high | D7 | api | judgement | pyright reports 132 errors on `onolys/api/src`; no type check runs in `.github/workflows/prod-ci.yml` `prod-api-unit` (ruff + lint-imports only). A type check would have caught A1-01. | Owner decision: add a scoped pyright/mypy job (start with `reportAttributeAccessIssue`). | Rules |
| A1-34 | Info | medium | D7 | api (cross-area docs) | docs rule 2 | `docs/reference/infra.md:269` says "There is no scheduler" and stale check uses `updated_at`; code has the Cloud Scheduler sweep and uses `stage_started_at` (`sessions/sweep.py`). | For docs auditor. | Rules |
| A1-35 | Info | medium | D7 | api | docs rule 1 (intent) | `onolys/api/README.md` carries reference docs (upload/validate behaviour, test commands) outside `docs/`. | Move content to `docs/`; keep a short pointer README. | Rules |
| A1-36 | Info | low | D4 | api | judgement | `onolys/api/tools/measure_validate_memory.py` is a one-off measurement script. | Owner: keep or delete. | Dead |
| A1-37 | Info | low | D2, D6 | api | mission | A1-01 needs a live confirmation (see Owner checks). | Owner check. | Mission |

Security (D5) note: nothing exploitable found in area. Relay checks origin before accept; task routes need Google OIDC outside local/test, and config refuses local/test on Cloud Run; signed local blob URLs are HMAC-checked.

## Owner decision candidates

1. Card `coded_span` (A1-02). Default: remove it from the rating card schema and the web card; the span is set only on session create or run start (ms or turns). Consequence: web rating form loses the two time fields; no data migration needed (no users).
2. Unused public error codes (A1-12). Default: remove the 9 codes from the API, contract schema and web types. Consequence: public enum shrinks; regenerate contracts.
3. `data/` layering (A1-07). Default: move per-feature Doc models and named ops into their features. Consequence: large mechanical refactor touching most modules and eval imports; alternative is to amend rule 1 to allow one persistence package.
4. Engine surface (A1-08, with A2). Default: amend rule 5 to list the sanctioned helpers (`make_client`, `fixture_client`, `list_presets`, `log_event`, `is_transient`). Consequence: rule matches code; otherwise the engine needs new `Engine` methods.
5. Unknown transcript language (A1-15). Default: keep it unknown on both paths instead of `en`. Consequence: engine/report must accept an unknown language.
6. Redoc and API docs in the prod image (A1-10). Default: drop from the wheel. Consequence: local docs need a dev install path.
7. Upload-limit fallback (A1-14). Default: fail with 500 and an ERROR log instead of publishing 20 min. Consequence: a broken preset config breaks the upload page loudly.
8. CI type check (A1-33). Default: add a pyright job limited to attribute/call errors. Consequence: one more CI job (must stay under 5 min, infra rule 1).

## Owner checks (live only)

- A1-01: in staging, upload a short recording with `ADAPTERS=real` (or read prod/staging logs for `step_failed step=transcribe` with `exc_class=AttributeError` or `error_code=internal_error`). Expect failure until fixed. The `live` test `onolys/api/tests/transcription/test_real_stt.py` would also show it.
- A1-16: confirm the deployed `TASKS_QUEUE` value format (short name or full path) before dropping one branch.

## Rule tick-list

- coding-rules rule 1: checked, 1 finding (A1-07)
- coding-rules rule 2: checked, 1 finding (A1-11)
- coding-rules rule 3: checked, 1 finding (A1-09)
- coding-rules rule 4: n/a to area (engine evaluations)
- coding-rules rule 5: checked, 1 finding (A1-08); import-linter contracts kept
- coding-rules rule 6: checked, 1 finding (A1-10)
- coding-rules rule 7: checked, 0 findings
- coding-rules rule 8: checked, 0 findings
- coding-rules rule 9: checked, 1 finding (A1-03)
- coding-rules rule 10: checked, 2 findings (A1-04, A1-24)
- coding-rules rule 11: checked, 0 findings
- coding-rules rule 12: checked, 0 findings (no spec/planning ids in api docstrings)
- coding-rules rule 13: n/a (Defer)
- coding-rules rule 14: checked, 1 finding (A1-30)
- coding-rules rule 15: n/a to area (no UI)
- coding-rules rule 16: checked, 6 findings (A1-12, A1-13, A1-18, A1-19, A1-20, A1-21)
- coding-rules rule 17: checked, 3 findings (A1-06, A1-14, A1-16)
- coding-rules rule 18: checked, 1 finding (A1-17) plus Info A1-31, A1-32
- coding-rules rule 19: checked, 1 finding (A1-05)
- core-rules rule 1: n/a to area (no engine/protocol code in api)
- core-rules rule 2: n/a to area (no dataset items)
- design-rules rules 1-6: n/a to area (no app UI; local-only Redoc page and email templates only)
- docs-rules rule 1: checked, 0 findings (Info A1-35)
- docs-rules rule 2: checked for api-adjacent claims, 0 in area (Info A1-34 is cross-area)
- docs-rules rules 3-8: n/a to area (no pages under `docs/` owned by api)
- docs-rules rule 9: n/a (needs PR history, out of scope)
- infra-rules rule 1: n/a to area (CI jobs not in area)
- infra-rules rule 2: checked, 0 findings (only one no-emulator test file run locally)

Totals: S1 0, S2 7, S3 10, S4 13, Info 7.
