# Engine changelog

## engine-v5 — 2026-11-30
- [Engine] Add the miti-parts evaluation and part-ID coding in llm.code_batches.
- [Engine] Fail the miti-parts session when a repeated run exhausts its coding retries.
- [Engine] Require a batch mapping keyed by volleys or parts.
- [Engine] Ignore uncoded instances when splitting volleys on reflections.
- [Protocol] Add segment-parts.md and generate part-ID few-shot replies from existing examples.

## engine-v4 — 2026-11-30
- [Engine] public MAX_CHANGE_GOAL_CHARS (4000)

## engine-v3 — 2026-11-29
- [Engine] segment.parts step
- [Engine] combos table + pipeline load check (segment x coder)
- [Engine] public build_volleys, merge_codes, segment_params

## engine-v2 — 2026-11-29
- [Engine] Report no longer carries method.citation or not_official_miti_coding; checks.client_speaks_first and the reflection_before_client_speech warning removed.
- [Engine] Method limits no longer end with the not-official-coding line; limits are exactly the report.yaml list.

## engine-v1 — 2026-11-29
- [Engine] Baseline: revamp engine (tag engine-v1).
