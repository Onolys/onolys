---
status: draft
summary: Seven tasks - copy common source into onolys/web design-system, wire product alias and lint boundary, move tests, move eval-only controls, wire eval web, remove the package and lockfile entries, verify.
date: 2026-12-01
---
# Tasks: 02 Drop onolys-common
Source of truth: docs/agent_files/docs-repo-merge-20261130-2045/02-drop-common/PRD.md. After 01 (layout `onolys/web`, `eval/web`), the `@onolys/common` source (v0.5.0, common `main`) lives once in `onolys/web/src/design-system/`, imported as `@ds` by both apps. No workspaces, no shims, no redesign. Workflows (04), rule text (05), pruning (06) are out of scope. Shared with 03 (parallel): `eval/web/package.json`, `eval/web/vite.config.ts`, and `eval/web/src` run screen files. Edit only the lines named here and rebase on conflict.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Copy common source into `design-system/` | 01 | todo |
| 2 | Product wiring: alias, imports, lint boundary, deps | 1 | todo |
| 3 | Move common tests into product tests | 2 | todo |
| 4 | Eval-only controls to `eval/web/src/ui/` | 2 | todo |
| 5 | Eval web wiring: alias, dedupe, CSS, deps | 2, 4 | todo |
| 6 | Remove `@onolys/common` and package tooling | 3, 5 | todo |
| 7 | Final verification | 6 | todo |

## Task 1 — Copy common source
What it is / what it means: One plain copy of the UI source (PRD R1, R2, Decisions 1, 8). Layout mirrors common's `src`, so no edits to content.
What changes at a high level: Confirm `git diff v0.5.0 main -- src` is empty, then copy `main` `src` into `onolys/web/src/design-system/` (`ui`, `components`, `auth`, `lib`, `tokens`, `styles`, `fonts`, `constants.ts`, `index.ts`). Rename `components/onolys` to `components`. Rewrite `fonts.css` url to `../fonts/`. Add committed `theme-init.js`, `THIRD_PARTY_NOTICES.md`, `OFL.txt`. Drop `Tabs`, `ScoreBadge`, `components.json`, stories, storybook, `src/hooks/.gitkeep`. Fix internal imports to relative paths only.
Done when: Folder exists with no `Tabs` or `ScoreBadge`; a grep shows no `@/` or `features/`, `app/`, `api/` import inside it; the diff check is recorded.

## Task 2 — Product wiring
What it is / what it means: Product consumes the folder as `@ds` and enforces its boundary (R4, R7 deps, Decision 3).
What changes at a high level: Add `resolve.alias["@ds"]` in `vite.config.ts` and `paths` `@ds`, `@ds/*` in `tsconfig`. Mechanically rewrite `@onolys/common*` imports in `src` and `tests` per the R4 table. Delete the product `@source node_modules/@onolys/common/dist` line. Add the 5 UI deps (radix-ui 1.8.1, class-variance-authority 0.7.1, clsx 2.1.1, tailwind-merge 3.7.1, tw-animate-css 1.4.0). Point `copy:theme-init` and `gen:tokens` at the new folder. Add ESLint `no-restricted-imports` override on `src/design-system/**` (no `@/`, no `features/app/api`).
Done when: A lint negative test proves a bad import fails. `typecheck`, `lint`, and the touched existing tests pass in `onolys/web`; `public/theme-init.js` is produced.

## Task 3 — Move common tests
What it is / what it means: Tests travel with the code and mirror source (R6, rule 14, Decision 9).
What changes at a high level: Move component, auth, `cn`, `format`, `theme`, `tokens`, `styles`, `privacy` tests to `onolys/web/tests/design-system/{ui,components,auth,lib,tokens,styles}/`. Add the `theme-init` test asserting equality with `THEME_STORAGE_KEY`. Retarget privacy to `src/design-system` with its two exceptions. Put `privacy-scan.ts` and `renderAuthApp.tsx` in `tests/helpers/`, merging with `renderApp` if they overlap. Drop `.emulator` suffixes; delete `vitest.auth.config.ts`. Do not move package, release, or consumer-fixture tests.
Done when: `npm test` in `onolys/web` (under the emulator wrapper) runs all design-system tests green with one config.

## Task 4 — Eval-only controls
What it is / what it means: `DataTable`, `useTableState`, `ToggleChipGroup`, `Disclosure` are used only by eval, so they leave the shared folder (R3, Decision 4).
What changes at a high level: Place them in `eval/web/src/ui/` with their tests, importing `Table`, `Badge`, `cn` from `@ds`. Product `design-system` keeps `Table scrollable`, `Checkbox`, `DropdownMenu`. Update eval call sites to the new local paths.
Done when: No product file imports them; the moved tests exist; `design-system` exports contain none of the four names.

## Task 5 — Eval web wiring
What it is / what it means: Eval uses the same source with one React (R5, Decision 5, resolved open items).
What changes at a high level: In `eval/web`, vite `resolve.alias["@ds"]` to `../../onolys/web/src/design-system`, extend `resolve.dedupe` (react, react-dom, react-router, tanstack-query, firebase, radix-ui, lucide-react; drop common), add `server.fs.allow`, and copy `theme-init.js` from the folder. `tsconfig` `paths` plus the `*` fallback. `app.css`: `@import "@ds/styles/theme.css"` (relative path if the alias fails the build) and `@source` for the folder. Add the 5 UI deps. Rewrite `@onolys/common*` imports. Add a test rendering a hook-using shared component under eval's `Root`. Touch only these lines in files shared with 03.
Done when: From a clean `npm ci` in `eval/web` only, `typecheck`, `lint`, `test`, `build` pass; built CSS has a class used only by a shared component; one `react` path in `npm ls`.

## Task 6 — Remove package and tooling
What it is / what it means: Delete the dependency and anything tied to it (R6, R7).
What changes at a high level: Remove `@onolys/common` from both `package.json`; regenerate both lockfiles (no `git+https`). Remove leftover common config, `vitest.auth.config.ts`, storybook or release scripts if any remain. Update `onolys/web/README.md` dependency and bump section and any other docs mention outside `agent_files`.
Done when: `grep -rn "onolys-common\|@onolys/common" . --exclude-dir=node_modules --exclude-dir=agent_files` returns 0; lockfiles clean; `npm ci` works in both apps.

## Task 7 — Final verification
What it is / what it means: End-to-end pass over the PRD acceptance criteria.
What changes at a high level: No new code; fix gaps found. Walk each criterion, including the two-Reacts bundle check and that existing product tests changed only in import paths.
Done when: `onolys/web` `typecheck`, `lint`, `test`, `build` and `eval/web` `typecheck`, `lint`, `test`, `build` are green; `public/theme-init.js` exists in both builds; any gap is listed as a follow-up for 03, 04, or 06.
