---
status: draft
summary: Engine-only: new `segment.parts` step (punctuation splitter, stable part ids), the ONE combos table (segment x coder x add-on x model kind) read by the pipeline load check, two prompt add-ons, engine version bump; `miti` output unchanged.
date: 2026-11-29
---
# PRD: 05b Parts splitter, combos table, load check

Repo/branch: Onolys/onolys, `feat/parts-splitter` (new, off main after SP01 merged) · Depends on: 01 (engine-v2 + CHANGELOG + `engine_version()`) · Owns: `engine/src/onolys_engine/{steps/segment.py, state.py, loader.py, engine.py, llm/ (none), combos/*}`, `steps/llm_code.py` (add-on injection only), tests, CHANGELOG line, pyproject minor. Does not own: `miti-parts` evaluation, part-id prompting, batch `{volleys|parts}`, merge-per-volley (SP05c); `code.jev`, `kind:` in models.yaml, LiteLLM upgrade (SP05d); any eval repo change.

## TL;DR
Add `segment.parts` (splits each volley's clinician turns into numbered parts, tiling the text, with offsets) and `combos/combos.yaml`, the single table the loader reads to decide which segment x coder pairs are legal and which prompt add-on a pair uses. Rows for what works today are `active`; parts rows are `planned` (load fails with a clear message) until SP05c/SP05d flip them. No existing pipeline or output changes; goldens prove it.

## Problem
- Brainstorm PR group 5 needs parts as the unit coders label; no splitter exists (follow-ups.md s2 called it `segment.units`, `u1..uN`; never built). [verified: grep 'segment.units' engine/src → no hits]
- Nothing stops a bad pairing (parts + a coder that reads volleys). Loader checks only step existence and `with` keys. [verified: loader.py docstring + `_step_call`]
- Prompt wording per segment kind has no home; `code.md` is volley-worded and hash-frozen by goldens. [verified: tests/test_golden.py `test_recorded_files_are_keyed_by_the_requests_the_engine_sends`]

## Goals / Non-Goals
**Goals:** splitter with stable ids and offsets; one combos table + load check + add-on lookup; two add-on files; version bump + changelog; `miti`, `oneshot-single`, `oneshot-split` byte-identical.
**Non-goals:** coding parts, batching by parts, merging parts to volleys, Jev, `kind` in models.yaml, new evaluation ids, eval/web changes, non-English splitting rules.

## Requirements
**R1 `segment.parts`** (`@step("segment.parts", reads={"turns","volleys"}, writes={"parts"})`, no `with` keys). Runs after `segment.volleys` (load check enforces order). For each volley, for each of its turns in order, split the turn text; every character belongs to exactly one part (tiling), then whitespace-only parts are dropped and kept parts trimmed (offsets point at trimmed text).
- Split after a run of `. ? !` (plus trailing closing quotes/brackets) when followed by whitespace or end of text; split after `;` and `:`; split at `—`, `–` and spaced ` - ` (the dash goes with the left part).
- Never split: inside numbers (`3.5`, `1,000.50`, `10:30`); after common abbreviations (`Dr Mr Mrs Ms Prof St vs e.g i.e` list in a module constant) and single-letter initials; inside `...` or `…`; intra-word hyphens.
- Capitalisation is not required after a split (transcripts are often lowercase).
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
**R3 Merge-ready, nothing merged here.** A coded part maps 1:1 to an `Instance(turn_id, start, end, quote=text, code, volley_id=part.volley_id)`, so SP05c reuses `rules.apply`/`score.count`; `segment.split_on_reflection` already rewrites `volley_id` from `turn_id`, so `Part.volley_id` is the pre-split volley only. SP05c owns the merge.
**R4 Combos table** `engine/src/onolys_engine/combos/combos.yaml` (ships in the wheel), columns: `segment` (`volley|parts`), `coder` (step name), `addon` (file in the same folder, or `none`), `model_kind` (`any|chat|classifier`), `status` (`active|planned`).
| segment | coder | addon | model_kind | status |
|---|---|---|---|---|
| volley | llm.code_batches | segment-volley.md | any | active |
| volley | llm.oneshot | none | any | active |
| parts | llm.code_batches | segment-parts.md | any | planned (SP05c) |
| parts | code.jev | none | classifier | planned (SP05d) |
Notes: `volley + llm.oneshot` row is needed or `oneshot-single/split` would fail load. `model_kind: any` for llm rows until SP05d adds `kind` to models.yaml, then SP05d sets them `chat`.
**R5 Load check** (in `load_pipeline`, after step/`with` checks). Derive segment = `parts` if the pipeline has `segment.parts`, else `volley` if `segment.volleys`, else none; coder = the pipeline's `llm.code_batches | llm.oneshot | code.*` step. A pipeline with no coder step is not checked. Fail with `ConfigError` naming the pair when: coder without segment, segment.parts before segment.volleys, no matching row, row `planned` ("not enabled yet; owned by SP0x"), or more than one coder. Result stored on `Pipeline.combo` (row + resolved add-on text).
**R6 Add-ons.** `Engine._state` puts `combo.addon` text on `RunCtx`; `llm_code._prompt` appends it to the prefix (blank-line separated) only when non-blank, read via `read_prompt`-style hashing only when used. No pipeline YAML key names an add-on.
- `segment-volley.md`: intentionally EMPTY (0 bytes); volley wording stays in `code.md`, so the request hash and `run_info.prompt_hashes` of `miti` do not move.
- `segment-parts.md`: first draft: transcript shows numbered parts; reply is one `{id, code}` per part, only listed ids, every id exactly once, `none` when no code applies; context turns are read-only. SP05c may edit it (bump + changelog).
**R7 Kind check API.** `Combo.check_kind(kind: str | None)`: ok for `any`; for `chat|classifier` fails on mismatch or `None` (unknown). Unit-tested; wired to the run/launch path by SP05d (nothing restricts yet, so no caller here).
**R8 Version.** Engine version = the next engine version at merge time (engine-v(N+1), pyproject `0.(N+1).0`; N = newest on onolys main when this PR merges, rebase if another engine PR lands first); CHANGELOG `[Engine]` lines: "segment.parts step", "combos table + pipeline load check (segment x coder x model kind)". Tag after merge.

## Architecture
```
pipeline.yaml --load_pipeline--> steps ok? with-keys ok? --> combos.check(entries) --> Pipeline.combo
combos/combos.yaml  +  combos/segment-*.md  (single source)         |
Engine._state -> ctx.addon -> llm_code._prompt (append if non-blank) 
state.volleys --segment.parts--> state.parts (Part ids, offsets)  --(SP05c)--> Instances --> rules/score unchanged
```
Loader docstring ("only load checks...") is updated: the combo check is now a third load check.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Name | `segment.parts` (supersedes `segment.units`/`u1..`) | `segment.units` | Brainstorm + owner term "parts" |
| 2 | Part id | `p{turn_no}.{part_no}`, turn_no = transcript position | turn id + n; global counter | Turn ids are free-form strings; position is stable; global counter shifts on edits |
| 3 | Combo key | derived from steps present, not a YAML field | explicit `combo:` key in pipeline | Brainstorm: add-on never named in pipeline YAML |
| 4 | Table home | `engine/src/onolys_engine/combos/` with add-ons beside it | under `evaluations/` | Shared by all evaluations; evaluations dir lists pipelines only (`Engine.evaluations()` scans `pipeline.yaml`) |
| 5 | Unlisted/planned pairs | hard load failure | warn | Brainstorm: load fails on disallowed combos |
| 6 | Model kind now | table column only; `any` on llm rows; no `kind` in models.yaml here | add `kind` to models.yaml + `Model` now | SP05d owns `kind:`; avoids touching two models.yaml copies |
| 7 | Empty volley add-on | 0-byte file | move volley wording out of code.md | Keeps goldens frozen; cleanup deferred |
| 8 | Dash split | `— –` and spaced hyphen | `—` only | follow-ups lists `-`; spaced form avoids "well-being" |

## Risks / Open Questions
- [OPEN] O1: Abbreviation list scope and sentence-final "etc." / initials. Default: small list in R1, "etc." treated as sentence end; extend from golden-dataset spot checks in SP05c, not here.
- [OPEN] O2: Parts for clinician turns outside any volley (none exist today: volleys cover all subject turns `[verified: build_volleys flushes every subject turn]`). Default: only volley turns are split.
- [RESOLVED: all combos in table] `oneshot-single/split` use `llm.oneshot` and would break without a row.
- [RESOLVED: part ids vs split_on_reflection] volley ids change at run time; parts keep turn_id and merge by current turn->volley map.
- [DEFERRED] Per-part timestamps (`start_ms`) interpolation; not needed by coders.
- [DEFERRED] Flipping parts rows to `active`: SP05c (llm) and SP05d (jev).

## Acceptance Criteria
- Splitter unit tests (`tests/steps/test_segment.py`): `"Yes. Really? Ok; so: go — now"` -> 5 or 6 expected parts with exact offsets; `"It costs 3.5 dollars"`, `"Dr. Lee said"`, `"wait... what"`, `"10:30 today"` -> not split; empty/whitespace-only fragments dropped; parts tile the turn modulo whitespace; ids identical on two runs and across repeats; `Part.text == turn.text[start:end]`.
- Load-check tests with a temp table: allowed pair loads and exposes add-on; unlisted pair, `planned` row, coder without segment, `segment.parts` before `segment.volleys`, two coders each raise `ConfigError` naming the pair; `check_kind` accepts/rejects per column.
- Real pipelines `miti`, `oneshot-single`, `oneshot-split` still load; a pipeline using `segment.parts` + `llm.code_batches` fails with the "planned" message.
- `tests/test_golden.py` and `tests/test_equivalence.py` pass UNCHANGED (no fixture or recorded-reply re-key) -> miti output and request hashes identical.
- CHANGELOG test (SP01) passes with the new newest entry == pyproject minor; `engine_version()` == N+1.
- No eval-repo files touched; eval compat verified later by SP05c's pin bump.
