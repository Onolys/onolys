---
status: approved
summary: Whole-repo audit after PR 1 - past agent_files deleted first, eval objective drafted and owner-approved, 8 Opus auditors (max 2 at once) check rules, mission fit, duplicates, dead/legacy code and security, one ranked report, owner approval, then fix PRs grouped by area and jscpd flipped to blocking.
date: 2026-11-30
---
# PRD: 06 Audit

Repo/branch: Onolys/onolys / new worktree `chore/audit` off main (after PR 1 merges) · Depends on: 01-05 merged in PR 1 · Owns: `docs/agent_files/<audit-folder>/` report and objective, the first-commit deletion of old `agent_files/`, the fix PRs (generated after approval), the jscpd CI flip; no code changes inside the audit itself.

## TL;DR
General audit, not per PR. Ask: does what is built make sense, is it clean, does it serve the mission (product) and an eval objective. First commit deletes old `agent_files/` so auditors see only code. Step 1 drafts the eval objective for owner approval. Then area auditors (Opus, high effort, max 2 at once) check the repo against every rule, find dead/legacy/back-compat code, duplicates and security holes. One ranked report with an "owner decisions" section. Owner approves; fix PRs follow by area via dev-code. No live runs.

## Problem
- Many fast PRs in two days (MITI parts, combos, reflection judge, compare, report tabs) were each reviewed alone; nobody checked the whole.
- The service has no users, so dead, legacy and back-compat code has no reason to exist.
- Public repo: infra, IAM, CI permissions and deploy keys are visible to anyone.
- Duplicates are now a Block rule (18) and config single source is rule 19; the code was written before both.
- Catch-all exception handling that hides failures exists (example: eval `catalog.py` swallows errors); there may be more of the same class.
- Eval has no stated objective, so "does it serve eval" cannot be judged yet.

## Goals / Non-Goals
**Goals:** one ranked, evidence-backed report; every finding has file:line and a proposed fix; owner decisions isolated; fix PRs grouped so each is small to review.
**Non-Goals:** live runs (owner does those); fixing anything during the audit; reading old PRDs, tasks, reviews or git history of them; docs rewrite (07); new features.

## Requirements

### R1. Setup (first commit)
New worktree off main. First commit deletes every `docs/agent_files/*` folder except `docs-repo-merge-20261130-2045` (holds 06, 07 PRDs) and any folder created after it. Auditors are told not to open `docs/agent_files/` at all and not to run `git log`/`blame`/`show` to recover old PRDs. Judge only what exists.

### R2. Eval objective (step 1, gate G1)
One agent drafts <=10 lines: what eval is for, what it measures, against what. Example: "Measure engine MITI coding against human-coded datasets; compare engine versions and combos per line and per global." Input: `docs/mission.md`, eval code, datasets, configs. Nothing else starts until the owner approves or edits it. The approved text is saved as `objective.md` in the audit folder and given to every later auditor.

### R3. Dimensions and findings
A finding = one concrete issue with evidence at file:line, a rule or mission/objective reference, and a proposed fix. No evidence, no finding. Style opinions without a rule are not findings.

| # | Dimension | A finding is | Reference |
|---|---|---|---|
| D1 | Rules | code, config, CI or docs breaking any rule in `docs/rules/*` (coding 1-19, core, design, infra, docs) | rule file + number |
| D2 | Mission / objective fit | built feature not serving the mission (product) or `objective.md` (eval); mission item with no implementation; scope creep | mission principle or objective line |
| D3 | Duplicates | repeated logic or UI, within an area or across `onolys/` and `eval/`; from `jscpd` report plus reading for near-duplicates it misses | rule 18 |
| D4 | Dead / legacy / back-compat | unused code, flags, endpoints, env vars, files, deps; shims, fallbacks, migration or old-format handling, version branches | no users, so all removable |
| D5 | Security | see R4 | severity by exploitability |
| D6 | Error handling | catch-all `except`/`catch` that hides failures, silent defaults, errors turned into empty results | rule on errors in `core-rules.md`, else mission principle 2 (never invent) |
| D7 | Sense / cleanliness | design that does not hold together: two ways to do one thing, misleading names, wrong layer, tests that test nothing | cite the rule if one applies; otherwise label "judgement" |

### R4. Security scope (D5)
App code (injection, SSRF, path handling, unsafe deserialization); auth and authorization on every route; input validation and upload limits; secrets in code, configs, history-free tree, `.env` samples, logs; dependencies (`pip-audit`, `npm audit`, lockfiles, pinned versions); Terraform and IAM (least privilege, public buckets, service-account roles); Cloud Run settings (ingress, unauthenticated invoker, env/secret mounts, CPU/instance limits); CI workflow permissions (`permissions:` blocks, `pull_request_target`, third-party action pinning, secret exposure to forks); deploy keys and tokens (scope, storage, rotation); public-repo leaks (internal hostnames, project IDs, emails in docs and fixtures).

