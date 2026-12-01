---
status: approved (high level)
summary: Three projects. (1) Merge onolys-eval and onolys-common into Onolys/onolys with CI/deploy split by path, config single source, eval `endpoint`, and rule updates (no duplicates, no file-size number, new docs-rules). (2) After PR 1, delete all past agent_files and run a whole-repo audit (rules, mission, duplicates, dead/legacy code, full security) with fixes. (3) Full docs rebuild.
date: 2026-11-30
---
# Repo merge, audit, docs rebuild (brainstorm brief)

## TL;DR
Eval pins the product by commit and the UI lib by tag, so testing an engine change in eval needs push + tag + bump. Project 1 folds everything into public `Onolys/onolys` (`onolys/`, `eval/`, shared `docs/`), sets up path-split CI, and updates the rules. Project 2, after PR 1 merges, deletes every past `agent_files/` folder so the audit sees only code, then audits the whole repo against the rules and the mission and fixes what it finds. Project 3 rebuilds all docs, SP04-style. Nothing starts until all current work (incl. onolys PR #98) is merged.

## Problem (facts verified 2026-11-30)
- `onolys-eval/pyproject.toml` pins `onolys-api` and `onolys-engine` by git `rev`. Every engine change must be pushed, then the pin bumped.
- `@onolys/common` is a git-tag dep: `onolys-eval/web` on `#v0.4.1`, `onolys/web` on `#v0.4.2` (drifted).
- Config duplicated: `onolys/infra/models.yaml` vs `onolys-eval/config/models.yaml`.
- `onolys/eval/` in the product repo is an empty leftover stub.
- Eval runs have no notion of which product endpoint (MITI, later ADHD) they evaluate.
- Rules are copied per repo and synced by hand (`docs/rules/coding-rules.md` says so). Rule 2 sets a ~500-line split guideline the owner no longer wants. No rule forbids duplicated code. No docs rule exists.
- `docs/rules/core-rules.md` rule 1 mentions eval pin bumps and eval's own `uv.lock`; stale after the merge.
- 48 `agent_files/` folders in onolys, 9 in onolys-eval. ~31 product doc pages, ~7 eval doc pages.
- Many fast PRs in the last 2 days (onolys #85-#102, onolys-eval #1-#12, common #4-#7: MITI parts, combos, Jev, reflection judge, compare, report tabs). Owner wants a general audit that what is built makes sense, is clean and serves the objective.

## Target layout
```
Onolys/onolys (public)
  onolys/   api, engine, web, infra, ... (product; staging + prod)
  eval/     backend, core, web, config, datasets, infra, ... (eval site)
  docs/     onolys/, eval/, rules/, architecture.md, mission.md, README.md, agent_files/
```

## Projects
| # | Project | Lands in | Scope |
|---|---|---|---|
| 1 | Repo merge + CI | PR 1 | Move eval into `eval/`, product into `onolys/`; delete empty `onolys/eval` stub; drop `onolys-common` (used parts into `onolys/web`, eval web path alias); Python local path deps; config single source (one `models.yaml`, eval-only config under `eval/`); eval `endpoint` field (`miti`) + run-screen selector; CI/deploy split by path; import guard; root-context Dockerfiles; jscpd duplicate report in CI (report-only); docs link check in CI; rule updates (below). Eval copied in without its `agent_files/`. |
| 2 | Audit + fixes | PR 2 and fix PRs | New worktree off main after PR 1 merges. First commit deletes every `docs/agent_files/` folder except the folders of projects 2 and 3 (and anything created after). Audit, report, owner approval, fix PRs by area. Switch jscpd to blocking once clean. |
| 3 | Docs rebuild | after audit fixes | Full SP04-style rebuild of the single `docs/` tree per `docs-rules.md`. |

All three projects' PRDs are written now, in `docs/agent_files/docs-repo-merge-20261130-2045/`.

## Rule changes (in PR 1)
- `coding-rules.md` rule 2 rewritten: keep what belongs together in one file; split by feature, never by size. No line number.
- `coding-rules.md` new rule (Block): no duplicated code. Logic or UI repeated with minor changes becomes one shared function or component taking parameters. Applies to Python and TypeScript, and across `onolys/` and `eval/` (eval reuses `onolys/` code, never copies it). Enforced by jscpd in CI: report-only first, blocking after audit fixes.
- New `docs/rules/docs-rules.md`, same format as other rule files (numbered, Do/Don't, Block/Flag): (1) one `docs/` tree with `onolys/`, `eval/` and shared pages; (2) every claim verified against code, not memory; (3) no version history / "formerly" / "added in" outside `agent_files`; (4) plain tone, short sentences, examples first; (5) Audience line on every page; (6) Mermaid flowcharts only, about 10 nodes max; (7) every folder README lists its files; (8) links checked in CI; (9) docs updated in the same PR as the code they describe.
- One rules folder: drop eval's copy and the "copied per repo, synced by hand" line.
- `core-rules.md` rule 1 updated for local path deps (no eval pin bump; one lock as applicable).
- "One source of truth" for config written into `coding-rules.md`.

## Audit (project 2)
- Run by Opus 5.5 high-effort sub-agents (max 2 concurrent).
- Inputs: code, configs, infra, CI, current docs, `docs/rules/*`, `docs/mission.md`, and an eval objective the audit drafts first for owner approval (e.g. "measure engine MITI coding against human-coded datasets; compare engine versions and combos per line and per global"). No PRDs, tasks or old `agent_files` (deleted first, so anything odd is caught).
- Checks: whole repo vs every rule; does the built work make sense and serve the mission/objective; duplicates (jscpd + reading); dead code, legacy code, back-compat code (nobody uses the service yet, so all of it goes); full security pass (app code, auth, input handling, secrets, dependencies, Terraform, IAM, Cloud Run settings, CI workflow permissions, deploy keys).
- Not in scope: live runs.
- Output: one ranked findings report plus an "owner decisions" section for direction-changing items. Owner approves, then fix PRs grouped by area (dead/legacy, duplicates, rules breaks, security, mission gaps).

## Docs rebuild (project 3)
SP04 approach (see commit 4139add1 `04-docs-pass/PRD.md`): delete stale pages, rewrite every page against code, Mermaid flowcharts, running examples, "who decides what" tables, Audience lines, folder indexes, link check. Uses code and current docs only, not old `agent_files` from git history.

## Decision log
| Decision | Alternative rejected | Why |
|---|---|---|
| One repo `Onolys/onolys` with `onolys/` and `eval/` (owner) | Separate repos | Push+tag+bump loop too slow |
| Copy files fresh, no git history (owner) | subtree / filter-repo | Not needed |
| Archive `onolys-eval`, `onolys-common` after move (owner) | Keep alive | Single source |
| Remove `onolys-common`; used parts into `onolys/web` (owner) | Shared package | Fewer moving parts |
| Landing copies what it needs from common (owner) | Dep on merged repo | Owner choice |
| No npm workspace; eval web uses Vite alias + tsconfig `paths` into `onolys/web`, lists its UI deps, single React copy (owner) | npm workspaces | Not needed |
| Python eval uses local path deps on `onolys/api`, `onolys/engine` (Claude, owner agreed) | Git rev pin | Local edits visible at once |
| Repo stays public, eval included (owner) | Private | Onolys is public |
| CI/deploy split: `eval/**` -> eval only; `onolys/**` -> staging + prod only (owner) | One pipeline | No cross deploys |
| `onolys/engine/**`, `onolys/api/**` also trigger eval deploy (owner) | Eval only on `eval/**` | Eval runs that code |
| CI guard: `onolys/` must not import `eval/` (Claude) | Convention | Keep eval out of prod |
| Dockerfiles build from repo root (Claude) | Per-folder context | Eval image needs api + engine |
| Config single source; eval-only config under `eval/`; one `models.yaml` (owner; default owner of models.yaml = `onolys/infra/`, eval reads it) | Copies | Drift |
| Eval report YAML (`tabs`) lives in `eval/` (owner) | Engine folder | Eval-only |
| Eval `endpoint` field, only `miti`, existing runs = `miti`; run-screen selector (owner) | No field yet | Future endpoints |
| Engine `evaluations/<endpoint>/` pattern (Claude) | New structure | Already in place |
| All 5 merge parts in PR 1 (owner) | Split merge PRs | Owner choice |
| Three separate projects: merge+CI, audit+fixes, docs (owner) | One project | Clear PRs |
| Order: PR 1 -> audit -> fixes -> docs (owner) | Docs before audit | Docs written once, after code settles |
| Delete all past `agent_files/` except projects 2 and 3, in a fresh worktree after PR 1, before audit (owner) | Keep history; delete in PR 1 | Audit must see only code, so oddities surface |
| General audit, not per PR; ignore PRDs (owner) | Per-PR audit vs PRDs | Judge what exists against mission and rules |
| Audit by Opus 5.5 high sub-agents; no live runs (owner) | Sonnet; live runs | Depth; runs are owner's |
| Eval objective drafted by audit for owner approval (owner) | No objective | Something to measure against |
| Remove all dead, legacy, back-compat code (owner) | Keep compat | No users yet |
| Full security pass incl. infra and CI (owner) | App only | Public repo |
| Dead/legacy removal happens in audit fixes, not PR 1 (owner) | Sweep in PR 1 | PR 1 already large; audit sees code as is |
| Fix PRs grouped by area after owner approves report (owner) | One fix PR | Smaller manual reviews |
| No-duplicates rule: Block, in `coding-rules.md`, jscpd in CI report-only then blocking (owner) | Flag only; own file | Enforced, staged |
| Rule 2 rewritten without size number (owner) | Delete rule | Keep "fewer files" intent |
| One `docs/` tree with `onolys/`, `eval/`, shared (owner) | Per-folder docs | One index, one link check |
| Full SP04-style docs rebuild, link check in CI (owner) | Light fix | Owner choice |
| `docs-rules.md` with 9 rules, same format as other rule files (owner) | No docs rule | Prevent drift |
| Docs rebuild uses code + current docs only (owner) | Read old agent_files from history | Clean slate |
| Docs rules land in PR 1 (Claude) | Land with docs project | Audit checks against them |
| Start only after all current work merged, incl. onolys #98; then rebase onto main (owner) | Start now | Avoid double work |
| Any `onolys/` path eval imports (api, engine, web) triggers eval deploy; infra, docs, root config do not (owner) | Only engine/api | Eval web aliases into `onolys/web` |
| No other PRs open during PR 1; owner handles it (owner) | Parallel PRs | PR 1 moves every folder |
| Datasets copied into public repo in PR 1; licences not a blocker (owner) | Hold datasets out | Licences closed (owner 2026-12-01) |
| PR 1 copies needed GitHub secrets/WIF to `Onolys/onolys`; old repos archived only after first green eval deploy from merged repo (owner) | Archive at merge | Safe cutover |
| One move commit; one root `.github/workflows/` with `prod-*` / `eval-*` prefixes; one uv workspace + one lock; eval may import `onolys/` api, engine, web; import guard is a CI script; eval keeps its current GCP project/deploy target; root AGENTS.md/CLAUDE.md absorb eval's (Claude) | Alternatives left to design | Builder-check answers |
| Projects 2 and 3 get scope-level PRDs now; this branch's folder survives the agent_files deletion (Claude) | Task-level now | Audit output decides fixes |
| Left to dev-design: jscpd thresholds/ignores, models.yaml union, `.dockerignore`, `endpoint` storage/backfill (Claude) | Decide now | Design detail |

## Goals / non-goals / anti-goals
- Goals: engine edits visible to eval locally with no push; no cross deploys; one rules folder and one docs tree; audit catches anything odd, unsafe, duplicated, dead or off-mission; docs match code.
- Non-goals: live eval runs in the audit; dataset licensing (owner); landing repo changes beyond copying common pieces.
- Anti-goals: eval code reachable from prod; a product change deploying eval code that breaks prod or vice versa; back-compat shims kept "just in case"; docs rewritten twice.

## Owner follow-ups
- Dataset licences in a public repo: [RESOLVED: closed, legal ok (owner 2026-12-01)].
- Archive `Onolys/onolys-eval` and `Onolys/onolys-common` after the move.
- Landing: copy needed common pieces in.
- Approve eval objective and audit report.
- Merge onolys #98 and other current work before PR 1 starts.
- Repo admin may need to add GitHub secrets/WIF bindings to `Onolys/onolys`.

## Open risks
- PR 1 is large: mitigate by one commit per task and a CI green gate per task.
- Path-split CI misfires (eval change deploys prod): test with dry-run path filters on sample diffs before enabling deploys.
- jscpd noise on generated or fixture files: tune ignores in PR 1.
- Deleting `agent_files` loses context the docs rebuild needed: accepted by owner; code is the source.
