---
status: approved
summary: Design index for the 4-part Onolys repo restructure (cleanup, restructure, comments, docs) - sub-project table, dependency order, locked decisions, resolved owner decisions.
date: 2026-12-02
---

# Repo restructure: design index

Brief: [brainstorm.md](brainstorm.md) (approved, decision log). No user-visible behaviour change.

## Sub-projects

| # | Folder | Scope | Depends on | PRs | Status |
|---|---|---|---|---|---|
| 01 | [01-cleanup](01-cleanup/PRD.md) | Delete API-key feature, OpenAPI quickstart (script, test, nightly job, docs), `v*` trigger + WIF tag clause, 8 tags, combos add-on, eval ffmpeg, root untracked leftovers; 2 dead `futures.md` links; post-merge ops (GH env policy, tf apply, Firestore `api_keys`), all agent-run | none | 1 (+ post-merge ops) | PRD approved |
| 02 | [02-restructure](02-restructure/PRD.md) | API `external/ (incl. voice) routes/ utils/`, engine `config/ implementation/` (`Combo` -> `AllowedPipeline`), web `shared/` split, contracts grouping, tests location, infra flatten + secrets `latest`, new `*-sessions` buckets + full data wipe + old-bucket delete | 01 merged | 5: 02a de-dup + eval single-source (engine bump), 02b engine (bump), 02c API + eval imports + contracts, 02d web + tests location, 02e infra + new buckets + data wipe + old-bucket delete | PRD approved |
| 03 | [03-comments](03-comments/PRD.md) | Rule 12 text; ruff D101/D102/D103 + eslint jsdoc incl. classes (src only, baseline shrinks); ~1,600-item backfill (1,256 functions + 346 classes) in ~19 batches behind owner sample review | 02 merged | 1 (lint + batches) | PRD approved |
| 04 | [04-docs](04-docs/PRD.md) | Re-check vs 02 path maps first; `docs/README.md` walkthrough + index, 5 mermaid diagrams, glossary, engine-internals, troubleshooting, release-flow, session-lifecycle, stale/path sweep incl. all package READMEs, `container-images.md` fix, `futures.md` note, docs rules 9/10; comment-only workflow/`*.tf` edits in one last commit; no CI job | 03 merged | 1 | PRD approved |

## Order

```mermaid
flowchart LR
    P01["01 cleanup"] --> P02a["02a de-dup"] --> P02b["02b engine"] --> P02c["02c API"] --> P02d["02d web + tests"] --> P02e["02e infra + buckets + wipe"] --> P03["03 comments"] --> P04["04 docs"]
```

Source: PRD "Depends on" lines; 02 section 0 (work order). 02d may run in parallel with 02c if workflow edits merge first (02 PRD); default is sequential. 02e's live `SESSION_BUCKET` step must precede its merge (cross-PRD item h).

## Locked decisions

- Full log: [brainstorm.md](brainstorm.md) decision log.
- Four sequential parts, one PR each (02 = five PRs); each later part branches from `main` after the previous merges.
- No behaviour change (only exception: single-source wording of eval "session too long" text, decision 55).
- Eval imports updated to new paths; no compat shims (rule 16).
- Eval depends only on engine + `onolys_api.external|utils`; engine stands alone.
- New rules appended as next numbers; existing numbers are cited and never renumbered. Landing: coding 20 (R4), 21 (R5), 1 rewritten (R6), 12 (R1, now covers classes); core 3, 4; infra 3 (R7); design 7 (R8); docs 9 reworded + 10 new. Checked against current counts (coding 19, core 2, design 6, docs 9, infra 2): no collisions.
- Local = ruff/typecheck only; tests run in CI.
- Owner decisions of 2026-12-02 are in the table below; every PRD tag is `[RESOLVED: ...]` and all PRDs are `status: approved`.

## Decisions and cross-PRD items

### Resolved decisions (owner, 2026-12-02)