### R5. Severity scale
| Level | Meaning | Example |
|---|---|---|
| S1 Critical | exploitable now, data loss, secret exposed, deploy takeover | unauthenticated route; key committed |
| S2 High | rule Block broken; real security weakness needing a precondition; hidden failure that corrupts results | catch-all swallowing eval errors |
| S3 Medium | rule Flag broken; dead/legacy code; sizeable duplicate | unused endpoint; 40-line copy |
| S4 Low | small cleanliness, naming, minor duplicate | stale comment, unused import |
| Info | observation, no action | |

Each finding also carries confidence (high / medium / low); low-confidence findings must say what check would confirm them.

### R6. Allowed tools
Read, grep, `jscpd`, linters, type checkers, `pip-audit`, `npm audit`, `terraform validate` (no plan/apply), existing tests (only those for the area; no deploy, no network calls to real services, no paid model calls). No code edits, no live runs. Anything needing a live check goes to "owner checks".

### R7. Partition and order
Agents: Opus 5.5, `model: opus`, `effort: high`. Max 2 concurrent, depth 1 (auditors do not spawn). Area auditors do D1, D2, D4, D6, D7 for their area; cross-cutting auditors do D3 and D5 because those cross area lines.

| Wave | Agent | Scope |
|---|---|---|
| 0 | A0 objective | eval objective draft (R2), then gate G1 |
| 1 | A1 | `onolys/api` |
| 1 | A2 | `onolys/engine` |
| 2 | A3 | `onolys/web` (incl. shared UI folder) |
| 2 | A4 | `eval/core`, `eval/backend`, `eval/config`, `eval/datasets` |
| 3 | A5 | `eval/web` |
| 3 | A6 | `docs/`, `AGENTS.md`, README files, rule files themselves (do rules contradict each other or the code?) vs rules and mission |
| 4 | A7 | duplicates, whole repo: `jscpd` run, cross-area reading (eval vs onolys) |
| 4 | A8 | security, app + dependencies |
| 5 | A9 | security, infra: Terraform, IAM, Cloud Run, CI workflows, deploy keys, Dockerfiles |
| 6 | A10 | merge: dedupe, rank, write report |

