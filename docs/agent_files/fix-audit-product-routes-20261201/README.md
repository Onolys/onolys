# D05 product routes, rating UI and exports

| Finding | Change | Checks |
| --- | --- | --- |
| [F-085](../chore-audit-20261201-0350/report.md#finding-f-085) | Removed `VITE_RATING_ENABLED`, `ratingEnabled()`, the rating card, its autosave and MITI item lists, the timeline "Your rating" step, the comparison copy on the empty dashboard and the `rating` browser project on port 5174. The change goal is now always on the upload screen. Its cap moved to `CHANGE_GOAL_MAX` in `constants.ts` and the card helpers shrank to `features/rating/goal.ts`. | Unit tests cover the goal helpers, timeline, dashboard copy and the upload form. The browser daily-cap journey moved into the default project. |
| [F-084](../chore-audit-20261201-0350/report.md#finding-f-084) | Dropped the `/sample-report` alias and its route constant. The session page keeps one goal-only form (`GoalSlot`) for an interview session whose goal save failed; the "created before this build" wording is gone. Updated the staging E2E page and the user rating concept page. | Router tests show `/sample` renders and `/sample-report` is not found. Browser tests check the same signed out, and that the interview End step saves the goal. |
| [F-081](../chore-audit-20261201-0350/report.md#finding-f-081) | Deleted `ReportBody` and the unused report type re-exports, `ERROR_CODES`, `STEP_LABELS`, `countsFromRows`, `runStartedAt` and `has_rating` in the status listener. `placeholders.tsx` became `NotFound.tsx` without the unreachable default. | Typecheck and lint pass. The error-code tests now read their list from the public error contract. |

`diffChip`, and the other type aliases the finding listed, were already gone after D03. The API still returns `has_rating` and `rating_submitted`; only the web reads of the unused one were removed.

Product web typecheck, lint and the full vitest run passed against the Firebase emulators. GitHub CI covers the browser jobs.
