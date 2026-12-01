---
status: draft
summary: Rules for the merged repo - rewrite rule 2, add no-duplicates (18) and config single-source (19), new docs-rules.md (9 rules), one lock in core rule 1, rewrite rule 15, fix old paths, update the AGENTS.md rules paragraph; one rules folder.
date: 2026-11-30
---
# PRD: 05 Rules

Repo/branch: Onolys/onolys / `docs/repo-merge` · Depends on: none (text lands in PR 1; paths assume 01 layout, 02 shared-UI folder, 03 config layout, 04 workflow names) · Owns: `docs/rules/{coding,core,design,infra,docs}-rules.md`, the "Rules" paragraph and the `docs/rules/` table row of root `AGENTS.md`; code untouched.

## TL;DR
Rules-only edits, landing in PR 1. Rule 2 loses its 500-line number. Two rules are appended (18 no duplicated code, 19 one source of truth for config) so numbers stay stable. New `docs-rules.md` has 9 rules. Core rule 1 drops eval pin bumps. Rule 15 stops naming `@onolys/common`. Old repo/path wording is fixed. Eval's rules copy is dropped; it holds no eval-only rule, so nothing needs merging.

## Problem
Facts verified 2026-11-30:
- `coding-rules.md` line 7 says "Copied per repo: the eval repo and onolys-common keep their own copies, synced by hand." Dead after the merge. [verified: `diff` product vs eval rules]
- Rule 2 sets "about 500 lines". Owner no longer wants a size number.
- No rule forbids duplicated code. No docs rule exists.
- Rule 15 names `@onolys/common`, a package 02 removes.
- Core rule 1 mentions "every eval pin bump relocks eval's `uv.lock`". Stale once there is one root lock.
- Rules use old paths: `engine/tools/`, `web/src/features/x`, `engine/src/onolys_engine/CHANGELOG.md`, `Apply to every UI: web/`, `infra/`.
- Config: rule 10 covers constants, rule 11 covers prompt/rule text. Neither covers config files such as `models.yaml`.

Eval rules diff [verified]: `coding-rules.md` and `design-rules.md` are byte-identical to product's. `core-rules.md` differs only by two eval-pin wordings (header "Copy ... synced by hand" and rule 1 pin-bump clause). Eval has no `infra-rules.md`. Eval-only rules to keep: none. The product `infra-rules.md` now covers eval CI too.

## Goals / Non-Goals
**Goals:** one rules set under `docs/rules/` that matches the merged layout; the owner-decided content in the brief, each item checkable by grep or reading.
**Non-Goals:** rule enforcement wiring (04 wires jscpd and the link check); fixing violations (06 audit); rewriting docs pages (07); changing rule 13 (ADR defer) or other rules not listed.

## Requirements

### R1. Rule 2 rewrite (coding-rules)
> 2. **Keep what belongs together in one file; split by feature, never by size.** (Flag)
>    - Do: put one feature in one file. Split when the file holds two features, not when it gets long. `audio/validate.py` stays one file as long as it only validates audio.
>    - Don't: split a file because of its length, or add a line-count limit or CI gate.

### R2. New rule 18 (appended, no renumbering)
Choice: append as 18 under a new heading `## Duplication and config`. Inserting would shift 3-17 and break "rule N" citations in old PRDs and reviews.
> 18. **No duplicated code.** (Block)
>    - Do: when logic or UI repeats with small changes, make one shared function or component that takes parameters. Applies to Python and TypeScript, and across `onolys/` and `eval/`: eval imports `onolys/` code, it never copies it.
>    - Don't: copy a block and tweak it, or keep two near-identical components or functions.
>    - Enforcement: `jscpd` in CI. Report-only until the audit fixes clean the repo, then blocking. Until it blocks, the reviewer applies this rule by reading.

### R3. New rule 19: config single source
Choice: new rule, not an extension of 10 or 11. Rule 10 is code constants, rule 11 is prompt/rule text; config files are a third thing. Rule 10 keeps its own wording, with one path fix (R8).
> 19. **One source of truth for config.** (Block)
>    - Do: each config value lives in one file. Product config lives under `onolys/` (for example `onolys/infra/models.yaml`). Config only eval needs lives under `eval/`. Eval reads product config from `onolys/`.
>    - Don't: keep a copy of a product config file under `eval/`, or the same value in two files.

### R4. Header paragraph of coding-rules
Replace the "Enforcement" and "Copied per repo" lines with:
> Enforcement: the reviewer reads these rules against the diff. Rule 18 is also checked by `jscpd` in CI (report-only at first). **Block** = ... (rest unchanged)

The "Copied per repo ..." paragraph is deleted. Intro line becomes "Apply to all code in this repo (`onolys/` and `eval/`; Python and TypeScript)."