Waves run two at a time (wave 3 and 4 pairs may be re-paired; wave 5 can pair with wave 4's second agent). Auditors write partial finding files into the audit folder (`partials/<agent>.md`), same columns as the report; A10 merges them. If two auditors report the same issue, keep one row with both refs.

### R8. Auditor inputs (each agent is cold)
- Repo path, area and dimension list, absolute paths to `docs/rules/*.md` and `docs/mission.md`, `objective.md` (from wave 1 on).
- Severity scale, finding rules, partial-file format, allowed tools (R3, R5, R6).
- Explicit bans: no `docs/agent_files/` except `objective.md` and its own partial; no git history; no live runs.
- Rule list to check, stated rule by rule (agent reads each file fully; tick-list in the partial: "rule N: checked, k findings").
- No PRDs, TASKS, old reviews. If something looks odd or unexplained, that is itself a finding (D7), not something to look up.

### R9. Report format
Path: `docs/agent_files/<audit-folder>/report.md`. Sections: 1 Summary (counts by severity and dimension, top 10); 2 Findings table; 3 Owner decisions; 4 Owner checks (live checks the owner runs); 5 Coverage (rules ticked, areas done, areas skipped and why).

Findings columns: `id` (F-001, in rank order) · `severity` · `area` (api, engine, web, eval-core, eval-backend, eval-web, infra, ci, docs) · `rule/mission ref` · `evidence file:line` · `proposed fix` · `fix-PR group`.
Rank: severity, then confidence, then blast radius. Owner decisions: items that change direction (e.g. remove a feature, keep a compat path, change a model default, change objective); each with default and consequence, tagged `OD-n` and linked from findings.

### R10. Gates
| Gate | When | Owner action |
|---|---|---|
| G1 | after A0 | approve or edit eval objective |
| G2 | after report | approve the report, answer owner decisions, strike findings to skip |

Only after G2: generate TASKS per fix PR (dev-tasks, not now), then dev-code runs each.

### R11. Fix PRs
All via dev-code (test-first, dev-review, security PR also dev-security-review). One PR per group; each lists the finding ids it closes. Order:

| # | Group | Why this order |
|---|---|---|
| 1 | Security | S1/S2 first; public repo |
| 2 | Dead / legacy / back-compat | shrinks code before other fixes; removes duplicates for free |
| 3 | Duplicates | on the smaller tree; at the end, flip `jscpd` CI to blocking |
| 4 | Rules breaks (incl. error handling) | after refactors so fixes are not redone |
| 5 | Mission / objective gaps | may add code; last, on a clean base |

A group with large scope splits by area (`api`, `engine`, `web`, `eval`, `infra`). Findings closed by an earlier PR are marked in the report. Merge each PR before starting the next that touches the same files (squash-merge, rebase stacked branches).

### R12. jscpd flip
After PR 3 merges and `jscpd` reports 0 duplicates above the configured threshold, change the CI job from report-only to blocking, in a small PR of its own.

## Architecture
```mermaid
flowchart TD
  P[PR 1 merged] --> W[new worktree, delete old agent_files]
  W --> O[A0 draft eval objective]
  O --> G1{owner G1}
  G1 --> A[area auditors A1-A6]
  A --> X[cross-cutting A7-A9]
  X --> M[A10 merge and rank]
  M --> G2{owner G2}
  G2 --> T[TASKS per fix PR]
  T --> F[fix PRs 1-5]
  F --> J[jscpd blocking]
```
Audit folder: `docs/agent_files/<branch-slug>-<timestamp>/` with `objective.md`, `partials/`, `report.md`.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Partition | Area auditors for rule/dead/mission/error dims; cross-cutting auditors for duplicates and security | Area x dimension grid (~35 agents) | Duplicates and security cross areas; grid is too many agents for 2 slots |
| 2 | Model | Opus 5.5 high (owner) | Sonnet | Judgement-heavy |
| 3 | Order | Objective first, code areas, cross-cutting, merge | All parallel | Objective feeds mission fit; duplicates and security need the area map |
| 4 | Partials then merge | Per-agent partial files, one merger | Shared report written by all | Two concurrent writers conflict; merger dedupes and ranks |
| 5 | Old agent_files | Deleted in first commit (owner) | Keep but forbid | Oddities must surface |
| 6 | Extra dimensions | D6 error handling, D7 sense added | Only owner's list | Owner named the catch-all class and "does it make sense" |
| 7 | Fix order | Security, dead, duplicates, rules, mission | Rules first | Delete before refactor before polish |
| 8 | Tests | Run only area tests | Full suite | Full suite belongs to dev-ship |

## Manual steps
- Owner: approve objective (G1), report and owner decisions (G2).
- Owner: run live checks listed in report section 4.
- Owner: rotate any exposed secret or key found (agents never rotate).
- Owner: GitHub-side settings the audit cannot see from code (branch protection, secret scanning, Actions settings): the report lists them as owner checks.

## Risks / Open Questions
- [RESOLVED: owner-approved default] One docs-only audit PR holds the deletion commit, objective, independent review, partials, report and audit tracking. Merge it before the fix PRs.
- [RESOLVED: owner-approved default] Address confirmed S1/S2 security issues first. S3/S4 findings stay in the security group. All actionable severities are in scope.
- [RESOLVED: owner-approved default] Put live-only verification under Owner checks with an Info entry when it has source evidence. The owner checks are resolved for shipping. Live execution is deferred.
- [RESOLVED: owner-approved default] G1 and G2 use the approved defaults. Track the ordered remediation groups in TASKS.md and generate each fix PR's tasks at the start of its group. The 07 docs rebuild follows remediation and the jscpd gate change.
- Risk: auditors miss runtime-only bugs. Mitigation: owner checks section; they are named, not guessed.
- Risk: report huge. Mitigation: cap partials to evidence-backed items; A10 groups low-severity repeats into one row listing all locations.
- Risk: rule changes in PR 1 not yet matched by code (rules 18, 19 mostly). Expected; those are the findings.

## Acceptance Criteria
- First commit leaves only `docs-repo-merge-20261130-2045` (and later folders) under `docs/agent_files/`; no auditor partial cites an old PRD or git history.
- `objective.md` exists and carries owner approval before any wave-1 partial exists.
- Every file in `docs/rules/` has a tick-list line per rule in some partial (coverage section shows 100%).
- Every area in R7 has a partial; every finding has all 7 columns filled, with file:line that exists.
- Security partials cover every item listed in R4 (each ticked, finding or "clean").
- `report.md` is ranked, has owner decisions and owner checks sections, and no S1/S2 finding lacks a fix proposal.
- No agent ran a live deploy, paid model call or network call to production; no code file changed in the audit PR.
- After G2, fix PRs exist per group in R11 order; `jscpd` CI blocking once duplicates PR merged.
