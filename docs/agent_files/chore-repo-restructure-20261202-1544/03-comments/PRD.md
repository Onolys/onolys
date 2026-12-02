---
status: approved
summary: Rule R1 (1-2 line plain-words comment on every named function and class), enforced by ruff D101/D102/D103 and eslint-plugin-jsdoc on src only, then a ~1,600-item backfill (functions + classes) in ~19 batches behind an owner sample review. No behaviour change.
date: 2026-12-02
---

# PRD: 03-comments (Part 3 of repo restructure)

Repo/branch: `Onolys/onolys`, new branch off `main` after 02 merges · Depends on: 02-restructure merged (paths below are post-02 where they matter; counts measured on today's code) · Owns: `docs/rules/coding-rules.md` (rule 12 only), `{onolys/engine,onolys/api,eval/core,eval/backend}/pyproject.toml` (ruff blocks), `onolys/web/config/eslint.base.js`, `{onolys,eval}/web/package.json` + lockfiles, `onolys/api/openapi.json`, `docs/contracts/`, `onolys/web/src/api/schema.d.ts` (regenerated), all `src/` function bodies' comment lines (comment-only edits).

## TL;DR
Fold R1 into coding rule 12. Python: add ruff `D101`+`D102`+`D103` (public classes, methods, functions) on `src/` only. TS: add `eslint-plugin-jsdoc` (not installed today) with `jsdoc/require-jsdoc` on top-level functions, components, classes and class methods in `src/` only. Lint lands first with a shrinking per-folder baseline, so CI is green every commit. Owner approves a 20-item sample, then ~19 agent batches (<=~100 functions/classes each, one commit each) backfill everything. Comment-only: no logic edits. One side effect: FastAPI route docstrings become public OpenAPI text, so contracts regenerate.

## Problem
Readers cannot tell what a function is for without reading its body. Measured today: 879 named Python functions/methods and 377 top-level TS functions/components have no comment (1,256 total), plus 346 public Python classes with no docstring. Owner decision: classes are in scope (1,256 + 346 = 1,602); only `__init__` (59) stays out. Brief's "~1,700" is 1,661 = all three, so it is covered apart from `__init__`. Nothing stops new undocumented code: no `D` rules in any ruff config, no jsdoc plugin.

## Goals / Non-Goals
- Goals: every in-scope function and class has a 1-2 line plain-words comment; lint blocks new gaps in the covered subset; backfill comments say something the name does not.
- Non-goals: `__init__`, dunders, nested/inline callbacks, lambdas, tests, `tools/`, `scripts/`, generated files; `@param`/`@returns` tags; docstring style rules (D2xx/D4xx); any logic, rename or signature change; docs pages (04).

## Requirements

**R1 text (replaces rule 12 in `docs/rules/coding-rules.md`, number unchanged)**
> 12. **Plain-words comment on every named function and class.** (Flag) Every named function, method, class and React component in a package's `src/` has a 1-2 line comment: Python docstring, TS `/** ... */`. Say what it does, and why if not obvious. Don't restate the name, reference spec or planning ids (`PRD R6`, `SP09`, `FX46`), or describe types the signature already shows. Exempt: lambdas, inline callbacks, nested helpers, `__init__`/dunders, tests, `tools/`, `scripts/`, generated files. Lint enforces public Python functions, methods and classes and all top-level TS functions and classes.

**R2 Python enforcement** (4 ruff configs: engine, api, eval/core, eval/backend; each has `select = ["E","F","I","UP","B"]`, api and eval/backend add `TID251`, eval/core ignores `E501`)
- Add `"D101","D102","D103"` to `select` in all four. No `convention` key (only three rules selected, so no D2xx/D4xx noise).
- Scope = src only: CI runs `ruff check onolys/api` (whole dir), so extend each `per-file-ignores` with `"tests/**"` and `"tools/**"` += `["D101","D102","D103"]` (api, engine have `tools/`; `scripts/` ignored likewise).
- Not selected: D100 (module; 2 gaps, module docstrings already the norm), D104 packages, D105 magic, D106 nested classes, D107 `__init__`.
- Gap: ruff skips `_private` names (319 of the 879 functions, plus ~16 private classes). Backfill covers them; lint does not enforce them (owner-confirmed: no second linter, rule 17).

**R3 TS enforcement**: new `eslint-plugin-jsdoc` devDependency (pin exact, as the repo does; 65.6.3 ran clean against eslint 9.39.5) in `onolys/web` and `eval/web`; loaded in the shared `onolys/web/config/eslint.base.js` via its `load()` helper, so both apps and the design system (`onolys/web/src/design-system`) get it from one block.
```js
{ files: ["src/**/*.{ts,tsx}"], ignores: ["src/**/*.d.ts", "src/generated/**"],
  plugins: { jsdoc }, rules: { "jsdoc/require-jsdoc": ["error", {
    require: { FunctionDeclaration: false, MethodDefinition: true, ArrowFunctionExpression: false,
               FunctionExpression: false, ClassDeclaration: true },
    contexts: [ "Program > FunctionDeclaration", "ExportNamedDeclaration > FunctionDeclaration",
      "ExportDefaultDeclaration > FunctionDeclaration",
      "Program > VariableDeclaration > VariableDeclarator[init.type=/^(ArrowFunctionExpression|FunctionExpression)$/]",
      "ExportNamedDeclaration > VariableDeclaration > VariableDeclarator[init.type=/^(ArrowFunctionExpression|FunctionExpression)$/]" ],
    checkConstructors: false, checkGetters: false, checkSetters: false }] } }
```
Top-level `const Foo = () =>` is how components and helpers are written here, so it counts; handlers/callbacks declared inside a function do not (decision 58). `forwardRef`/`memo` wrappers are not matched: none exist today [verified: grep → 0]. Plain `//` comments do not satisfy the rule, by design. TS classes are rare (a grep finds ~13 `class` declarations across both apps; re-measured with the eslint dry run at start): `ClassDeclaration: true` enforces them and costs nothing if few.

**R4 Backfill** (comment lines only; diff must touch no code line)
- Measured counts and batches (packages split by today's folder; map to 02's new folders when the batch starts). Functions are the 03-time measured counts; classes added per owner decision (Python classes lacking a docstring, measured by AST: engine 87 (78 public), api 118 (117), eval core 42 (40), eval backend 115 (112); public sum 347 vs the 346 D101 count, so re-measure with `ruff --select D101 --statistics` at start). Classes are commented in the same batch as the functions of the same files:

| Package | Missing | Batches (~size) |
|---|---|---|
| engine (`implementation/`) | 144 (90 private) + 87 classes = 231 | E1 steps (~80), E2 llm+scoring (~75), E3 report+core+utils (~76) |
| api | 420 (126 private) + 118 classes = 538 | A1 `external/firestore`+`gcs` (~100), A2 `external/` rest incl. voice (~90), A3 `routes/` (~90), A4 `utils/`+auth+top (~85), A5 voice+tasks (~90), A6 sessions/pipeline/audio/usage/rating/runs/reports (~95) |
| eval core | 109 (48) + 42 classes = 151 | C1 (~75), C2 (~76) |
| eval backend | 206 (55) + 115 classes = 321 | B1-B4 (~80 each) |
| onolys web | 215 (design-system 117: ui 51, auth 48, lib 10, components 7) + TS classes (few) | W1 design-system, W2 features+api+top (~98) |
| eval web | 162 (compare 64+, new-run, history, run) + TS classes (few) | V1 compare, V2 rest (~80 each) |

Total ~1,600 items (1,256 functions + 346 classes + ~16 private classes + TS classes) in ~19 batches (E1-E3, A1-A6, C1-C2, B1-B4, W1-W2, V1-V2; 16 for functions only).

- One agent per batch, one commit per batch (`03-comments: Task N - <batch>`). Max 2 agents at once, different packages.
- Route handlers (`routes/*.py`): FastAPI turns the docstring into the OpenAPI `description` [verified: 19 of 32 ops already carry one]; owner accepted that these become public API text. Write them as consumer-facing text; the same batch/commit regenerates `openapi.json`, `docs/contracts/public`, `schema.d.ts` (CI `git diff --exit-code` at `prod-ci.yml:118` would otherwise fail).

**R5 Comment quality** (examples are real undocumented functions today). A class comment says what the class represents or owns in 1-2 lines (not its fields); same banned list below.
| Lang | Function | Good comment | Why |
|---|---|---|---|
| py | `usage/limits.py:utc_date` | `"""Today's date in UTC as YYYY-MM-DD; the key daily caps are counted under."""` | says the why |
| py | `llm/provider_errors.py:provider_status` | `"""HTTP status from a provider error, read off the exception or its response; None if absent."""` | where it looks, what if missing |
| py | `usage/limits.py:refuse_cap` | `"""Raise the 429 that matches why the cap was hit (interview, concurrent runs, or daily)."""` | maps outcome to behaviour |
| ts | `api/uploadLimits.ts:formatUploadSize` | `/** Byte count as "12 MB", "340 KB" or "900 bytes" for upload-limit messages. */` | shows output shape |
| ts | `design-system/lib/theme.ts:nextTheme` | `/** Next theme in the system -> light -> dark cycle; wraps back to system. */` | non-obvious order |
| ts | `design-system/lib/cn.ts:cn` | `/** Join class names, with later Tailwind classes overriding earlier conflicting ones. */` | explains twMerge |

Banned: restating the name (`"""Get session."""` on `get_session`); "Helper/Utility function", "This function...", "Handles X", "Returns the X" with nothing more; type echoes (`"""str: the id"""`); spec/planning ids; more than 2 lines; `TODO`/`FIXME`; comments that would be wrong after a rename (name no private identifiers of other modules).
Checks per batch: (a) agent self-check script (throwaway, not committed) flags comments that are <3 words, share >=80% of tokens with the function name, or hit a banned phrase; (b) `git diff` shows only added comment lines; (c) lint passes; (d) dev-review samples 10 comments per batch against R5.

## Architecture
```
rule 12 text -> ruff D102/D103 (4 pyproject.toml, src only)
             -> eslint jsdoc/require-jsdoc (onolys/web/config/eslint.base.js -> onolys/web + eval/web)
baseline: per-folder ignore list (ruff per-file-ignores / eslint ignores) -> shrinks one entry per batch -> empty
```
Lint-on-first with baseline (commit 0) keeps CI green and blocks new gaps in finished folders; the last batch of each package removes the final entry. Alternative "lint after backfill" leaves a window where new code regresses.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Python codes | D101 + D102 + D103 (owner: classes in) | all D1xx; functions only (brief decision 58) | Classes are named things readers look up; `__init__` stays out (D107 not selected) |
| 2 | Python private fns/classes | Backfilled, lint-unenforced (owner-confirmed) | pylint C0116; custom AST script; interrogate | No 2nd linter or home-grown check (rule 17); gap is 319 fns |
| 3 | TS rule | `jsdoc/require-jsdoc` + `contexts` for top-level only | `require.ArrowFunctionExpression` (flags every inline callback: 267/232 hits vs 215/162) | Honours "callbacks exempt"; `ClassDeclaration` required |
| 4 | Comment form | one-line `/** */` / docstring, max 2 lines | tagged JSDoc (`@param`) | Matches existing style (379 existing `/**` lines) |
| 5 | Lint timing | on first, baseline shrinks | on after backfill | Green every commit, no regression window |
| 6 | Wire point | shared `eslint.base.js` | per-app configs | One block serves both apps + design system |
| 7 | Route docstrings | public API text, contracts regenerated | `description=` on every decorator; `\f` truncation | Free API docs, least code |
| 8 | Quality gate | owner sample then batch review | lint heuristics | Filler is not lint-detectable |

## Manual steps
- Owner reviews the 20-item sample (8 Python = 7 functions + 1 class, 8 TS, 4 route handlers; mixed packages) before any full batch. Agent opens it as a table: signature, comment.

## Risks / Open Questions
- [RESOLVED: OPEN-1 private Python functions are backfilled with comments but not lint-enforced (decision 2)]
- [RESOLVED: OPEN-2 classes are added to the backfill and enforced with ruff D101 (src only) and `jsdoc/require-jsdoc` `ClassDeclaration` for TS; counts and batch plan updated (346 public classes)]
- [RESOLVED: OPEN-3 route-handler docstrings become public OpenAPI text: accepted; contracts regenerated in the same change; sample includes 4]
- [RESOLVED: measured] Brief's ~1,700 is 1,256 functions + 346 classes + 59 `__init__`; classes are now in scope, `__init__` is not.
- [RESOLVED: measured] `eslint-plugin-jsdoc` not installed (no jsdoc in either `package.json`); runs clean at 65.6.3 under eslint 9.39.5 (dry run in scratch dir; plugin install needs lockfile updates in both apps).
- Risk: agents write filler. Mitigation: R5 checks + sample gate. Risk: a batch edits code accidentally; mitigation: diff-only-comments check, tests for touched package run only in dev-ship.
- [DEFERRED] 02's final folder names may shift batch sizes; sizes re-measured at start (`ruff --select D101,D102,D103 --statistics`, eslint dry run).

## Acceptance Criteria
- `ruff check` per package and `npm run lint` in both web apps pass with zero baseline entries left.
- Zero D101/D102/D103 hits in `src/`; zero `jsdoc/require-jsdoc` hits; tests/tools/scripts untouched.
- Deliberately removing a comment from a public Python function, a public Python class and a top-level TS function fails lint (checked once, reverted).
- Backfill diff contains only comment lines, plus regenerated `openapi.json`, `docs/contracts`, `schema.d.ts`; CI green, including the contracts diff gate.
- Owner approved sample before batch 1; rule 12 text matches R1; self-check flags 0 comments.
