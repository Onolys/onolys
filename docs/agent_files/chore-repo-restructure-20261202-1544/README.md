---
status: draft
summary: Design index for the 4-part Onolys repo restructure (cleanup, restructure, comments, docs) - sub-project table, dependency order, locked decisions, open questions.
date: 2026-12-02
---

# Repo restructure: design index

Brief: [brainstorm.md](brainstorm.md) (approved, decision log). No user-visible behaviour change.

## Sub-projects

| # | Folder | Scope | Depends on | PRs | Status |
|---|---|---|---|---|---|
| 01 | [01-cleanup](01-cleanup/PRD.md) | Delete API-key feature, `v*` trigger + WIF tag clause, 8 tags, combos add-on, eval ffmpeg, local leftovers; login-persistence check; post-merge ops (GH env policy, tf apply, Firestore `api_keys`) | none | 1 (+ post-merge ops) | PRD draft |
| 02 | [02-restructure](02-restructure/PRD.md) | API `external/ routes/ utils/`, engine `config/ implementation/`, web `shared/` split, contracts grouping, tests location, infra flatten + secrets `latest`, bucket rename | 01 merged | 6: 02a de-dup + eval single-source (engine bump), 02b engine (bump), 02c API + eval imports + contracts, 02d web + tests location, 02e infra + new buckets, 02f old-bucket delete | PRD draft |
| 03 | [03-comments](03-comments/PRD.md) | Rule 12 text; ruff D102/D103 + eslint jsdoc (src only, baseline shrinks); ~1,256-function backfill in ~16 batches behind owner sample review | 02 merged | 1 (lint + batches) | PRD draft |
| 04 | [04-docs](04-docs/PRD.md) | `docs/README.md` walkthrough + index, 5 mermaid diagrams, glossary, engine-internals, troubleshooting, release-flow, session-lifecycle, stale/path sweep, `check_docs.py` CI job, docs rules 9/10 | 03 merged | 1 | PRD draft |

## Order

```mermaid
flowchart LR
    P01["01 cleanup"] --> P02a["02a de-dup"] --> P02b["02b engine"] --> P02c["02c API"] --> P02d["02d web + tests"] --> P02e["02e infra + buckets"] --> P02f["02f old buckets"] --> P03["03 comments"] --> P04["04 docs"]
```

Source: PRD "Depends on" lines; 02 section 0 (work order). 02d may run in parallel with 02c if workflow edits merge first (02 PRD); default is sequential.

## Locked decisions

- Full log: [brainstorm.md](brainstorm.md) decision log.
- Four sequential parts, one PR each (02 = six PRs); each later part branches from `main` after the previous merges.
- No behaviour change (only exception: single-source wording of eval "session too long" text, decision 55).
- Eval imports updated to new paths; no compat shims (rule 16).
- Eval depends only on engine + `onolys_api.external|utils`; engine stands alone.
- New rules appended as next numbers; existing numbers are cited and never renumbered. Landing: coding 20 (R4), 21 (R5), 1 rewritten (R6), 12 (R1); core 3, 4; infra 3 (R7); design 7 (R8); docs 9 reworded + 10 new. Checked against current counts (coding 19, core 2, design 6, docs 9, infra 2): no collisions.
- Local = ruff/typecheck only; tests run in CI.

## Open questions / risks

### [OPEN] items in the PRDs (26)

