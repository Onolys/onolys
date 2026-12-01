---
status: draft
summary: Index of the 7 sub-project PRDs for the repo merge, audit and docs rebuild, with phases, dependencies, seams, open questions and owner steps.
date: 2026-11-30
---
# Repo merge, audit, docs rebuild: index

Brief and full decision log: [brainstorm.md](brainstorm.md).

## 1. Sub-projects
| # | Name | PR | Phase | Depends on | Scope | PRD |
|---|---|---|---|---|---|---|
| 01 | repo-move | PR 1 | 1 | none | One move commit: product under `onolys/`, eval copied fresh to `eval/`, one uv workspace + lock, root-context Dockerfiles, path fixes | [PRD](01-repo-move/PRD.md) |
| 05 | rules | PR 1 | 1 | none (independent; task order after 02/04 for names) | Rule 2 rewrite, new rules 18 (no dup) and 19 (config), `docs-rules.md`, core rule 1, wording fixes | [PRD](05-rules/PRD.md) |
| 02 | drop-common | PR 1 | 2 | 01 | `@onolys/common` source into `onolys/web/src/design-system/` (`@ds` alias); eval web aliases it; eval-only controls to `eval/web/src/ui/` | [PRD](02-drop-common/PRD.md) |
| 03 | config-endpoint | PR 1 | 2 | 01 | One config copy in `onolys/infra/` (models, routes, stt, prices; eval keeps report YAMLs only). D08 superseded the original endpoint field and selector. | [PRD](03-config-endpoint/PRD.md) |
| 04 | ci-deploy | PR 1 | 3 | 01, 02, 03 | Path-split workflows, deploy gate, import guard, jscpd report, link check, secrets/WIF | [PRD](04-ci-deploy/PRD.md) |
| 06 | audit | PR 2+ | 4 | PR 1 merged (04), 05 | Delete old `agent_files`, whole-repo audit, ranked report, fix PRs by area, jscpd flip to blocking | [PRD](06-audit/PRD.md) |
| 07 | docs-rebuild | later | 5 | 06 fixes | Rebuild single `docs/` tree SP04-style per `docs-rules.md` | [PRD](07-docs-rebuild/PRD.md), [tasks](07-docs-rebuild/TASKS.md) |

## 2. Dependency graph
```mermaid
flowchart LR
  P01[01 repo-move] --> P02[02 drop-common]
  P01 --> P03[03 config-endpoint]
  P02 --> P04[04 ci-deploy]
  P03 --> P04
  P04 -->|PR 1 merged| P06[06 audit]
  P05[05 rules] --> P06
  P06 --> P07[07 docs-rebuild]
```

