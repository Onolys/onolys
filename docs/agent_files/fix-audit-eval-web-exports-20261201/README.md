# D12 eval web exports and CSS

| Finding | Change | Checks |
| --- | --- | --- |
| [F-093](../chore-audit-20261201-0350/report.md#finding-f-093) | Deleted unused eval web exports: `JsonViewer` (`JsonDialog` and `prettyJson` stay), `hasChart`, `compareLineMatches` with `CompareLineMatches` (`LineMatch` stays), `ErrorInfo.known` and `KNOWN_ERROR_CODES`, `scoreScale`, `clampScore`, `bandScale`, `SCORE_DOMAIN`, `SCORE_TICKS`, `HUMAN_COLOR`, the chart `Group`, `LinePath` and `Circle` re-exports, `MAX_LANES`, and the `navigateEval` re-export from `Root.tsx`. Removed the dependencies `@visx/group`, `@visx/shape` and `openapi-fetch` (and its Vite dedupe entry); `package-lock.json` updated. | Eval typecheck and lint pass. Eval vitest passes except the Root and ErrorBoundary files that need the Firebase emulator, which GitHub CI covers. |
| [F-094](../chore-audit-20261201-0350/report.md#finding-f-094) | Deleted unused CSS: `.eyebrow`, `.table-scroll`, `.unit-grid`, `.unit`, `button.sort` with its aria-sort arrows, `.compare-coverage`, the `Cohorts` rules and `.run-alerts-clock`. | Same. |

Tests that only kept the deleted pieces alive were removed or rewritten: the `JsonViewer` tests now open `JsonDialog` directly, `Axis.test.tsx` uses `linearScale`, `Root.test.tsx` imports `navigateEval` from `evalNavigation`, the `.table-scroll` absence assertions are gone, and the chart bundle test no longer expects `@visx/shape` and `@visx/group`.

U15 of stage 03 says `openapi-fetch` is already a dependency. It is not after this change; add it back when that task generates types.