| # | PRD | Item | Default / recommendation in PRD |
|---|---|---|---|
| 1 | 01 | Quickstart + `tools/test_quickstart.py`: brief says delete, PRD decision 2 keeps (bearer-only) | Keep; confirm |
| 2 | 01 | Agent gcloud rights for Firestore bulk-delete on both projects | Try staging; if denied owner runs the two commands |
| 3 | 01 | `terraform apply` of WIF tightening by agent vs owner (not covered by bucket-migration decision) | Agent applies |
| 4 | 01 | Root `infra/` + `frontend/.env.local` may hold values not stored elsewhere | Delete as decided; list filenames (not contents) first |
| 5 | 01 | Login symptom may be deployed-site-only; emulator check could pass while real site fails | Emulator check + owner real-site check |
| 6 | 02 | O1 Gemini Live adapter (`voice/provider.py`) is an outside service not in brief's `external/` list | Leave, note as R6 exception; alt split to `external/voice/` |
| 7 | 02 | O2 `request_body.py` into `utils/http.py`? | Keep separate |
| 8 | 02 | O3 Extra merge candidates (`runs/docs`+`reports/docs`, `scoring/normalize`->`locate`, `spans`->`scoring/span`, `sessions/models`->`docs`) | Not merged until owner OKs |
| 9 | 02 | O4 `codepoints.ts` in `features/report/` vs `design-system/lib/`; `goal.ts`/`SetupFields` in `features/session/` vs new `features/setup/` | `features/report/`, `features/session/` |
| 10 | 02 | O5 Split `external/email/providers.py` per service | No |
| 11 | 02 | O6 Eval `EVALUATION_IDS` etc. encode engine facts | Add drift test only |
| 12 | 02 | O7 Rename `onolys/firebase/rules-test/` to `tests/` | Yes |
| 13 | 02 | O8 Live Cloud Run secret refs numbered? Terraform cannot change them | Read-only `gcloud run services describe` x5; if numbered, `update-secrets ...:latest` per service per env |
| 14 | 02 | O9 Old bucket object counts/sizes unknown (rsync vs Storage Transfer) | `gcloud storage du -s` per bucket |
| 15 | 02 | O10 Stored `BlobPointer.uri` / `artifacts_prefix` embed old bucket name | Harmless (reads use `key`); verify one old report loads; no rewrite |
| 16 | 02 | O11 `utils/logging.py` name reads like stdlib | Follow brief |
| 17 | 02 | O12 YAML-header scope | Include `onolys/infra/*.yaml` + eval `miti.yaml`; exclude dataset YAML |
| 18 | 03 | OPEN-1 Enforce private Python functions (319, ~36%) by lint? | No; backfilled but unenforced; needs owner nod |
| 19 | 03 | OPEN-2 Add classes (346 D101) later? | Exempt (decision 58) |
| 20 | 03 | OPEN-3 Route-handler docstrings become public OpenAPI text | Yes; sample includes 4 |
| 21 | 04 | OPEN-1 02 PRD was absent when written; assumed post-02 names | Re-audit and adapt at start (02 PRD now exists: see cross-PRD item a) |
| 22 | 04 | OPEN-2 `futures.md` dead link may fail `repo-docs-links` on 01's PR | 01 removes 2 links; 04 adds feature-flags note |
| 23 | 04 | OPEN-3 `container-images.md` stale from 01 (ffmpeg), owned by nobody | 04, unless 01 adds it |
| 24 | 04 | OPEN-4 New CI job `check_docs.py` not in brief | Add; fallback AC greps only |
| 25 | 04 | OPEN-5 Comment-only edits in workflows/`*.tf` trip path filters / staging scope | Accept, one commit |
| 26 | 04 | OPEN-6 Does 02 rewrite package READMEs it moves? | 04 sweeps what remains |

### Cross-PRD items (orchestrator)

| # | Item | Action / recommendation |
|---|---|---|
| a | 04 written before 02's PRD existed; post-02 path names (`engine-internals`, `eval-infrastructure.md`, `contracts/public/<group>/`, `utils/constants.py` for D3, `scripts/ci/tests/`) assumed | Re-check 04 against 02 path maps (sections 2-6) when 04 starts; 02 does not mention the `isolated-environments.md` rename, 04 owns it |
| b | Rule numbering: 04 says brief "R9" cannot be a new docs rule 9 (exists) -> reword 9 + add 10. 02 adds R4-R8 (coding 20/21, core 3/4, infra 3, design 7, coding 1 rewrite + 5, 10 text); 03 folds R1 into coding 12 | Consistent with current rule counts; 02 header line "04 adds R9" is stale wording - treat as docs 9 reworded + 10 new |
| c | Comment count: brief ~1,700; 03 measured 1,256 in scope (classes 346 and `__init__` 59 excluded per decision 58) | Use 1,256 |
| d | Stale docs: brief ~12; 04 measured ~40 stale today + ~160 links changed by 01-03 | Use 04's table |
| e | 01 drops eval ffmpeg -> `container-images.md` goes stale; not in 01's Owns | Assign to 01 (cheap) or 04 (default) |
| f | `futures.md` dead link may fail link check on 01's PR | 01 removes the 2 links (04 OPEN-2); add `futures.md` to 01's Owns |
| g | Engine bumps: 01 0.22->0.23 (`engine-v23`), 02a ->0.24, 02b ->0.25; each own `engine-vN` heading + `[Engine]` line + `uv.lock` | Strict sequence; each rebases on previous |
| h | 02e: `SESSION_BUCKET` must be set on all live services (api, worker, voice; eval backend, worker) before 02e merges; staging deploys on push to `main` (new code needs it at boot) | Migration steps 1-4 per env before merge; prod before the prod release |
| i | Shared files touched by several parts: `docs/rules/*.md` (02, 03, 04), `.github/path-filters.yml` (01, 02b), `pyproject` ruff blocks (02c eval banned-api, 03 D rules), `eslint.base.js` (03), generated `openapi.json` + `docs/contracts` + `schema.d.ts` (01, 02c, 03), `CHANGELOG.md` (01, 02a, 02b), `repo-checks.yml` (02d, 04), `prod-deploy-prod.yml` (01, 02) | Strict order avoids conflicts; each part rebases on main |
| j | 01 keeps quickstart + `test_quickstart.py` (decision 2) while brief decision log lists them for deletion; 01 finds no Firestore rules entry for `api_keys` (brief says delete one) | Owner confirm (item 1); rules item dropped in 01 |
| k | 02 adds `routes/local_blob` and `routes/dev_docs` beyond brief's route list; keeps class `Combo` / `Engine.combo` while renaming YAML/module (04 glossary calls it "allowed pipeline (was combos)") | Confirm naming in glossary at 04 time |
| l | 02's 6 phases vs brief's "one PR each" for four parts | Brief says order only; 02 split (D1) is the PRD's proposal - owner approves |

## Next step

Owner resolves each [OPEN] item in its PRD ([RESOLVED: ...] or [DEFERRED]), then run dev-tasks per PRD.