### R5. New `docs/rules/docs-rules.md`
Same format as the others: title, header paragraph, Enforcement line, numbered rules with Do/Don't and tags. Full text:

```
# Docs rules

Apply to every page under `docs/` except `docs/agent_files/`. Read before writing or changing docs. Numbers are stable; PRDs and reviews cite "rule N".

Enforcement: reviewer reads these rules against the diff. Rule 8 is also checked in CI. **Block** = must be fixed; **Flag** = raise it.

1. **One `docs/` tree.** (Block)
   - Do: keep all docs in `docs/`: `onolys/` for the product, `eval/` for the eval site, shared pages at the top (`mission.md`, `architecture.md`) and `rules/`.
   - Don't: add a `docs/` folder inside `onolys/` or `eval/`.
2. **Verify every claim against code.** (Block)
   - Do: read the code, config or run the command, then write. Example: check the default in `constants.py` before writing "the limit is 50".
   - Don't: write from memory or from an older page.
3. **No version history.** (Block)
   - Do: describe how the system works now.
   - Don't: write "formerly", "added in", "was renamed", or changelogs in a page. History lives in git and `docs/agent_files/`.
4. **Plain tone, examples first.** (Flag)
   - Do: short sentences, everyday words. Show the example, then explain it.
   - Don't: use jargon without a one-line definition.
5. **Every page has an Audience line.** (Flag)
   - Do: put `Audience: <who reads this>` under the title. Example: `Audience: maintainers and coding agents`.
   - Don't: leave the reader guessing.
6. **Diagrams are Mermaid flowcharts, about 10 nodes max.** (Flag)
   - Do: use a plain `flowchart`. If it needs more nodes, split it or use a table.
   - Don't: use images, or other Mermaid types.
7. **Every folder README lists its files.** (Flag)
   - Do: list each file in the folder with one line on what it covers.
   - Don't: add or delete a page without updating that README.
8. **Links are checked in CI.** (Block)
   - Do: use relative links to real files. Fix a broken link in the same PR.
   - Don't: merge with a failing link check.
9. **Docs change in the same PR as the code.** (Block)
   - Do: update the pages that describe the code you change, in the same PR.
   - Don't: leave docs for a follow-up.
```
Tags are my choice (owner supplied none): 1,2,3,8,9 Block (checkable, cause drift); 4-7 Flag (style or convention).

### R6. Core rule 1 and header
Header: drop nothing from the product version (the eval-only "Copy ... synced by hand" line never existed in product). Rule 1 Do becomes:
> Do: for any change to engine code or protocol (MITI rules, prompts), bump the `pyproject` minor, add a new `## engine-vN` heading in `onolys/engine/src/onolys_engine/CHANGELOG.md`, and add an `[Engine]` or `[Protocol]` line. Every engine version bump also relocks the root `uv.lock` in that PR. There is one lock for the whole repo; eval uses the engine by local path, so there is no pin to bump.

### R7. Rule 15 rewrite (post-02)
05 owns the text; 02 owns the folder and the Vite alias.
> 15. **`onolys/web` shared UI is the design system.** (Block)
>    - Do: themes, tokens, reusable components, shell pieces (header, footer, account menu, theme toggle, sign-in) and generic helpers (`format`) live in `<shared-ui-dir>` of `onolys/web`. `eval/web` imports them through its alias. A feature keeps only what is specific to it.
>    - Don't: re-implement shared UI inside a feature or in `eval/web`.

### R8. Path and repo wording fixes (grep: `onolys-eval`, `onolys-common`, `@onolys/common`, `engine/`, `web/`, `eval repo`, `infra/`)
| File | Old | New |
|---|---|---|
| coding header | "Copied per repo ... by hand" | deleted (R4) |
| coding rule 6 | `engine/tools/` | `onolys/engine/tools/` |
| coding rule 10 | "(eval has its own in its repo)" | "(eval has its own under `eval/`)" |
| coding rule 14 | `web/src/features/x` -> `web/tests/features/x` | `onolys/web/src/features/x` -> `onolys/web/tests/features/x` |
| coding rule 15 | `@onolys/common` | R7 |
| core rule 1 | engine CHANGELOG path, eval lock | R6 |
| design header | "Apply to every UI: `web/`" | "Apply to every UI: `onolys/web/` and `eval/web/`" |
| infra header + rule 1 | `.github/workflows/ci.yml`, `nightly.yml`, job names, `infra/` | match 04's final workflow and job names; `onolys/infra/`, `eval/infra/` |
Rules 3-5, 9, 11 and 17 use package names (`onolys_engine`) or concepts only; no change.

