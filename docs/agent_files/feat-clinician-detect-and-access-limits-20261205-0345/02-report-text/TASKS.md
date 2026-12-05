---
status: draft
summary: Remove the utterance-count note from report section and dialog, delete dead count code, update tests
date: 2026-12-05
---
# Tasks: Report text: remove the utterance-count note (SP02)
Source of truth: 02-report-text/PRD.md. One web-only change, so one task. The PRD lists no docs update. prod-ci already runs web typecheck, lint and vitest, so no CI task.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Remove count line and dead code, update tests | none | todo |

## Task 1 — Remove the utterance-count note
What it is / what it means: The "N utterances, M from the practitioner. Each code shows the reason it was given." line appears in the report section and in the coded-transcript dialog header. Remove both. The open button stays. (Req 1 to 4; Decisions 1 to 3.)
What changes at a high level: In `ReportSections.tsx`, drop the ready-state note in `TranscriptSection` and update its doc comment. In `CodedTranscriptDialog.tsx`, drop the `DialogDescription` block, keep the title, and pass `aria-describedby={undefined}` on `DialogContent` unless the test run shows no Radix warning. Delete dead code: the `practitioner` useMemo and prop plumbing in `ReportView.tsx`, the `practitioner` prop and type in the dialog provider, the `rows` and `practitioner` props of `TranscriptSection`, and the `DialogDescription` import. Keep `NOTE`, the provider `rows` prop and `buildCodedRows`.
Done when: tests first. `ReportView.test.tsx`: delete or reduce the "builds the coded rows once" test; rewrite "shows the transcript count line and button" to "shows the button; disabled while loading", with `queryByText(/utterances,/)` null in section and dialog. `CodedTranscriptDialog.test.tsx`: replace the count assertion with a title check and assert `queryByText(/from the practitioner/)` is null. Those two files pass. `tsc` and lint pass with no unused props or imports. No Radix description warning, or the opt-out is applied.
