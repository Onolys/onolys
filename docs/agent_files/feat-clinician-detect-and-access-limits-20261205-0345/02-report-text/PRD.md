---
status: draft
summary: Delete the "N utterances, M from the practitioner. Each code shows the reason it was given." line from the report section and the coded-transcript dialog (keep the open button); delete the practitioner count and props that only fed it
date: 2026-12-05
---
# PRD: Report text: remove the utterance-count note (SP02)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (Phase 1)
**Depends on:** none (brief: `../brainstorm.md`, decision #19 locked).
**Owns:**
- Web: `onolys/web/src/features/report/{ReportSections.tsx,CodedTranscriptDialog.tsx,ReportView.tsx}`.
- Tests: `onolys/web/tests/features/report/{ReportView.test.tsx,CodedTranscriptDialog.test.tsx}`.
- **Shared with other sub-projects:** none known. `ReportView.tsx` is also touched by nothing else in the brief.

## TL;DR
The line appears twice (section under "Coded transcript", and dialog header). Remove both. The "Open coded transcript" button stays. The practitioner count exists only to feed this line, so its computation and prop plumbing go too.

## Problem
Owner (#19) finds the line noise. Left alone it keeps a count nobody else uses alive in three files.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| Line gone from section and dialog | Changing the button, dialog table, legend, loading/error states |
| Delete code that only existed for the line | Touching the dialog's other note ("Each practitioner utterance carries its code and the reason for it...", `CodedTranscriptDialog.tsx:170`) |
| Tests assert the line is absent | Any change under `eval/` |

## Requirements
1. `ReportSections.tsx` `TranscriptSection`: drop the `turns.status === "ready"` `<p className={NOTE}>` block (`:317-322`). Keep the error block and the button. Update the doc comment ("Show the utterance count when available and...").
2. `CodedTranscriptDialog.tsx`: drop the `DialogDescription` block (`:128-133`); header keeps only `DialogTitle`.
3. Delete dead code (list below).
4. Other text, ids, `data-track="coded_transcript_open"` unchanged.

## Dead after removal (delete)
| Item | Evidence |
|---|---|
| `practitioner` useMemo in `ReportView.tsx:53-58` | `[verified: grep 'practitioner' onolys/web/src → only ReportView:53,67,99, Sections:308/312, Dialog:21,57,130 consume the count]` |
| `practitioner={practitioner}` passed at `ReportView.tsx:67` and `:99` | same |
| `practitioner` prop + type in `CodedTranscriptProviderProps` (`:20-21`) and destructure (`:57`) | used only at `:130` |
| `rows` and `practitioner` props of `TranscriptSection` (`:307-312`) | `rows.length` / `practitioner` used only in the removed `<p>`; `[verified: grep 'rows' ReportSections.tsx → only :307,311,319]`. Drop `rows={rows}` at `ReportView.tsx:97` |
| `DialogDescription` import (`CodedTranscriptDialog.tsx:11`) | `[verified: grep DialogDescription features/report → only :11,:129,:132]` |
| `NOTE` import in `ReportSections.tsx` | still used at `:197,211,324`; keep |
| `CodedTranscriptProvider` `rows` prop | still used by `DataTable` (`:200`); keep |

Not dead: `buildCodedRows`, `x.uncoded`, `codedRows.ts` (feed the table).

## Evidence (text elsewhere)
- `[verified: grep -rnI 'from the practitioner|Each code shows the reason' repo minus node_modules/.git → 5 hits: Sections:319, Dialog:131, ReportView.test:278,320, CodedTranscriptDialog.test:44; plus brainstorm #19]`.
- No i18n/strings file, no e2e test, no `eval/web`, no `docs/onolys` or `docs/rules` mention of the line or count `[verified: same grep over docs, eval, e2e → 0 outside agent_files]`. No doc update needed.
- `eval/web` has its own `compare/report/ReportView.tsx`; no import from `onolys/web/features/report` `[verified: grep practitioner\|CodedTranscript eval/web/src → 0]`.
- `sample.ts` (public sample) has no line text; it renders through the same `ReportView`, so it changes with it.

## Architecture
No new structure. `ReportView` builds `rows` once and passes them to `CodedTranscriptProvider` only; `TranscriptSection` takes just `turns`.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Count helper | Delete | Keep for later use | No dead code (brief) |
| 2 | Dialog description | See [OPEN] 1 | Keep an empty `DialogDescription` | Avoid empty element |
| 3 | Section state when ready | Button only | Replace with new text | #19 says remove, not replace |

## Risks / Open Questions
- [OPEN] Radix `Dialog` logs a dev warning when no `Description` and no `aria-describedby`. Default: pass `aria-describedby={undefined}` on `DialogContent` (Radix's documented opt-out). Check the test run for the warning; if none appears in the project's setup, omit.
- [RESOLVED: grep, 0 hits] No docs/i18n/e2e references to the line.
- [RESOLVED: verified] Eval is unaffected.

## Acceptance Criteria
- Rendered report and open dialog contain no "utterances," or "from the practitioner" text; "Open coded transcript" button still present, disabled while loading, error + "Try again" unchanged.
- `ReportView.test.tsx`: delete the test "builds the coded rows once: the section count and the dialog count agree" (`:275-280`) or reduce it to the single-dialog assertion; rewrite "shows the transcript count line and button" (`:318`) to "shows the button; disabled while loading" with `queryByText(/utterances,/)` null in section and dialog.
- `CodedTranscriptDialog.test.tsx:44`: replace the count assertion with the dialog title check; add `queryByText(/from the practitioner/)` is null.
- `tsc`/lint pass with no unused-prop/import errors (proves dead code gone).
- Run only the two report test files; full suite in dev-ship/CI.
