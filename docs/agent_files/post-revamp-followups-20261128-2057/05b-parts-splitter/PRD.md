---
status: approved
summary: Engine-only: new `segment.parts` step (pysbd sentence splitter + thin custom pass, stable part ids), the ONE combos table (allowed segment x coder x add-on combinations) used as a mandatory pipeline load check, with the add-on named in each pipeline YAML, public engine exports for eval SP05a (`build_volleys`, code-merge function, segment-params accessor), engine version bump; `miti` output unchanged.
date: 2026-11-29
---
# PRD: 05b Parts splitter, combos table, load check

Repo/branch: Onolys/onolys, `feat/parts-splitter` (new, off main after SP01 merged) · Depends on: 01 (engine-v2 + CHANGELOG + `engine_version()`) · Owns: `engine/src/onolys_engine/{steps/segment.py, steps/score.py (merge function extraction only), state.py, loader.py, engine.py, constants.py, public.py, __init__.py, combos/*}`, `steps/llm_code.py` + the `llm.oneshot` step (optional `with.addon` key and add-on injection only), tests, CHANGELOG line, pyproject minor + root `uv.lock` relock. Does not own: `miti-parts` evaluation, part-id prompting, batch `{volleys|parts}`, merge-per-volley, `segment-parts.md`, the `parts + llm.code_batches` row (SP05c); `code.jev`, the `parts + code.jev` row, `kind:` in models.yaml, `check_kind`, LiteLLM upgrade (SP05d); any eval repo change.