## 3. Locked decisions (full log in brainstorm.md)
- One public repo `Onolys/onolys`: `onolys/`, `eval/`, shared `docs/`. Eval copied fresh, no history, no its `agent_files`. Archive `onolys-eval`/`onolys-common` only after first green merged eval deploy.
- `onolys-common` removed; no npm workspaces; eval web uses Vite alias + tsconfig paths. Eval Python uses local workspace deps (no rev pin).
- CI/deploy split by path; `onolys/{api,engine,web}` also trigger eval deploy; import guard keeps prod free of eval.
- Config single source. The original eval `endpoint` field and backfill plan were superseded by [D08](https://github.com/Onolys/onolys/pull/130) and the [recorded live data work](03-config-endpoint/TASKS.md#task-5--live-data-steps).
- Rules: no size number, no-duplicates Block (jscpd report-only, then blocking after audit), new docs-rules, one rules folder.
- Order: PR 1 -> audit -> fixes -> docs. Audit by Opus high agents (max 2), no live runs, deletes old agent_files first, removes all dead/legacy/back-compat code, full security pass.
- Nothing starts until all current work (incl. onolys #98) is merged; no other PRs open during PR 1.

## 4. Cross-cutting seams
- Shared UI path: `onolys/web/src/design-system/` (02) is the `<shared-ui-dir>` for rule 15 (05 R7).
- Config single source: everything except eval report YAMLs (and dataset data) lives in `onolys/` (`infra/{models,prices}.yaml`, `infra/staging/{routes,stt_providers}.yaml`); eval image copies them; all four are eval deploy triggers (03 OPEN-1/2, 04 filter).
- [RESOLVED: owner 2026-12-01] Eval Firebase deploy files (`firebase.json`, `firestore.rules`, `firestore.indexes.json`) stay in `eval/`. Principle: eval files live in `eval/`, onolys files in `onolys/` (01 R1, 03 R1).
- Catalog returns partial list + `errors` list; eval web shows an error banner naming failing datasets (04 R9; new response field touches eval web types).
- Link check excludes `docs/agent_files/**` (04 R7; matches docs-rules scope in 05).
- 04 adds `repo-checks.yml` (shared checks) besides `prod-*` / `eval-*`; flagged deviation from prefix lock.
- Root `pyproject.toml`/`uv.lock` trigger both pipelines (04 vs 01 R3).
- `.dockerignore`: root file for api + eval `Dockerfile.dockerignore` (01); 04 verifies BuildKit in CI.
- `engine_identity` reads `GIT_SHA` env with git fallback (01); SHA is whole-repo commit.
- 01 owns paths, not workflows; 04 owns workflows; 05 owns rule text but copies 04 workflow names into infra rule 1.
- Rule 13 (docs frozen) left by 05, un-deferred and tagged Flag by 07.
- Pruning unused sub-exports and route-body duplication deferred to 06.
- Docs rewrite deferred to 07; 01 only fixes paths.

## 5. Open questions
| Id | Question | Default | Owner? |
|---|---|---|---|
| 01-1 | Copy `eval/datasets` as-is (licences)? | RESOLVED: copy as-is (licences closed, legal ok, owner 2026-12-01); `test_repo_guard` stays | No |
| 01-2 | One `.dockerignore` or two? | Two; revisit if no BuildKit in CI (verify in 04) | No |
| 01-3 | Combined `uv lock` bumps prod pins (litellm/openai)? | Seed from product lock; accept only eval-forced changes | No |
| 01-4 | `engine_identity` = whole-repo SHA differs per eval-only commit | Accept; 03 may add path-scoped hash | No |
| 01-5 | Both emulators bind 8080/9099 | Document (CI jobs separate) | No |
| 02-1 | Tailwind `@import "@ds/..."` may ignore Vite alias in eval CSS | Try alias; else relative path | No |
| 02-2 | `components.json` (shadcn CLI) | Drop | No |
| 02-3 | Does `v0.5.0` tag equal common `main`? | Copy `main`; diff at copy time | No |
| 03-1 | Eval must redeploy when moved config changes | RESOLVED: 04 adds all four moved files (`models`, `prices`, staging `routes`, `stt_providers`) to eval filter | No |
| 03-2 | Eval `stt_providers.yaml` identical to product's | RESOLVED (owner 2026-12-01): eval copy deleted; all config except report YAMLs lives in `onolys/` | No |
| 03-3 | Engine folders flat, not `evaluations/<endpoint>/` | Leave; endpoint is eval-side mapping | No |
| 03-4 | `PROD_ENGINE` default per endpoint | Deferred to 2nd endpoint | No |
| 04-1 | jscpd `minLines`/`minTokens`/ignores | 10/80, tests ignored; tune; 06 owns blocking | No |
| 04-3 | WIF binding and Cloud Run state unverified | RESOLVED (owner 2026-12-01): gcloud at `/root/google-cloud-sdk/bin/gcloud`, owner account; agents check in task 1 | No |
| 04-4 | One broken dataset hides the list? | RESOLVED (owner 2026-12-01): list returns good datasets + `errors`; web banner; detail errors | No |
| 04-5 | Eval emulator shard count | Split by test dir; 2 if each shard < 5 min | No |
| 04-6 | `eval-deploy` is whole-pipeline on any eval trigger | Deferred (per-component gating) | No |
| 05-1 | Exact shared-ui path for rule 15 | 02's `onolys/web/src/design-system/` | No |
| 05-2 | Final workflow/job names for infra rule 1 | Copy 04's names; edit last | No |
| 05-3 | Link check skips `docs/agent_files/`? | Yes (04 matches) | No |
| 06-1 | Audit PR contents | Docs-only PR 2 (deletion, objective, partials, report), merged before fixes | No |
| 06-2 | Security bar to block fix PR 1 | S1 and S2 only | Owner |
| 06-3 | Live-check-only findings | Owner checks + Info finding | Owner |
| 07-1 | Keep `infra.md` / `staging-e2e.md` detail? | One `onolys/reference/infra.md` of verifiable facts | No |
| 07-2 | Doc edits inside audit fix PRs | Yes, minimal (docs-rules 9) | No |
| 07-3 | `testing/` split | `onolys/testing/` only; eval commands in `eval/implementation/` | No |

Note: 04 has no OPEN-2 (numbering gap in PRD). Deferred items are in the PRDs.

## 6. Owner manual steps
Owner follow-ups are deferred and do not gate implementation or its PRs. The operational order and prior evidence are in the [cutover runbook](04-ci-deploy/cutover-runbook.md).

- After the first green `eval-deploy` from merged `main`: archive `Onolys/onolys-eval` and `onolys-common` and delete old repo variables.
- Later: enable required checks / `main` ruleset (suggested `prod-required`, `eval-required`, `repo-required`).
- Dataset licences: [RESOLVED: closed, legal ok (owner 2026-12-01)].
- 02: landing repo copies needed common pieces itself.
- 06: G1 and G2 were resolved using the approved defaults in [audit PR #105](https://github.com/Onolys/onolys/pull/105). The owner will run live checks, rotate any exposed secret, and review GitHub-side settings (branch protection, secret scanning and Actions).
- 07: review eval concept pages, MITI wording and clinical examples, and confirm any stale-fact edits to `mission.md`. See the [docs rebuild PRD](07-docs-rebuild/PRD.md#manual-steps).

The owner will also handle [primary checkout cleanup and final verification](01-repo-move/TASKS.md#task-8--local-cleanup-reinstall-final-verification), [config verification](03-config-endpoint/TASKS.md#task-6--final-verification) and the remaining [deployment and acceptance checks](04-ci-deploy/cutover-runbook.md#deferred-owner-follow-ups). Prior work on WIF, the GitHub eval environment and variables, and live data is recorded in the [cutover evidence](04-ci-deploy/cutover-evidence.md).
