---
status: done
summary: Task 4 fourth scoped batch ports RatingCard and ReportPage to typed strict HTTP responses; 24 original cases retained. Task 4 remains in progress.
date: 2026-11-29
---
# 08 Task 4 — Rating card and report page

Branch `refactor/revamp`, dispatched at `23a85a1a`, committed after independent batch `517ef7aa`. This two-file batch is complete; the orchestrator owns remaining Task 4 work and the later review.

## Changes and preservation

| File under `web/tests/features/` | Cases before → after | Preserved behavior |
|---|---:|---|
| `rating/RatingCard.test.tsx` | 12 → 12 | Full MITI card layout, goal/span, four globals, ten counts, notes, soft counters, draft blur/pagehide keepalive, every reloaded field, final restoration, both final submission choices, local required-goal gate, final locking and 422 field errors. Typed session/rating views and explicit statusSource documents replace fake session creation and storage. Actual PUT payloads and the blur-draft/final sequence are captured. |
| `report/ReportPage.test.tsx` | 12 → 12 | Report identity and clinical sections, goal, MITI version, transcript links/dialog, independent report loading, transcript error/retry, delete cancellation/confirmation/error/retry/navigation, schema-major warning, mean counts across runs and invalid/missing versions. Every displayed report uses the canonical typed frontend sample; no old fixture/fake pipeline remains. |

All **24 runtime full names** in `/tmp/t4d-after.json` exactly match the original describe/it names at `23a85a1a`, and all pass. No test was added, deleted, moved or renamed. Only ledger rows **T0-161–T0-184** change. The cumulative ledger is **166 checked / 416 open**, 582 total.

Fake durable rating/draft/flag reads become exact PUT request contracts plus the visible pending/done rating gate driven by explicit status documents. Reload uses independently specified typed draft data after asserting the saved request fields. Durable persistence and real flag transitions remain with 06 API tests and Task 6 real-stack journeys. No production, generated contract or shared-helper edits were needed. No test lifecycle state machine was introduced: ordered response pairs use MSW `once`, including the draft save triggered when clicking a final button blurs the form, and transcript 500 then recovery. Held transcript work is explicitly released and awaited. Dirty counter cases explicitly flush and await the save before cleanup.

## Verification

All test runs used native Vitest, Node **22.23.4**, Java **21** and the real Auth emulator through Firebase CLI. No Kane CLI was used.

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:/usr/lib/jvm/java-21-openjdk-amd64/bin:$PATH \
firebase emulators:exec --only auth --config ../api/firebase.json --project demo-onolys \
  'npx vitest run tests/features/rating/RatingCard.test.tsx tests/features/report/ReportPage.test.tsx --reporter=default --reporter=json --outputFile=/tmp/t4d-after.json'
```

- Test-first negative: deliberately change the supplied final card CCT score from 2 to 1, then run `npx vitest run tests/features/rating/RatingCard.test.tsx -t 'restores the last final card'` under Auth. **1 failed / 11 skipped**, expected score 2, received 1, **2.86 s**, exit 1. The deliberate fixture mutation was restored immediately. Evidence: `/tmp/t4d-negative.log`.
- Initial integration exposed late dirty-form flushes consuming the next case's once handler, plus the draft PUT caused by submit-button blur. Cases now await their own saves and provide exact response pairs; the final log has no unexpected MSW diagnostics or unhandled errors. A failed cleanup originally skipped spy restoration; cleanup now restores spies/timers in `finally`.
- Final run: **2 files / 24 passed**, **5.33 s**, exit 0; `/tmp/t4d-after.{json,log}`. Programmatic full-name/status comparison against original sources passes 24/24. An earlier clean run also passed 24/24 before the final request-sequence assertions.
- `npm run typecheck`, `npm run lint`, `npm run check:api`, `npm run build`: exit **0**. Lint/build refreshed after final edits; `/tmp/t4d-{lint,build}.log`. Build has only the existing Vite native-loader, classic-script and chunk-size warnings. `check:api` regenerates cleanly; `schema.d.ts` and `report.d.ts` remain unchanged. `git diff --check` passes.
- All planned Auth runs finished; Firebase shutdown completed and `ss` confirmed :9099/:4400/:4500 free. Ownership was explicitly released to the orchestrator before evidence edits, with no further launches.

## Boundaries and next work

Task 4 remains in progress. No source, schemas, dependencies, CI, task status or e2e edits. No new branch/worktree, delegation, push, PR, deployment, tag or cloud action. No owner-only blocker or new design decision. Review and remaining Task 4 batches stay with the orchestrator. Concurrent untracked Firebase debug output is left untouched; only the two owned tests, these ledger rows and this artifact are staged.