| # | PRD | Item | Answer |
|---|---|---|---|
| 1 | 01 | Quickstart + `tools/test_quickstart.py` | DELETE: `onolys/api/tests/tools/test_quickstart.py`, `api_docs.py` quickstart, `dev.sh --quickstart`, the nightly test/job, docs mentions (`local-setup.md`, `testing/README.md`, `api/README.md`); 01 R6 lists them |
| 2 | 01 | Firestore `api_keys` delete rights | Agent deletes the docs on staging and prod (gcloud available) |
| 3 | 01 | `terraform apply` of WIF tag tightening | Agent runs it, staging then prod, plan checked first |
| 4 | 01 | Root untracked leftovers (`engine/ engines/ frontend/ web/ infra/`, incl. `frontend/.env.local`) | Delete without listing; everything needed is in the repo; no local copies kept |
| 5 | 01 | Login-persistence check | REMOVED from scope entirely (requirements, ACs, manual steps dropped) |
| 6 | 02 | O1 Gemini Live adapter `voice/provider.py` | Moves to `external/voice/`; no R6 exception |
| 7 | 02 | O2 `request_body.py` | Stays separate from `utils/http.py` |
| 8 | 02 | O3 Extra merges | None |
| 9 | 02 | O4 `codepoints.ts`; `goal.ts`/`SetupFields` | `features/report/`; `features/session/` |
| 10 | 02 | O5 `external/email/providers.py` | Split per service: `resend.py`, `firebase_links.py` |
| 11 | 02 | O6 Eval `EVALUATION_IDS` and similar lists | Eval reads them from the engine directly; eval's copies removed; no drift test |
| 12 | 02 | O7 `onolys/firebase/rules-test/` | Renamed to `tests/` |
| 13 | 02 | O8 Live Cloud Run secret refs | No checks; Terraform switches to `latest`; owner redeploys all envs later; gcloud describe/update-secrets step removed |
| 14 | 02 | O9 Old bucket sizes / copy method | Nothing copied: new `onolys-{staging,eval,prod}-sessions` buckets, old buckets deleted |
| 15 | 02 | O10 `BlobPointer.uri` / `artifacts_prefix` old-bucket strings | Moot: ALL session data and reports wiped (GCS objects + Firestore session/run/report/related docs) in every env. Eval datasets verified separate (`eval/datasets/` = manifests only; content in `DATASETS_BUCKET`), no migration. 02e and 02f merged into one PR; `SESSION_BUCKET`-before-merge gotcha kept |
| 16 | 02 | O11 `utils/logging.py` name | `utils/log.py` |
| 17 | 02 | O12 YAML-header scope | Engine YAML + `onolys/infra/*.yaml` + eval `miti.yaml`; dataset YAML excluded |
| 18 | 03 | OPEN-1 Private Python functions | Backfilled with comments; not lint-enforced |
| 19 | 03 | OPEN-2 Classes | Added to the backfill; enforced by ruff D101 (src only) and `jsdoc/require-jsdoc` `ClassDeclaration`; 346 public classes, ~19 batches |
| 20 | 03 | OPEN-3 Route-handler docstrings become OpenAPI text | Accepted; contracts regenerated in the same change |
| 21 | 04 | OPEN-1 Re-check against 02 | Agreed: first requirement (R0) of 04 |
| 22 | 04 | OPEN-2 `futures.md` dead links | 01 removes the 2 links (added to 01 Owns); 04 adds the feature-flags note |
| 23 | 04 | OPEN-3 `container-images.md` ffmpeg staleness | 04 fixes it |
| 24 | 04 | OPEN-4 `check_docs.py` CI job | NOT now; removed from 04, one-line deferred idea in 04 Non-Goals; ACs are manual/grep checks |
| 25 | 04 | OPEN-5 Comment-only edits in workflows/`*.tf` | Accepted, all in ONE commit at the end of 04 |
| 26 | 04 | OPEN-6 Package README path sweep | 04 does it; 02 touches package READMEs only where CI requires |

### Cross-PRD items (orchestrator)

| # | Item | Action / recommendation |
|---|---|---|
| a | 04 written before 02's PRD existed; post-02 path names (`engine-internals`, `eval-infrastructure.md`, `contracts/public/<group>/`, `utils/constants.py` for D3, `utils/log.py`, `scripts/ci/tests/`) assumed | Agreed (item 21): re-check 04 against 02 path maps (sections 2-6) as 04's first requirement; 02 does not mention the `isolated-environments.md` rename, 04 owns it |
| b | Rule numbering: 04 says brief "R9" cannot be a new docs rule 9 (exists) -> reword 9 + add 10. 02 adds R4-R8 (coding 20/21, core 3/4, infra 3, design 7, coding 1 rewrite + 5, 10 text); 03 folds R1 into coding 12 | Consistent with current rule counts; 02 header line now says docs 9 reworded + 10 new |
| c | Comment count: brief ~1,700; 03 measured 1,256 functions + 346 classes in scope (`__init__` 59 stays excluded) | Use ~1,600 |
| d | Stale docs: brief ~12; 04 measured ~40 stale today + ~160 links changed by 01-03 | Use 04's table |
| e | 01 drops eval ffmpeg -> `container-images.md` goes stale; not in 01's Owns | Resolved (item 23): 04 fixes it |
| f | `futures.md` dead link may fail link check on 01's PR | Resolved (item 22): 01 removes the 2 links and owns `futures.md` for that; 04 adds the feature-flags note |
| g | Engine bumps: 01 0.22->0.23 (`engine-v23`), 02a ->0.24, 02b ->0.25; each own `engine-vN` heading + `[Engine]` line + `uv.lock` | Strict sequence; each rebases on previous |
| h | 02e: `SESSION_BUCKET` must be set on all live services (api, worker, voice; eval backend, worker) before 02e merges; staging deploys on push to `main` (new code needs it at boot) | 02 section 6 steps 1-3 (additive Terraform apply, set var, keep `AUDIO_BUCKET`) for all three envs before merge; wipe + old-bucket delete per env after its smoke; prod after the prod release |
| i | Shared files touched by several parts: `docs/rules/*.md` (02, 03, 04), `.github/path-filters.yml` (01, 02b), `pyproject` ruff blocks (02c eval banned-api, 03 D rules), `eslint.base.js` (03), generated `openapi.json` + `docs/contracts` + `schema.d.ts` (01, 02c, 03), `CHANGELOG.md` (01, 02a, 02b), `repo-checks.yml` (02d), `prod-deploy-prod.yml` (01, 02), `prod-nightly.yml` (01), package READMEs (01 quickstart lines, 04 sweep) | Strict order avoids conflicts; each part rebases on main |
| j | 01 now deletes quickstart + `test_quickstart.py` (item 1, matches brief); 01 finds no Firestore rules entry for `api_keys` (brief says delete one) | Resolved; rules item dropped in 01 |
| k | 02 adds `routes/local_blob` and `routes/dev_docs` beyond brief's route list; class `Combo` -> `AllowedPipeline`, `Engine.combo` -> `Engine.allowed_pipeline` (02b, with YAML/module rename) so "combo" leaves code | Resolved: 04 glossary says "allowed pipeline"; 04 renames its `miti-protocol-and-combos` page; eval's own "model combo" term stays |
| l | 02's phases vs brief's "one PR each" for four parts | Resolved: owner approved 5 PRs = 02a de-dup, 02b engine, 02c API, 02d web + tests, 02e infra + buckets + data wipe |

## Next step

All PRDs approved with every question resolved. Run dev-tasks per PRD.
