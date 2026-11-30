---
status: approved (high level)
summary: Merge Onolys/onolys-eval and Onolys/onolys-common into Onolys/onolys (folders onolys/ and eval/), drop the git/tag pins so eval imports product code locally, split CI/deploy by path, one source of truth for config, and add an `endpoint` field (first value `miti`) to eval runs. Starts only after all current work is merged.
date: 2026-11-30
---
# Repo merge + eval endpoint (brainstorm brief)

## TL;DR
Today eval pins the product by commit and the UI lib by tag, so testing an engine change in eval means push + tag + bump. Fold everything into the public `Onolys/onolys` repo: `onolys/` (product) and `eval/` (eval) top-level folders, eval reads product code straight from disk. Remove `onolys-common`. Robust CI/deploy split by path. Add an `endpoint` concept to eval (only `miti` now, `adhd` etc. later). Do NOT start until all current work is merged.

## Problem (facts verified 2026-11-30)
- `onolys-eval/pyproject.toml` pins `onolys-api` and `onolys-engine` via git `rev` on `Onolys/onolys` (was `6d81bbb`). Every engine change must be pushed, then the pin bumped, before eval sees it.
- `@onolys/common` is a git-tag dep: `onolys-eval/web` on `#v0.4.1`, `onolys/web` on `#v0.4.2` (already drifted).
- Config duplicated: `onolys/infra/models.yaml` and `onolys-eval/config/models.yaml` are near-identical copies.
- `onolys/eval/` in the product repo is an empty leftover stub (`core/`, `datasets/` with no real content).
- Eval runs have no notion of which product endpoint (MITI, later ADHD, ...) they evaluate.

## Target layout
```
Onolys/onolys (public)
  onolys/   api, engine, web, infra, ... (product; staging + prod)
  eval/     backend, core, web, config, datasets, infra, ... (eval site)
  docs/     shared docs, rules
```

## Decision log
| Decision | Alternative rejected | Why |
|---|---|---|
| One repo `Onolys/onolys` with top-level `onolys/` and `eval/` (owner) | Keep separate repos | Push+tag+bump loop to test locally is too slow |
| Copy files in fresh, no git history kept (owner) | `git subtree` / filter-repo to keep history | Not needed |
| Archive `Onolys/onolys-eval` and `Onolys/onolys-common` after the move (owner) | Keep them alive | Single source |
| Remove `onolys-common`; its parts used by the product move into `onolys/web` (owner) | Keep as shared package | Fewer moving parts |
| Landing (`Onolys/onolys-landing`) copies whatever it needs from common into itself (owner) | Path/tag dep on the merged repo | Owner choice; landing not a concern |
| No npm workspace (owner) | npm workspaces | Not needed; eval web imports shared UI via a path alias (Vite alias + tsconfig `paths`) pointing into `onolys/web`. Eval web must also list those UI deps (React, Radix, ...) and the alias must resolve a single React copy |
| Python: eval depends on `onolys/api` and `onolys/engine` by local path (uv path deps / workspace members), no git rev pin (Claude's call, owner agreed) | Keep git pin | Local edits visible immediately |
| Repo stays public, eval included (owner) | Private repo | Onolys is public now |
| Dataset licensing/redistribution in a public repo is the owner's to handle (owner) | Claude audits | Owner task, see Owner follow-ups |
| CI/deploy split by path: `eval/**` -> eval deploy only; `onolys/**` -> staging + prod only (owner) | One pipeline | Eval changes must never deploy product and vice versa |
| Changes to `onolys/engine/**` or `onolys/api/**` ALSO trigger eval deploy (owner, "sure") | Eval only on `eval/**` | Eval runs that code directly; otherwise deployed eval runs a stale engine |
| CI guard: fail if anything under `onolys/` imports from `eval/` (Claude's call) | Trust convention | Keeps eval code out of prod |
| Dockerfiles build from repo root context (Claude's call) | Per-folder context | Eval image needs `onolys/api` + `onolys/engine` |
| One source of truth for config: product config under `onolys/`, eval-only config (eval routes, stt, prices, per-evaluation report YAML with its `tabs` property) under `eval/`; no duplicated `models.yaml` (owner) | Keep copies | Drift |
| Add "one source of truth" as a written rule in `docs/rules/coding-rules.md` (owner) | thepass dev-code rules / AGENTS.md | Owner choice |
| Eval report YAML (`tabs` property, defines tabs and what to see) lives in `eval/` (owner) | In product engine folder | It is eval-only; possibly still being built in current work, place it wherever it lands under `eval/` |
| Add `endpoint` to eval: a field on each run, first and only value `miti`; existing runs = `miti` (owner) | No field until ADHD exists | Future endpoints (e.g. `adhd`) |
| Eval run screen: endpoint selector/filter that scopes runs (and datasets/options) shown (owner) | No filter | Needed once more endpoints exist; no visible change while all runs are `miti` |
| Engine pattern `engine/.../evaluations/miti/` extends to `evaluations/<endpoint>/` (Claude's call) | New structure | Already in place |
| Start only after all current work is done and merged (owner) | Start now | Avoid double work |

## Suggested sub-projects (order)
1. Merge repos: move `onolys-eval` into `eval/`, product into `onolys/`, delete empty `onolys/eval` stub, local path deps for Python, archive old repos.
2. Remove `onolys-common`: move used parts into `onolys/web`, eval web path alias, landing copies its own.
3. Config single source of truth + rule in `docs/rules/coding-rules.md`; dedupe `models.yaml`; eval yaml (incl. report `tabs`) under `eval/`.
4. CI/deploy split by path + import guard + root-context Dockerfiles.
5. Eval `endpoint` field (`miti`) + run-screen selector.

## Owner follow-ups
- Dataset licences for public repo (AnnoMI, CASAA, HLQC, overrides, others): decide what may be public; non-redistributable data stays outside the repo (e.g. GCS).
- Archive `Onolys/onolys-eval` and `Onolys/onolys-common` on GitHub after the move.
- Landing: copy needed common pieces in.

## Open questions
- None blocking. Exact `models.yaml` owner (product vs eval) decided in design (default: product `onolys/infra/models.yaml`, eval reads it).