## Instructions for builders
- No legacy or backward compatibility: no one uses the services yet. Do not write migrations, aliases, dual-read/dual-write, shims, old-name fallbacks, or phased rollouts kept only for compatibility; hard-cut, delete old data/names, redeploy (coding rule 16).
- Agents do every step they can themselves (code, tests, Terraform plan/apply, gh variable/secret moves, deploys, cloud cleanup). Only steps listed in [owner-actions.md](../owner-actions.md) are for the owner.
- Follow docs/rules/*.md (coding, design for UI, infra for CI/tests, core-rules once SP01 lands); file-length guideline is 500 lines.

## Blocked on
| Needs | From SP | What exactly (interface/file/merged state) | Can start before it? (which requirements can be built first) | Blocks at |
|---|---|---|---|---|
| Engine version scheme | 01 | Merged to onolys main: `CHANGELOG.md` + parser test, `engine_version()`, engine at `0.2.0`/`engine-v2` | Yes: R1 splitter, R2 `Part`, R4 combos table, R5 load check, R6 add-ons, R7 public exports touch none of 01's files (unit tests included) | R9 only: version bump + CHANGELOG entry (needs 01's file and parser) and PR merge |

## TL;DR
Add `segment.parts` (splits each volley's clinician turns into numbered parts, tiling the text, with offsets) and `combos/combos.yaml`, the single table the loader checks every pipeline against: it lists the allowed (segment, coder, add-on) combinations and nothing else. The pipeline YAML itself names its segment step, coder step and add-on (coding rules 3-4); load fails when that combination is not in the table. The table lists only combos that work today (volley rows); SP05c and SP05d each add their own row when their coder exists (no `planned` rows, rule 16). The engine also exports what eval SP05a needs (`build_volleys`, a code-merge function, segment params). No existing pipeline or output changes; goldens prove it.

## Problem
- Brainstorm PR group 5 needs parts as the unit coders label; no splitter exists (follow-ups.md s2 called it `segment.units`, `u1..uN`; never built). [verified: grep 'segment.units' engine/src → no hits]
- Eval SP05a needs volley building and the MITI merge rules from the engine; neither is public today (private `steps.segment.build_volleys`, merge logic inside the `rules.apply` step in `steps/score.py`). [verified: public.py exports neither]
- Nothing stops a bad pairing (parts + a coder that reads volleys). Loader checks only step existence and `with` keys. [verified: loader.py docstring + `_step_call`]
- Prompt wording per segment kind has no home; `code.md` is volley-worded and hash-frozen by goldens. [verified: tests/test_golden.py `test_recorded_files_are_keyed_by_the_requests_the_engine_sends`]

## Goals / Non-Goals
**Goals:** splitter with stable ids and offsets; one combos table + load check + add-on lookup; public exports for eval; version bump + changelog; `miti`, `oneshot-single`, `oneshot-split` byte-identical.
**Non-goals:** coding parts, batching by parts, merging parts to volleys, Jev, `kind` in models.yaml, new evaluation ids, eval/web changes, non-English splitting rules.

## Requirements
**R1 `segment.parts`** (`@step("segment.parts", reads={"turns","volleys"}, writes={"parts"})`, no `with` keys). Runs after `segment.volleys` (load check enforces order). For each volley, for each of its turns in order, split the turn text; every character belongs to exactly one part (tiling), then whitespace-only parts are dropped and kept parts trimmed (offsets point at trimmed text).
- Sentence boundaries for `. ? !` (closing quotes/brackets, numbers `3.5`, abbreviations, initials, `...`) come from `pysbd` (`pysbd.Segmenter(language="en", clean=False, char_span=True)`, which returns offsets so tiling holds). A thin custom pass over each pysbd sentence then splits after `;` and `:` and at `—`, `–` and spaced ` - `; the dash stays with the LEFT part. Never split inside numbers (`10:30`, `1,000.50`) or at intra-word hyphens. Extra abbreviations pysbd lacks (e.g. `etc` handled as sentence end) live in `constants.py` (rule 10), not in the step.
- Capitalisation is not required after a split (transcripts are often lowercase); `clean=False` keeps offsets exact.
- Library check (rule 17), `[verified: pypi.org/pypi/pysbd/json 2026-11-29]`: pysbd 0.3.4, MIT, pure Python wheel 71 KB, no dependencies, `requires_python>=3`; last release 2021 (unmaintained but stable, English rules only, matches the non-goal of non-English splitting). Suitable and small: default is to use it (adds `pysbd` to `engine/pyproject.toml` + root `uv.lock`). If the builder finds it unusable (offsets drift, a golden-text case fails that a small fix cannot cure), the builder records why under Decisions row 9 and falls back to a regex splitter; no silent fallback.
**R2 Data shape.** `State.parts: list[Part]`, run-invariant (set once, like `volleys`).
```python
@dataclass(frozen=True)
class Part:
    id: str          # "p{turn_no}.{part_no}", e.g. "p12.3"
    turn_id: str     # the transcript turn it lies in
    volley_id: str   # volley at segment time (v1..vN)
    start: int; end: int   # code points into that turn's text (same convention as Instance)
    text: str        # turn.text[start:end]
```
`turn_no` = 1-based position of the turn in the full `request.transcript.turns`, `part_no` = 1-based among kept parts of that turn. Ids depend only on the transcript text, so are identical across repeats and re-runs; `p` prefix avoids clashing with volley ids (`v1`, `v1.2`).
**R3 Merge-ready, nothing merged here.** A coded part maps 1:1 to an `Instance(turn_id, start, end, quote=text, code, volley_id=part.volley_id)`, so SP05c reuses the merge function/`score.count`; `segment.split_on_reflection` already rewrites `volley_id` from `turn_id`, so `Part.volley_id` is the pre-split volley only. SP05c owns the merge.
**R4 Combos table** `engine/src/onolys_engine/combos/combos.yaml` (ships in the wheel), columns: `segment` (`volley|parts`), `coder` (step name), `addon` (the allowed add-on file in the same folder, or `none`). The table is a check only: it never supplies a value to a pipeline. No `status`, no `model_kind` column (SP05d adds `kind` handling together with its first use).
| segment | coder | addon |
|---|---|---|
| volley | llm.code_batches | none |
| volley | llm.oneshot | none |
Pipeline side: the coder step declares its add-on as `with: {addon: <file>}` (new optional `with` key of `llm.code_batches` and `llm.oneshot`; absent = `none`; file resolved in `combos/`). Existing pipelines name none, so their YAML does not change. Notes: `volley + llm.oneshot` is needed or `oneshot-single/split` would fail load. No 0-byte add-on file: `none` means no add-on. SP05c appends `parts + llm.code_batches` (with `segment-parts.md`); SP05d appends `parts + code.jev` and adds the model-kind column.

**R5 Load check** (in `load_pipeline`, after step/`with` checks). Read segment = `parts` if the pipeline has `segment.parts`, else `volley` if `segment.volleys`, else none; coder = the pipeline's `llm.code_batches | llm.oneshot | code.*` step; add-on = that step's `with.addon` (absent = `none`). A pipeline with no coder step is not checked. Fail with `ConfigError` naming the pair when: coder without segment, segment.parts before segment.volleys, no table row matches (segment, coder, add-on) (error names the triple and the allowed add-ons for that pair), an add-on file named in YAML is missing, or more than one coder. Result stored on `Pipeline.combo` (row + resolved add-on text).
**R6 Add-ons.** The add-on is named in the pipeline YAML (`with: {addon: <file>}` on the coder step) and validated against the table by R5. `Engine._state` puts the resolved add-on text on `RunCtx`; `llm_code._prompt` appends it to the prefix (blank-line separated) only when an add-on is named, read via `read_prompt`-style hashing. Volley wording stays in `code.md`, so the request hash and `run_info.prompt_hashes` of `miti` do not move. No add-on file ships here (SP05c adds `segment-parts.md` with its row); the mechanism is unit-tested with a temp table and temp add-on file.
**R7 Public exports for eval SP05a** (`public.py` + `__init__.py`; no private-module imports from eval). (a) `build_volleys(turns, params) -> list[Volley]` (or the existing signature if already clean) over `RoleTurn`s. (b) `merge_codes(instances) -> list[Instance]`: the MITI merge rules (once per code per volley, CR beats SR, one persuasion slot) extracted from the `rules.apply` step in `steps/score.py` into one function that the step calls (no duplicate logic, rule 9). (c) `segment_params(evaluation: str) -> SegmentParams` reading the `segment.volleys` `with:` values (`min_other_words`, `min_other_chars`, `break_on`) from the evaluation's pipeline, so eval never hardcodes them. Each has a unit test; `miti` goldens unchanged.
**R9 Version.** Engine version = the next engine version at merge time (engine-v(N+1), pyproject `0.(N+1).0`; N = newest on onolys main when this PR merges, rebase if another engine PR lands first); CHANGELOG `[Engine]` lines: "segment.parts step", "combos table + pipeline load check (segment x coder)", "public build_volleys, merge_codes, segment_params". Relock root `uv.lock` (`onolys-engine` member version + new `pysbd`). Tag after merge.

## Architecture
```
pipeline.yaml (names segment step, coder step, with.addon) --load_pipeline--> steps ok? with-keys ok? --> combos.check(segment, coder, addon) --> Pipeline.combo
combos/combos.yaml (allowed triples, check only) ; combos/*.md add-on files         |
Engine._state -> ctx.addon -> llm_code._prompt (append if named) 
state.volleys --segment.parts--> state.parts (Part ids, offsets)  --(SP05c)--> Instances --> rules/score unchanged
```
Loader docstring ("only load checks...") is updated: the combo check is now a third load check.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Name | `segment.parts` (supersedes `segment.units`/`u1..`) | `segment.units` | Brainstorm + owner term "parts" |
| 2 | Part id | `p{turn_no}.{part_no}`, turn_no = transcript position | turn id + n; global counter | Turn ids are free-form strings; position is stable; global counter shifts on edits |
| 3 | Combo key | no `combo:` key; the YAML names the steps and the coder's `with.addon`; the table only checks the triple | table supplies the add-on; explicit `combo:` key | Owner 2026-11-29: table is a mandatory check, pipelines name their add-on (coding rules 3-4) |
| 4 | Table home | `engine/src/onolys_engine/combos/` with add-ons beside it | under `evaluations/` | Shared by all evaluations; evaluations dir lists pipelines only (`Engine.evaluations()` scans `pipeline.yaml`) |
| 5 | Unlisted combinations | hard load failure (segment, coder, add-on) | warn | Load fails on disallowed combos |
| 6 | Scaffolding | None: no `status`/`planned` rows, no `model_kind`, no `check_kind`, no 0-byte add-on (`addon: none` in the table, key absent in YAML) | Placeholder rows/columns for later SPs | rule 16; each later SP adds its own row and column with first use |
| 7 | Sentence splitting | `pysbd` + thin custom pass for `; : — –` | Hand-written regex + abbreviation list | rule 17: library exists, 71 KB, no deps; record rejection under row 9 if it fails |
| 8 | Dash split | `— –` and spaced hyphen; dash stays with left part | `—` only | follow-ups lists `-`; spaced form avoids "well-being" |
| 9 | pysbd outcome | Kept; thin pass adds `;:—–`, spaced `-`, "etc.", and a cut after `!`/`?` + whitespace (any case). Limit: `.` + whitespace + lowercase is not cut (cannot be told from "e.g. x", "Dr. lee") | Rejecting pysbd | rule 17 |
| 10 | Public exports | `build_volleys`, `merge_codes`, `segment_params` here | Eval imports private `steps.*` | Eval SP05a needs them; rule 5 package boundary |

## Risks / Open Questions
- [RESOLVED: default - pysbd rules; extras in `constants.py`; "etc." treated as sentence end; extend from golden-dataset spot checks in SP05c] O1: abbreviation scope and sentence-final "etc." / initials.
- [RESOLVED: default - only volley turns are split] O2: parts for clinician turns outside any volley (none exist today: volleys cover all subject turns `[verified: build_volleys flushes every subject turn]`).
- [RESOLVED: all combos in table] `oneshot-single/split` use `llm.oneshot` and would break without a row.
- [RESOLVED: part ids vs split_on_reflection] volley ids change at run time; parts keep turn_id and merge by current turn->volley map.
- [DEFERRED] Per-part timestamps (`start_ms`) interpolation; not needed by coders.
- [DEFERRED] Parts rows: SP05c adds `parts + llm.code_batches`, SP05d adds `parts + code.jev` and the model-kind column.

## Acceptance Criteria
- Splitter unit tests (`tests/steps/test_segment.py`): `"Yes. Really? Ok; so: go — now"` -> exactly 6 parts (`Yes.`, `Really?`, `Ok;`, `so:`, `go —`, `now`; the dash stays with the left part) with exact offsets; `"It costs 3.5 dollars"`, `"Dr. Lee said"`, `"wait... what"`, `"10:30 today"` -> not split; empty/whitespace-only fragments dropped; parts tile the turn modulo whitespace; ids identical on two runs and across repeats; `Part.text == turn.text[start:end]`.
- Load-check tests with a temp table and temp add-on: allowed triple (pipeline `with.addon`) loads and exposes add-on; an add-on not allowed for that pair, a missing add-on file, unlisted pair, coder without segment, `segment.parts` before `segment.volleys`, two coders each raise `ConfigError` naming the pair.
- Public exports: `build_volleys`, `merge_codes`, `segment_params` importable from `onolys_engine`; `merge_codes` tests cover once-per-code, CR beats SR, one persuasion slot; `rules.apply` calls it (no second copy).
- No SP/planning ids (`SP05c`, `SP05d`) in shipped code, YAML or error text (rule 12); abbreviation extras live in `constants.py` (rule 10).
- Real pipelines `miti`, `oneshot-single`, `oneshot-split` still load; a pipeline using `segment.parts` + `llm.code_batches` fails with a `ConfigError` naming the pair (no row yet).
- `tests/test_golden.py` and `tests/test_equivalence.py` pass UNCHANGED (no fixture or recorded-reply re-key) -> miti output and request hashes identical.
- CHANGELOG test (SP01) passes with the new newest entry == pyproject minor; `engine_version()` == N+1; root `uv.lock` relocked (`uv lock --check` clean).
- No eval-repo files touched; eval compat verified later by SP05a/SP05c pin bumps.