### R9. AGENTS.md seam
05 owns the "## Rules" section and the `docs/rules/` row of the "Where docs go" table. 01 owns everything else (layout, other table rows, engine link `onolys/engine/README.md`, eval's bullets absorbed). Rules section after merge:
> All agents must read and follow `docs/rules/coding-rules.md` every time, before changing code.
>
> Agents working on UI (`onolys/web/`, `eval/web/`, any UI) must also read and follow `docs/rules/design-rules.md`.
>
> Agents changing CI, workflows, or infra, or running tests, must also read and follow `docs/rules/infra-rules.md`.
>
> All agents must also read and follow `docs/rules/core-rules.md` every time, before changing engine code, protocol, or dataset items.
>
> Anyone writing or changing anything under `docs/` (except `docs/agent_files/`) must also read and follow `docs/rules/docs-rules.md`.

Table row: `docs/rules/` | "Coding rules for all code; design rules for UI; infra rules for CI and tests; docs rules for `docs/`" | Contributors and coding agents.

## Architecture
Files touched, one rules folder, no new tooling:
| File | Action |
|---|---|
| `docs/rules/coding-rules.md` | rules 2, 15 rewritten; 18, 19 appended; header and path fixes |
| `docs/rules/core-rules.md` | rule 1 |
| `docs/rules/design-rules.md` | header path |
| `docs/rules/infra-rules.md` | header and rule 1 names (after 04) |
| `docs/rules/docs-rules.md` | new |
| `AGENTS.md` | Rules paragraph and one table row |
| eval `docs/rules/` | not copied by 01 (dropped) |

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | No-duplicates rule number | Append as 18 | Insert after 8/11 | "Numbers are stable"; PRDs cite them |
| 2 | Config rule | New rule 19 | Extend rule 10 or 11 | Rule 10 = constants in code, 11 = prompt text; config files are separate |
| 3 | Rule 2 tag | Keep Flag | Block | Intent is guidance; no size number to check |
| 4 | Rule 18 tag and enforcement | Block; jscpd report-only then blocking, stated in the rule text | Flag | Owner decision; text names the staging so reviewers know |
| 5 | Docs-rule tags | 1,2,3,8,9 Block; 4-7 Flag | All Block | Content/drift rules block; style rules flag |
| 6 | Eval-only rules | None to merge; eval copy dropped | Keep eval copy | Diff shows only pin wording differs |
| 7 | Rule 15 target | Shared UI folder in `onolys/web` | Name a package | 02 removes the package |
| 8 | docs-rules scope | Excludes `docs/agent_files/` | Cover all of `docs/` | agent_files hold history by design (rule 3) |
| 9 | Rule 13 (ADR defer) | Left unchanged | Edit | Not asked; flagged to 07 |

## Manual steps
None for the owner.

## Risks / Open Questions
- [RESOLVED: default - `onolys/web/src/design-system/` (02 R2) (owner 2026-12-01)] Exact `<shared-ui-dir>` path in `onolys/web` for rule 15: from 02. Default: whatever 02's PRD names; 05's task runs after it.
- [RESOLVED: default - 04's names: `prod-ci`, `prod-deploy-staging`, `prod-deploy-prod`, `prod-nightly`, `prod-pr-preview`, `eval-ci`, `eval-deploy`, `repo-checks.yml`; jobs `prod-*`, `eval-*`, `repo-duplicates`, `repo-docs-links` (owner 2026-12-01)] Final workflow and job names for infra rule 1: from 04 (`prod-*`/`eval-*`). Default: edit the infra header/rule 1 last, copying 04's names.
- [RESOLVED: default - link check excludes `docs/agent_files/**` (04 R7) (owner 2026-12-01)] Link-check scope: does CI skip `docs/agent_files/`? 05 states docs-rules exempt it; 04 must match.
- [DEFERRED] Rule 13 says docs are frozen "during the revamp"; 07 should decide if it still applies.
- [RESOLVED: auto default] Rule tags and numbering as in Decisions.
- Risk: jscpd flags many existing duplicates in report-only; rule 18 is Block in the text. Mitigation: staging sentence in the rule.

## Acceptance Criteria
- `grep -rnE "onolys-eval|onolys-common|@onolys/common|synced by hand|Copied per repo|500" docs/rules AGENTS.md` returns 0 matches.
- Rule 2 contains no digits; rules 18 and 19 are present as 18 and 19; rules 1-17 keep their numbers.
- `docs/rules/docs-rules.md` has 9 numbered rules, an Enforcement line, Do/Don't and a tag on each, matching R5.
- Core rule 1 mentions one root `uv.lock` and no eval pin.
- Rule 15 names no package and points to `onolys/web`.
- Every path in the rules resolves in the 01 layout (`onolys/engine/tools/`, `onolys/web/src/features/`, `onolys/engine/src/onolys_engine/CHANGELOG.md`).
- AGENTS.md Rules section lists docs-rules.md with the "anyone touching `docs/`" trigger, and the table row mentions docs rules.
- No other file differs from the pre-change text apart from the listed edits.
