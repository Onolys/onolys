---
status: draft
summary: Delete the @onolys/common package. Its source (v0.5.0) moves into onolys/web/src/design-system; eval web imports it through a Vite alias and tsconfig paths (one React); eval-only controls move to eval/web/src/ui; package tooling, storybook and the git-tag deps go.
date: 2026-11-30
---
# PRD: 02 Drop onolys-common

Repo/branch: Onolys/onolys / `docs/repo-merge` · Depends on: 01 (layout: `onolys/web`, `eval/web`) · Owns: `onolys/web/src/design-system/**`, `onolys/web/tests/design-system/**`, `@onolys/common` removal in both `web/package.json` and lockfiles, eval web alias wiring (`eval/web/{vite.config.ts,tsconfig.json,src/app.css}`), eval-only controls in `eval/web/src/ui/` · Does NOT own: workflows and path filters (04), rule text (05), landing repo (owner copies what it needs).

## TL;DR
`@onolys/common` is a git-tag npm package that both web apps install. After this PR its source lives once, in `onolys/web/src/design-system/`. Product imports it as `@ds` (alias to that folder). Eval web uses the same alias (vite + tsconfig paths) pointing into `onolys/web`, lists the UI deps itself, and resolves one React. Eval-only controls (DataTable, ToggleChipGroup, Disclosure) go to `eval/web/src/ui/`. Build, publish, release, storybook tooling is deleted. The common repo is archived by the owner after cutover.

