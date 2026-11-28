# Review correction — generated prompt schemas and prompt provenance

Branch: `refactor/revamp`; starting HEAD `e00ac885`. Continued in the existing worktree after `git pull --ff-only` returned `Already up to date.` Read project instructions, mission, coding rules, 05 PRD and Task 7 acceptance artifact. This is the single combined review correction requested after Task 7. No TASKS edit, provider call, new branch/worktree, push or PR.

## Changes

All four model steps render their model-visible output schema through `steps.prompt.output_format`, which calls the exact response model's `model_json_schema()` without sorting keys. Coding constructs its response model once, uses it for rendering, and keeps it for every batch/retry; globals likewise constructs it before rendering and reuses it for sending. Tips uses the existing `TipsResponse` class; single uses its existing combined response model. Response model definitions and provider schemas are unchanged, including property order (`volleys`, `globals`, `tips` in single).

Deleted the three handwritten `*_output_format.md` fragments. Behavioral instructions remain shared once:

- Coding's exactly-once volley coverage, empty volley list allowance and utterance order moved into `coding_rules.md`. Its existing rules already specify verbatim clinician-only quotes within one turn, null for uncoded utterances, and rationales.
- Globals' every-id coverage, one-turn quotes and empty citation lists moved into `globals_rules.md`. Its existing rules already require verbatim evidence and cited poor practice.
- Tips' item-id membership, corrected sets after `violations`, and English/quote-language wording moved into `tips_rules.md`. Its existing rules already specify seven impact-ranked tips, one clinician turn per quote, replacement wording distinct from the quote, and per-item/per-turn limits. Existing alternative-language wording is preserved.

MITI's three framing templates now introduce the generated JSON schemas. Split still references these templates directly. Single's framing file and schema are unchanged, but the relocated shared behavioral wording increases its rendered system prompt by 572 characters (29,133 → 29,705). Its one offline reply was therefore deliberately re-keyed along with its affected payload golden, as authorized.

Prompt reads now record the actual pipeline reference and content hash on dictionaries belonging to the current `RunCtx`. Shallow parallel/repeat contexts share those dictionaries; separate engine runs receive fresh dictionaries. `report.build` consumes the recorded sources instead of globbing the evaluation's local folder. This includes split's `../miti/prompts/{code,globals,tips}.md`. Tips records its sources separately, preserving evaluation/tips provenance plus the actual report layout reference; MITI's existing coverage of all three framing files remains. Shared instructions, definitions and few-shot content remain covered by the protocol pack hash. The runner has no new stage awareness or configuration.

## Reviewed offline golden changes

Replayed the known fixture replies through `FixtureClient`; no model ran. The 20 MITI request payloads across `good_practice`, `good_practice_n3`, `poor_practice`, `batch_edge` and `reflection_answer` change only their first framing message. Every remaining request role/cache mark, session/user message, payload option, stored report, aggregate and warm-up expectation stays identical. The three split payloads change framing; single's one payload changes only the relocated behavioral prose. All recorded reply bytes remain identical under their new keys. Old one-shot keys were removed after verifying the new request keys.

MITI and both one-shot current golden reports retain identical masked content. Their current provenance was refreshed: pack hash and MITI framing hashes change; split gains its missing framing hashes in `run_info.miti` and the tips framing hash in `run_info.evaluation`. Equivalence baselines retain their reports verbatim. The hand-authored `expected.yaml` is untouched; a separate offline run checks every run's complete count dictionary against it for all five cases above.

The real `regen_goldens.py` command for each of `miti`, `oneshot-single`, `oneshot-split` returns `No changes.` after recording. Comparing with starting HEAD confirms no change to response models, engine report/result schemas, API local report schema, OpenAPI/public schemas or the hand-count oracle.

## Regression and checks

New focused split regression runs three repeated parallel readings and checks report/artifact provenance against all three actual framing files, with tips/layout provenance distinct. Before implementation: **1 failed**, with `run_info.miti.prompt_hashes == {}` instead of the expected three shared prompt hashes. After implementation: **1 passed**. No prompt-source or Jinja tests were added; an existing render test now supplies an empty output-format variable because behavioral fragments no longer own it.

```sh
uv run --package onolys-engine pytest engine/tests/evaluations engine/tests/test_equivalence.py engine/tests/test_golden.py engine/tests/steps engine/tests/scoring engine/tests/test_protocol.py engine/tests/test_runner.py engine/tests/test_loader.py engine/tests/test_check_input.py engine/tests/models engine/tests/tools/test_regen_goldens.py engine/tests/llm/test_fixture_client.py engine/tests/llm/test_litellm_client.py engine/tests/llm/test_send.py -q --disable-warnings
```

**616 passed, 13 warnings in 20.17s** (dependency warnings). A prior run had two fixture misses because the temporary stale-key cleanup script used `TipsResponse` for every request kind; correcting that script to use each recorded schema's title restored the exact new keys. No runtime change was needed for those misses.

```sh
uv run --package onolys-api pytest api/tests/test_eval_engine_resolution.py api/tests/test_adapters.py api/tests/test_acceptance_flow.py api/tests/test_contracts_cli.py -q --disable-warnings
uv run --package onolys-api pytest api/tests/test_run.py -k 'full_stub_flow and fake' -q --disable-warnings
```

**61 passed in 1.74s**; **1 passed, 97 deselected in 0.25s**. Includes the engine adapter's FixtureClient and API stub flow.

From `web/`, Node **v22.23.4**:

```sh
/root/.firebase-tools/node_modules/.bin/firebase emulators:exec --only auth --config ../api/firebase.json --project demo-onolys 'npm run test -- tests/mocks tests/features/report'
npm run check:api
```

**12 test files / 229 tests passed**, emulator script exit 0; public API/report TypeScript regeneration and staleness check exit 0 with no generated diff. Existing Vite native-config-loader advisory remains.

`uv run --package onolys-engine ruff check engine` → **All checks passed!** `git diff --check` → clean. Engine/golden tests validate unchanged report schemas, and the recorded one-shot provider schemas are equal to starting HEAD. No significant unanticipated behavior divergence occurred.

## Remaining owner / later gates

Certified-coder wording review remains owner-only. Full dev-ship suites, CI, push and PR are outside this correction's authorized scope. The parent orchestrator owns independent review of this commit.
