---
status: draft
summary: Rule R1 (1-2 line plain-words comment on every named function), enforced by ruff D102/D103 and eslint-plugin-jsdoc on src only, then a ~1,250-function backfill in ~16 batches behind an owner sample review. No behaviour change.
date: 2026-12-02
---

# PRD: 03-comments (Part 3 of repo restructure)

Repo/branch: `Onolys/onolys`, new branch off `main` after 02 merges · Depends on: 02-restructure merged (paths below are post-02 where they matter; counts measured on today's code) · Owns: `docs/rules/coding-rules.md` (rule 12 only), `{onolys/engine,onolys/api,eval/core,eval/backend}/pyproject.toml` (ruff blocks), `onolys/web/config/eslint.base.js`, `{onolys,eval}/web/package.json` + lockfiles, `onolys/api/openapi.json`, `docs/contracts/`, `onolys/web/src/api/schema.d.ts` (regenerated), all `src/` function bodies' comment lines (comment-only edits).

## TL;DR
Fold R1 into coding rule 12. Python: add ruff `D102`+`D103` (public methods/functions) on `src/` only. TS: add `eslint-plugin-jsdoc` (not installed today) with `jsdoc/require-jsdoc` on top-level functions, components and class methods in `src/` only. Lint lands first with a shrinking per-folder baseline, so CI is green every commit. Owner approves a 20-function sample, then ~16 agent batches (<=~100 functions each, one commit each) backfill everything. Comment-only: no logic edits. One side effect: FastAPI route docstrings become public OpenAPI text, so contracts regenerate.

## Problem
Readers cannot tell what a function is for without reading its body. Measured today: 879 named Python functions/methods and 377 top-level TS functions/components have no comment (1,256 total). Brief's "~1,700" holds only if classes (346) and `__init__` (59) are added (=1,661); those are out of scope (decision 58). Nothing stops new undocumented code: no `D` rules in any ruff config, no jsdoc plugin.

## Goals / Non-Goals
- Goals: every in-scope function has a 1-2 line plain-words comment; lint blocks new gaps in the covered subset; backfill comments say something the name does not.
- Non-goals: classes, `__init__`, dunders, nested/inline callbacks, lambdas, tests, `tools/`, `scripts/`, generated files; `@param`/`@returns` tags; docstring style rules (D2xx/D4xx); any logic, rename or signature change; docs pages (04).

## Requirements

**R1 text (replaces rule 12 in `docs/rules/coding-rules.md`, number unchanged)**
> 12. **Plain-words comment on every named function.** (Flag) Every named function, method and React component in a package's `src/` has a 1-2 line comment: Python docstring, TS `/** ... */`. Say what it does, and why if not obvious. Don't restate the name, reference spec or planning ids (`PRD R6`, `SP09`, `FX46`), or describe types the signature already shows. Exempt: lambdas, inline callbacks, nested helpers, `__init__`/dunders, classes, tests, `tools/`, `scripts/`, generated files. Lint enforces the public Python subset and all top-level TS.

**R2 Python enforcement** (4 ruff configs: engine, api, eval/core, eval/backend; each has `select = ["E","F","I","UP","B"]`, api and eval/backend add `TID251`, eval/core ignores `E501`)
- Add `"D102","D103"` to `select` in all four. No `convention` key (only two rules selected, so no D2xx/D4xx noise).
- Scope = src only: CI runs `ruff check onolys/api` (whole dir), so extend each `per-file-ignores` with `"tests/**"` and `"tools/**"` += `["D102","D103"]` (api, engine have `tools/`; `scripts/` ignored likewise).
- Not selected: D100 (module; 2 gaps, module docstrings already the norm), D101 classes, D104 packages, D105 magic, D106, D107 `__init__`.
- Gap: ruff skips `_private` names (319 of the 879). Backfill covers them; lint cannot [OPEN-1].

**R3 TS enforcement**: new `eslint-plugin-jsdoc` devDependency (pin exact, as the repo does; 65.6.3 ran clean against eslint 9.39.5) in `onolys/web` and `eval/web`; loaded in the shared `onolys/web/config/eslint.base.js` via its `load()` helper, so both apps and the design system (`onolys/web/src/design-system`) get it from one block.
```js
{ files: ["src/**/*.{ts,tsx}"], ignores: ["src/**/*.d.ts", "src/generated/**"],
  plugins: { jsdoc }, rules: { "jsdoc/require-jsdoc": ["error", {
    require: { FunctionDeclaration: false, MethodDefinition: true, ArrowFunctionExpression: false,
               FunctionExpression: false, ClassDeclaration: false },
    contexts: [ "Program > FunctionDeclaration", "ExportNamedDeclaration > FunctionDeclaration",
      "ExportDefaultDeclaration > FunctionDeclaration",
      "Program > VariableDeclaration > VariableDeclarator[init.type=/^(ArrowFunctionExpression|FunctionExpression)$/]",
      "ExportNamedDeclaration > VariableDeclaration > VariableDeclarator[init.type=/^(ArrowFunctionExpression|FunctionExpression)$/]" ],
    checkConstructors: false, checkGetters: false, checkSetters: false }] } }
```
Top-level `const Foo = () =>` is how components and helpers are written here, so it counts; handlers/callbacks declared inside a function do not (decision 58). `forwardRef`/`memo` wrappers are not matched: none exist today [verified: grep → 0]. Plain `//` comments do not satisfy the rule, by design.

**R4 Backfill** (comment lines only; diff must touch no code line)
- Measured counts and batches (packages split by today's folder; map to 02's new folders when the batch starts):

| Package | Missing | Batches (~size) |
|---|---|---|
| engine (`implementation/`) | 144 (90 private) | E1 steps+llm (83), E2 scoring+report+core+utils (61) |
| api | 420 (126 private) | A1 `external/firestore`+`gcs` (~110), A2 `external/` rest + auth (~90), A3 `routes/`+`utils/`+top (~90), A4 voice+tasks (~100), A5 sessions/pipeline/audio/usage/rating/runs/reports (~100) |
| eval core | 109 (48) | C1 (~55), C2 (~55) |
| eval backend | 206 (55) | B1, B2 (~100 each) |
| onolys web | 215 (design-system 117: ui 51, auth 48, lib 10, components 7) | W1 design-system, W2 features+api+top (~98) |
| eval web | 162 (compare 64+, new-run, history, run) | V1 compare, V2 rest (~80 each) |

- One agent per batch, one commit per batch (`03-comments: Task N - <batch>`). Max 2 agents at once, different packages.
- Route handlers (`routes/*.py`): FastAPI turns the docstring into the OpenAPI `description` [verified: 19 of 32 ops already carry one]. Write them as consumer-facing text; the batch regenerates `openapi.json`, `docs/contracts/public`, `schema.d.ts` (CI `git diff --exit-code` at `prod-ci.yml:118` would otherwise fail).

**R5 Comment quality** (examples are real undocumented functions today)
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
| 1 | Python codes | D102 + D103 | all D1xx; add D101 | Matches decision 58; classes/`__init__` out of scope |
| 2 | Python private fns | Backfilled, lint-unenforced | pylint C0116; custom AST script; interrogate | No 2nd linter or home-grown check (rule 17); gap is 319 fns |
| 3 | TS rule | `jsdoc/require-jsdoc` + `contexts` for top-level only | `require.ArrowFunctionExpression` (flags every inline callback: 267/232 hits vs 215/162) | Honours "callbacks exempt" |
| 4 | Comment form | one-line `/** */` / docstring, max 2 lines | tagged JSDoc (`@param`) | Matches existing style (379 existing `/**` lines) |
| 5 | Lint timing | on first, baseline shrinks | on after backfill | Green every commit, no regression window |
| 6 | Wire point | shared `eslint.base.js` | per-app configs | One block serves both apps + design system |
| 7 | Route docstrings | public API text, contracts regenerated | `description=` on every decorator; `\f` truncation | Free API docs, least code |
| 8 | Quality gate | owner sample then batch review | lint heuristics | Filler is not lint-detectable |

## Manual steps
- Owner reviews the 20-function sample (8 Python, 8 TS, 4 route handlers; mixed packages) before any full batch. Agent opens it as a table: signature, comment.

## Risks / Open Questions
- [OPEN-1] Enforce private Python functions (319, ~36%)? Default: no (decision 2). Needs owner nod since R1 says "every named function".
- [OPEN-2] Add classes (346 D101) later? Default: exempt per decision 58.
- [OPEN-3] Route-handler docstrings become public text: OK with owner? Default: yes; sample includes 4.
- [RESOLVED: measured] Brief's ~1,700 is 1,256 in-scope + 346 classes + 59 `__init__`.
- [RESOLVED: measured] `eslint-plugin-jsdoc` not installed (no jsdoc in either `package.json`); runs clean at 65.6.3 under eslint 9.39.5 (dry run in scratch dir; plugin install needs lockfile updates in both apps).
- Risk: agents write filler. Mitigation: R5 checks + sample gate. Risk: a batch edits code accidentally; mitigation: diff-only-comments check, tests for touched package run only in dev-ship.
- [DEFERRED] 02's final folder names may shift batch sizes; sizes re-measured at start (`ruff --select D102,D103 --statistics`, eslint dry run).

## Acceptance Criteria
- `ruff check` per package and `npm run lint` in both web apps pass with zero baseline entries left.
- Zero D102/D103 hits in `src/`; zero `jsdoc/require-jsdoc` hits; tests/tools/scripts untouched.
- Deliberately removing a comment from a public Python function and a top-level TS function fails lint (checked once, reverted).
- Backfill diff contains only comment lines, plus regenerated `openapi.json`, `docs/contracts`, `schema.d.ts`; CI green, including the contracts diff gate.
- Owner approved sample before batch 1; rule 12 text matches R1; self-check flags 0 comments.