## Problem
- Two apps pin one lib by git tag; they drifted. Product `#v0.4.2` [verified: `onolys/web/package.json:26`], eval `#v0.5.0` [verified: `onolys-eval/web/package.json:18`; brainstorm's "0.4.1" is stale]. A UI change needs a common PR, a tag, then two bumps.
- The lib ships built `dist/` plus its own CI, release scripts and storybook, none needed once the code is in the monorepo.
- Eval's `vite.config.ts` copies `theme-init.js` out of `node_modules` at config time and both apps `@source` `node_modules/@onolys/common/dist` for Tailwind. All of it goes when the package goes.

## Goals / Non-Goals
**Goals:** one copy of the UI source; no package, no tag, no `dist`; eval reuses product UI by import (rule 18, rule 15); product and eval keep behaving and testing as today.
**Non-Goals:** npm workspaces (locked: no); redesign of any component; dead-code cleanup beyond whole unused components (06 audit); landing repo; back-compat shims (locked: none).

## Requirements

### R1. Inventory and version (grep of both `src` and `tests`, named imports)
Common `main` = `20f5416` = 0.5.0. 0.5.0 over 0.4.2 is additive only: `ToggleChipGroup`, `Disclosure`, `DataTable`, `useTableState`, `Table scrollable` (default `true`, so old callers unchanged) [verified: `CHANGELOG.md`, `table.tsx:6`]. Copy `main` (confirm `git diff v0.5.0 main -- src` is empty at copy time). Product moves 0.4.2 → 0.5.0 with no API change.

| Class | Exports | Evidence |
|---|---|---|
| Both (34 names) | `Button Badge Input Select Textarea Dialog{,Content,Description,Title} Tooltip* StatusChip ErrorRecovery SlowStartNotice AppHeader Footer AccountMenu SkipLink ThemeToggle NAV_LINK NOTE ChipTone`, auth: `AuthProvider useAuth useSignOut Login PublicOnly Require{Verified,Unverified} AuthService`, testing: `createTestAuthService signOutTestServices` | in both import scans |
| Product only (48) | Alert, AlertDialog*, Card*, Field, Notice, ErrorNote, Progress, Section, Separator, Skeleton, Spinner, Table*, UsageMeter, ConfirmDialog, format helpers, `ACTIONS H1 LINK LINK_BTN PAGE`, auth pages `Signup ForgotPassword VerifyEmail AuthAction`, `EmailApi`, test helpers | product scan, 0 in eval |
| Eval only | `DataTable useTableState ToggleChipGroup Disclosure` (+ `Column` etc. types); primitives `Checkbox DropdownMenu*` (Dropdown also used inside `AccountMenu`); `createFirebaseAuthService`, `signUpTestUser` | eval scan, 0 in product |
| Unused (drop) | `Tabs*` (`tabs.tsx`), `ScoreBadge` (`score-badge.tsx`) | 0 importers in both apps, 0 internal use [verified: grep in `onolys-ui/src`] |
| Unused sub-exports (keep) | extra family parts (`DialogClose`, `CardTitle`, `AlertDialogMedia`, `DropdownMenuSub*` ...) and helpers `applyTheme readTheme ...` (used by `ThemeToggle`/`theme-init`) | whole components stay complete; fine-grained pruning is 06 |

### R2. Target folder (answers 05's open item on the shared UI dir)
**`onolys/web/src/design-system/`**, a sibling of `app/`, `api/`, `features/`. Not under `features/`: it is not a feature, it is the base every feature uses (coding rule 1: by feature, shared base separate). Layout mirrors common's `src`, so moves are plain copies:
```
design-system/
  index.ts            # was src/index.ts (root exports)
  constants.ts
  ui/                 # shadcn primitives (button, dialog, select, checkbox, dropdown-menu ...)
  components/         # was components/onolys: header, footer, account-menu, theme-toggle, notice, field, ...
  auth/               # provider, guards, pages, firebase.ts, testing.ts, index.ts
  lib/                # cn, format, theme, modal
  tokens/             # tokens.ts + generated tokens.css
  styles/             # theme.css, base.css, fonts.css
  fonts/              # inter woff2 + OFL.txt (fonts.css url rewritten to ../fonts/)
  theme-init.js       # committed pre-paint script (R4)
```
05's rule 15 text uses `<shared-ui-dir>` = `onolys/web/src/design-system`.

### R3. Eval-only parts
`DataTable` (+`useTableState`), `ToggleChipGroup`, `Disclosure` move to **`eval/web/src/ui/`** (exists: `ChartFrame.tsx`), with their tests. Rule: reusable by product → `design-system`; used only by eval → `eval/web`. They import `Table`, `Badge`, `cn` from `@ds`. Primitives (`Checkbox`, `DropdownMenu`) stay in `ui/`: family completeness, and `DropdownMenu` is internal to `AccountMenu`. `Table scrollable` stays (small, DataTable depends on it).

### R4. Imports, aliases, boundaries
Alias `@ds` → `design-system/` (prefix alias: `@ds` is `index.ts`, `@ds/auth`, `@ds/auth/firebase`, `@ds/auth/testing`, `@ds/styles/theme.css`). Import rewrite is mechanical:
| Old | New |
|---|---|
| `@onolys/common` | `@ds` |
| `@onolys/common/auth{,/firebase,/testing}` | `@ds/auth{,/firebase,/testing}` |
| `@onolys/common/theme.css` | `@ds/styles/theme.css` |
| `@onolys/common/theme-init.js` | file copy from `onolys/web/src/design-system/theme-init.js` |

- Product: `vite.config.ts` `resolve.alias["@ds"]`, `tsconfig` `paths {"@ds": [...index.ts], "@ds/*": [...]}`; vitest reuses vite's alias. Product `@source` line is deleted (Tailwind scans `src/` itself).
- Rule for the folder: design-system files import only each other, by **relative** path. They never use `@/` (eval has no `@/`) and never import `features/`, `app/`, `api/` [verified today: 0 `@/` imports in common]. Product ESLint override on `src/design-system/**` enforces both (`no-restricted-imports`).
- `theme-init.js`: committed static file (key literal); a design-system test asserts it equals `THEME_STORAGE_KEY`. Product `copy:theme-init` and eval `vite.config.ts` copy it into `public/`. Replaces the template-render step in common's `copy-styles.mjs`.

### R5. Eval web wiring
| Area | Change |
|---|---|
| `vite.config.ts` | `resolve.alias["@ds"] = ../../onolys/web/src/design-system`; keep and extend `resolve.dedupe` with `react react-dom react-router @tanstack/react-query firebase radix-ui lucide-react` (drop `@onolys/common`); `server.fs.allow: [repoRoot]` or the dev server refuses files outside `eval/web` |
| `tsconfig.json` | `paths`: `@ds`, `@ds/*`, plus fallback `"*": ["./node_modules/*", "./node_modules/@types/*"]` so type resolution from shared files finds eval's packages when `onolys/web/node_modules` is absent (CI) |
| `app.css` | `@import "@ds/styles/theme.css"`; `@source "../../../onolys/web/src/design-system"` (Tailwind v4 does not scan outside the project root) |
| `package.json` | add `radix-ui 1.8.1`, `class-variance-authority 0.7.1`, `clsx 2.1.1`, `tailwind-merge 3.7.1`, `tw-animate-css 1.4.0` (same pins as common); already has react, react-router, tanstack-query, firebase, lucide |
| lint | eval `eslint .` lints `eval/web` only; shared files are linted once, by product |
| tests | eval keeps its vitest (`environment: node`); alias is shared via `defineConfig` |

### R6. Tests, tooling
- Tests mirror source (rule 14): `onolys/web/tests/design-system/{ui,components,auth,lib,tokens,styles}/`. Emulator tests lose the `.emulator` suffix: product `npm test` already runs under `emulators:exec auth,firestore`, so they join the single suite; `vitest.auth.config.ts` goes.
- Moved with code: component, auth, `cn`, `format`, `theme`, `theme-init`, `tokens`, `styles`, `privacy` (retargeted to `src/design-system`; its two exceptions `lib/theme.ts`, `auth/testing.ts` kept). `test/privacy-scan.ts` and `test/renderAuthApp.tsx` go to `tests/helpers/`; merge `renderAuthApp` with product's `renderApp` if they overlap (rule 18).
- Dropped: `tsup.config.ts`, `scripts/{copy-styles,release,release-smoke,storybook-*}`, `package.test`, `release.test`, `consumer-fixtures.test`, `src/hooks/.gitkeep`, `stories/`, `.storybook/`, storybook devDeps, `vitest.auth.config.ts`, common's `docs/rules` copy and `CHANGELOG.md`, `Tabs`, `ScoreBadge`.
- Kept: `tokens:generate` script (`gen:tokens` in `onolys/web/package.json`), `THIRD_PARTY_NOTICES.md` and `OFL.txt` (font licence) next to the code.

### R7. Dependencies and docs
Remove `@onolys/common` from both `package.json`; regenerate both `package-lock.json` (no `git+https` entry remains). Product adds the 5 UI deps above (moved from common's `dependencies`). Update `onolys/web/README.md` lines 21-26 (dependency and bump section) and `grep -rn "onolys-common\|@onolys/common"` over the repo outside `agent_files` returns 0.

## Architecture
```mermaid
flowchart LR
  P[onolys/web features + app] -->|@ds| DS[onolys/web/src/design-system]
  E[eval/web] -->|@ds alias + tsconfig paths| DS
  E --> EU[eval/web/src/ui<br/>DataTable, ToggleChipGroup, Disclosure]
  EU -->|@ds| DS
```
One React: shared files sit under `onolys/web`, so a bare `import "react"` could resolve to `onolys/web/node_modules` on a dev machine that installed both. `resolve.dedupe` forces Vite to resolve those packages from `eval/web`. For tsc, the `*` fallback makes types come from eval's `node_modules`. Eval web builds on the CI host, not in Docker [verified: `deploy-eval.yml:229-244`], so only a checkout containing `onolys/web/src` is needed; any future image needs repo-root context (01 R4 style). 04's path filter: `onolys/web/**` changes trigger eval web build and deploy.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Version copied | common `main` (0.5.0) | 0.4.2 for product, 0.5.0 for eval | 0.5.0 is additive; one version is the point |
| 2 | Folder | `onolys/web/src/design-system/` | `src/shared/`, `src/features/shared/` | Names the rule 15 concept; not a feature; sibling of `app/` |
| 3 | Import name | `@ds` alias, subpaths mirror old exports | Relative paths; `@onolys/web/*` | Same string in both apps; mechanical rewrite |
| 4 | Eval-only controls | `eval/web/src/ui/` | Keep in design-system | Only eval uses them; product must not carry eval code |
| 5 | Resolution | Vite `dedupe` + tsconfig `paths` fallback | alias every dep; workspaces | Locked: no workspaces; dedupe is the smallest fix |
| 6 | `theme-init.js` | Committed static file + sync test | Generate from template | Removes `copy-styles.mjs` |
| 7 | Storybook | Dropped | Port to product | Product has Playwright + axe e2e; keep scope small |
| 8 | Unused | Drop `Tabs`, `ScoreBadge` only | Prune all unused sub-exports | Whole files are safe to prove; rest is 06 |
| 9 | Privacy test | Keep, retarget | Drop | Cheap guard on shared code |

## Manual steps
- Owner: archive `Onolys/onolys-common` after cutover; landing repo copies needed pieces itself.
- Owner: nothing else; no secrets or infra change.

## Risks / Open Questions
- [RESOLVED: default - try alias; if the build fails, use the relative path (owner 2026-12-01)] Tailwind `@import "@ds/styles/theme.css"` may not honour the Vite alias in eval's CSS entry. Default: try alias; if the build fails, use a relative path (`../../../onolys/web/src/design-system/styles/theme.css`). Acceptance builds eval and checks a shared-component class exists in the CSS.
- [RESOLVED: default - drop; recreate if someone needs the CLI (owner 2026-12-01)] `components.json` (shadcn CLI config). Default: drop; recreate if someone needs the CLI.
- [RESOLVED: default - copy `main`; diff at copy time (owner 2026-12-01)] Whether `v0.5.0` tag equals `main`. Default: copy `main`; diff at copy time.
- Risk: two installed `node_modules` on a dev machine give two Reacts if `dedupe` misses a package. Mitigation: dedupe list in R5 plus a test in eval that renders one shared component with a hook inside eval's tree.
- Risk: Vite dev server blocks files outside root. Mitigation: `server.fs.allow`.
- Risk: product `tests/` now larger (~1,100 lines of config tests removed, component tests added); emulator tests run slower. Accepted.
- [DEFERRED] Pruning unused sub-exports, merging near-duplicate test helpers: 06 audit.

## Acceptance Criteria
- `grep -rn "onolys-common\|@onolys/common" . --exclude-dir=node_modules --exclude-dir=agent_files` returns 0; both lockfiles have no `onolys-common`.
- `onolys/web` `typecheck`, `lint`, `test` (design-system tests included) and `build` pass; `eval/web` `typecheck`, `lint`, `test`, `build` pass from a clean `npm ci` in `eval/web` only.
- Built eval CSS contains classes used only by a shared component (Tailwind source scan works); `public/theme-init.js` is produced in both apps.
- In an eval build, `react` resolves to exactly one path (`npm ls react` plus a bundle check); a shared hook-using component renders under eval's `Root` test.
- `design-system/` imports nothing outside itself (lint rule has a negative test).
- `eval/web/src/ui/` holds `DataTable`, `ToggleChipGroup`, `Disclosure` with tests; no product file imports them.
- Product behavior unchanged: existing product web tests pass with no test edits beyond import paths.
