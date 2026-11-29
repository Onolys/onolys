---
status: draft
summary: Index for the 11 post-revamp follow-up sub-projects (PRDs 00-06b): scope table, 6 build waves (max 2 parallel), dependency graph, locked decisions, cross-PRD seams, consolidated open questions, owner-only steps.
date: 2026-11-29
---
# Post-revamp follow-ups: index

Source of locked decisions: [brainstorm.md](brainstorm.md). Repos: `onolys` = Onolys/onolys (product + engine), `eval` = Onolys/onolys-eval.

## Sub-projects

| # | PRD | Repo | Scope | Depends on | Wave |
|---|---|---|---|---|---|
| 00 | [00-readiness](00-readiness/PRD.md) | onolys | Green main (web-e2e flake), Terraform plan/apply staging then prod, deploy main to prod, record hosted gates, fix stale status text | none | W1 |
| 01 | [01-report-engine-cuts](01-report-engine-cuts/PRD.md) | onolys (+ tiny eval docs commit) | Report Method -> Notes, drop citation/not-official/reflection warning (web + engine), Delete red, drop "close this tab"; engine-v2 + in-package CHANGELOG + `engine_version()`/`changelog()`; `core-rules.md` in both repos | 00 | W2 |
| 02 | [02-eval-ui-cleanup](02-eval-ui-cleanup/PRD.md) | eval | One nested `reports/miti.yaml`; cut Counts/Head-to-head/±1/dot plots; `globals_exact`; shared `ComboValueTable`; one combo picker everywhere; legend from engine protocol; line view "All" | none | W1 |
| 03 | [03-per-combo-runs](03-per-combo-runs/PRD.md) | eval | One run doc = one engine x combo; no launch doc; runs page multi-select (<=4), Open/Re-run/Cancel/Delete; duplicate guard; multi-run compare `?runs=`; `engine_identity()` seam; purge old data at deploy | 02 | W2 |
| 04 | [04-version-global-perline](04-version-global-perline/PRD.md) | eval | `engine-vN` + sha per run, changelog dialog + route, Global view tab, per-session line table, inline line reasons, pin bump to onolys main | 01, 03 (also 02) | W3 |
| 05a | [05a-per-slot-metric](05a-per-slot-metric/PRD.md) | eval | `slot_accuracy`/`slot_macro_f1`/`slot_detail` on fixed volleys, engine merge rules; Deep dive "Slot-level agreement" | 02 | W4 |
| 05b | [05b-parts-splitter](05b-parts-splitter/PRD.md) | onolys (engine) | `segment.parts` step, `combos.yaml` table + pipeline load check, two prompt add-ons, `Combo.check_kind`; `miti` unchanged | 01 | W3 |
| 05c | [05c-miti-parts](05c-miti-parts/PRD.md) | onolys (engine) then eval | `miti-parts` evaluation: part mode in `llm.code_batches`, `batch` mapping, `{id, code}` reply; eval registers id, `LINE_EVALUATIONS`, pin bump | 05a, 05b (also 01, 02, 03) | W5 |
| 05d | [05d-miti-jev](05d-miti-jev/PRD.md) | onolys (engine) then eval | `miti-jev` evaluation via LiteLLM `adecisions` (TypeSafe Jev): `decide` seam, `kind` in models.yaml, `code.jev`, `jev.rate_globals`, report `classifier` block, kind check on launch | 05c (also 05a, 05b, 04, 01) | W6 |
| 06a | [06a-onolys-cleanup](06a-onolys-cleanup/PRD.md) | onolys | architecture.md rewrite + ADRs folded, drop eval docs, voice 7 -> 2 modules, resolver SA off `DEPLOYER_STAGING_SA`, WIF var names, `live-tfvars.py`, `EVAL_CAP_DAY` -> `SESSION_CAP_DAY`, prod Resend SMTP, `BlobStore.read_range`, export `MAX_CHANGE_GOAL_CHARS` | 01, 00 | W4 |
| 06b | [06b-eval-cleanup](06b-eval-cleanup/PRD.md) | eval | Eval docs refresh + new `backend-api.md`, drop `EVAL_` prefix (settings + GitHub vars), `git_sha` out of tfvars, seed tests via real create_run/tick/worker, import onolys constant + `read_range` | 06a, 04, 03 | W5 |

## Build waves (max 2 in parallel)

| Wave | Pair | Needs |
|---|---|---|
| W1 | 00 readiness (onolys) ‖ 02 eval UI cleanup (eval) | none |
| W2 | 01 report+engine cuts (needs 00) ‖ 03 per-combo runs (needs 02) | W1 |
| W3 | 05b parts splitter (needs 01) ‖ 04 version/Global view/per-line (needs 01, 03) | W2 |
| W4 | 06a onolys cleanup (needs 01) ‖ 05a per-slot metric (needs 02) | W3 |
| W5 | 05c miti-parts (needs 05a, 05b) ‖ 06b eval cleanup (needs 06a, 04) | W4 |
| W6 | 05d miti-jev (needs 05c) | W5 |

Notes:
- Each wave's pair sits in different repos/areas so they do not conflict, with the exceptions flagged under "Seams" (W5 both touch eval).
- Engine version bumps: 05b, 06a, 05c, 05d each bump the engine version (01 is engine-v2 / `0.2.0`; later PRs use "the next engine version at merge time", engine-v(N+1) / `0.(N+1).0`). The PR that merges later rebases and takes the next N (CHANGELOG + pyproject minor).
- Eval pin bumps (`onolys-engine` + `onolys-api` `rev` in `pyproject.toml` + `uv lock`, both to onolys main at coding time): 04 (after 01), 05c, 05d, 06b.

## Dependency graph

Edges are every "Depends on" in the PRDs (A --> B = B needs A). Extras beyond the wave list are in the table above and marked dotted.

```mermaid
graph LR
  00 --> 01
  00 --> 06a
  01 --> 04
  01 --> 05b
  01 --> 06a
  01 -.-> 05c
  01 -.-> 05d
  02 --> 03
  02 --> 04
  02 --> 05a
  02 -.-> 05c
  03 --> 04
  03 --> 06b
  03 -.-> 05c
  04 --> 06b
  04 -.-> 05d
  05a --> 05c
  05a -.-> 05d
  05b --> 05c
  05b -.-> 05d
  05c --> 05d
  06a --> 06b
```

Cross-SP interface edges (declared in PRDs, not "Depends on" lines):
- 05a <-> 05b: 05a needs engine `build_volleys` (not public); default import from `onolys_engine.steps.segment` behind one eval wrapper, ask 05b to export it only if it already touches `segment.py`.
- 04 reads the 03 seam: `runs/versions.py:engine_identity()` (03 stub body, 04 fills), `?runs=` compare loader, run doc fields.
- 04 reads 01: `engine_version()` / `changelog()`.
- 05a/05c/05d: every counted instance must keep `turn_id` (05a R6); 05c extends the line gate to `LINE_EVALUATIONS`, 05d appends itself.
- 02 -> 05c/05d: `reports/miti.yaml` `evaluations:` list gets `miti-parts`, `miti-jev` (boot check requires every id claimed).
- 05b -> 05c/05d: `combos.yaml` rows `planned` -> `active`; 05d sets `model_kind` and wires `check_kind`.
- 06a -> 06b: `BlobStore.read_range`, `onolys_engine.MAX_CHANGE_GOAL_CHARS`.
- 01 -> 06a/05b/05c/05d: CHANGELOG format, parser test, "bump on engine/protocol change" rule.

## Locked decisions (see brainstorm.md for the full list)

- Engine versioning: integer N, tag `engine-vN`, pyproject `0.N.0`, in-package `CHANGELOG.md` (`## engine-vN — date`, `[Engine]`/`[Protocol]` lines), `engine_version()` + `changelog()` public accessors; any engine/protocol change bumps in the same PR (core-rules).
- Item/dataset change = new id (core-rules rule 2).
- One run per combo (engine x model/settings), `launch_id` tag only, no launch doc; comparable = equal `session_set_hash`; compare key = `run_id`; max 4 runs; exact-duplicate guard (`dedupe_key`).
- Reports: one `reports/miti.yaml` per evaluation family with an `evaluations:` list; tabs come from the API; shared combos picker.
- `combos.yaml` is the single source of legal segment x coder x model-kind pairs, checked at pipeline load; `kind: chat|classifier` in models.yaml (05d).
- Eval owns eval docs (06a deletes onolys copies, 06b rewrites eval's).
- Resend for prod auth mail (06a), custom SMTP sender in Identity Platform.
- No migration (rule 16): purge old eval data (`eval_runs`, `eval_cells`, `eval_slots`, `eval-reports/` blobs) at SP03 deploy, and again at SP04 deploy if not deployed back to back.
- Failure rule: a failed part/batch fails the session/cell; re-run whole run.
- No new prod-visible scope: MITI-only product; `miti-parts`/`miti-jev` are eval-only.

## Seams and conflicts between PRDs

1. Lane cap: 02 sets `MAX_LANES=3` and default "top 3 by `count_error`" on every tab; 03 allows 4 runs; 04 Global view has no 3-cap. Resolution (03 O1): raise `MAX_LANES` to 4 in 03.
2. 02 default top-3 now also applies to Overview/More analysis (was all combos); 03 changes picker keys to run ids and the default to "all selected runs". 03 supersedes 02's default.
3. 02 adds `GET /compare/lines` and `GET /reports` keyed by a single run; 03 renames all to `/v1/compare/*?runs=` (no aliases). 02 tests, fixtures (`report-*.json`) and snapshots get regenerated again by 03.
4. 02 picks the report file from `combo.engine` per run; 03 makes engine per-run; 05c/05d add ids to `evaluations:` in the same file.
5. 03's `engine_identity()` body (package version + `direct_url.json` sha) is replaced by 04 (`engine_version()` int). Both carry the same `vcs_info` risk (03 O2 / 04 O1); 03 has an `ENGINE_GIT_SHA` fallback, 04 does not (smoke assertion instead). Align at 04 coding.
6. 03 renames `engine_git_sha` -> `eval_git_sha` and `engine_versions` -> `protocol_version`; 04 stores `engine_version` as int where 03 stores the package version string. Runs between 03 and 04 deploys hold string versions: purge again at 04 unless back to back.
7. 04 R8 prints "reason withheld" for any empty rationale; 05c R9 assumes nothing is printed for `miti-parts` (no rationale); 05d adds `EVALUATIONS_WITHOUT_REASONS = (miti-parts, miti-jev)` which overrides both. Between 05c and 05d, `miti-parts` shows "reason withheld". Consider moving the constant into 05c.
8. 05d adds `classifier` block to the PRODUCT report schema and `report.d.ts` (eval-only field in a product contract); requires fixture regen (`"classifier": null`) of the 01 fixture list and `check:api`.
9. 05d `kind` rule changes 05b's `model_kind: any` rows to `chat`; 05b's "planned row fails load" test is replaced by 05c; 05d's load rule (classifier pipeline has no `llm.*`) interacts with 05b "exactly one coder" rule (`jev.rate_globals` named to avoid a second `code.*`).
10. 05c changes `batch` syntax (bare `25`/`all` removed) in `miti` and `oneshot-split` pipelines (YAML only, request hashes must not move); 05b's `segment-volley.md` is deliberately 0 bytes to keep goldens.
11. 05a metric uses pre-split volleys (not engine's final split volleys): slot scores differ slightly from a coder's own counts (05a O3). 05a is placed before 05c/05d so they can compare on slots.
12. W5 pair is not repo-disjoint: 05c's eval PR and 06b both edit eval `pyproject.toml` + `uv.lock` (pin), `constants.py` (EVALUATION_IDS vs removed `MAX_CHANGE_GOAL_CHARS`) and backend tests. Later merger rebases; consider ordering 06b first.
13. 06b docs (eval-site, backend-api, route-coverage test) are written in W5, before `miti-parts`/`miti-jev` ship (W5/W6): 05c/05d eval PRs must update the eval docs/route table (06b adds a test asserting every route appears in `backend-api.md`).
14. 06b seeds tests through SP03's `create_run`/tick/worker shape, so it must come after 03 and after any run-model churn (04 adds fields; 05d adds kind check in `create_run`).
15. Engine CHANGELOG + pyproject minor are touched by 05b, 06a, 05c, 05d: guaranteed textual merge conflicts; rebase takes the next N. 06a's `MAX_CHANGE_GOAL_CHARS` entry is the only one with no behaviour change.
16. 06a and 00 both apply Terraform to staging + prod (00 first); 06a removal of `deployer_staging` must follow the resolver cutover (06a R4 ordering). 06a `SESSION_CAP_DAY` rename and 06b `EVAL_*` rename touch different repos but deploy independently.
17. 01 puts a copy of `core-rules.md` in eval (tiny docs commit to eval main) while 02 runs in parallel in W2/W1; 06b only verifies it. 04 pin bump is the first time eval consumes 01's changelog.
18. 05d changes `NewRun.tsx`, `catalog.py`, `runs/create.py` (SP03-owned) and `GlobalView`/`LaneTable` (SP04-owned) for the kind check and no-reason branch: modifications of earlier SPs' files, fine by order.

## Open questions (consolidated)

36 [OPEN] items. Default in each is the PRD's stated default.

SP00
- SP00 O1: Is the failing mobile web-e2e test a flake? — rerun; if it fails twice, bisect and treat as regression first.
- SP00 O2: Staging `(default)` Firestore existence and live state drift. — read state first; if `(default)` missing, apply staging immediately before any further deploy.
- SP00 O3: Nightly Firefox/WebKit failures 11-27, 11-29. — read logs in R5; fix if cheap, else record as known and DEFERRED.
- SP00 O4: Agent GCP access (ADC present, `gcloud`/state-bucket access untested). — test with `tf.sh staging init` and `plan`; escalate per Manual step 2.

SP01
- SP01 O1: Does api/web validate stored `report` against the strict (`additionalProperties:false`) schema on read? Old reports hold removed keys. — builder greps api; if validated, ignore unknown keys on read only (`extra="ignore"`), no compat shim.

SP02
- SP02 O1: "Overview ranks on exact match" ambiguous. — sort stays `count_error`; ±1 column replaced by `globals_exact`; confirm with owner if another key was meant.
- SP02 O2: Default top-3 selection now applies to Overview/More analysis too. — accept; SP03 caps at 4 runs.
- SP02 O3: Cap on "All" sessions payload. — none beyond existing read limits (`max_runs`/`max_attempts`).
- SP02 O4: Legend wording (protocol has no "Q"-style abbreviations). — uppercase id + label.

SP03
- SP03 O1: Line-view lane cap 3 (SP02) vs 4 runs allowed. — raise `MAX_LANES` to 4 in SP03.
- SP03 O2: `direct_url.json` may lack `vcs_info` under the eval Docker build. — verify at coding; fall back to pinned sha from `uv.lock` into env `ENGINE_GIT_SHA`; SP04 can supersede.
- SP03 O3: Running runs in compare. — not selectable; partial/cancelled selectable.

SP04
- SP04 O1: `direct_url.json` `vcs_info` in the uv `--no-editable` Docker install. — deploy smoke assertion; add `ENGINE_GIT_SHA` build-arg fallback only if smoke fails.
- SP04 O2: Size of Global "All" payload. — no cap, one request, collapsed render; revisit with real data.
- SP04 O3: Pin target (onolys main may already hold later engine versions). — bump to main tip at coding time; fix eval fixtures only if tests break.
- SP04 O4: Repeats >1 in Global/line reasons. — show every repeat, labelled; no averaging of reasons.

SP05a
- SP05a O1: `build_volleys` not in engine public API; `RoleTurn`/`TranscriptTurn` built from `TurnView`. — import from `onolys_engine.steps.segment` / `.state` behind one eval wrapper + pinning test; ask SP05b to export only if it already touches `segment.py`.
- SP05a O2: Pipeline params access (`Engine.load("miti").pipeline.raw`) not exercised in eval. — read once at import time; verify shape at coding.
- SP05a O3: Coarser volleys (no reflection split) make slot scores differ slightly from a coder's own counts. — accept, document in section caption.

SP05b
- SP05b O1: Abbreviation list scope and sentence-final "etc." / initials. — small list in R1, "etc." as sentence end; extend from golden spot checks in SP05c.
- SP05b O2: Parts for clinician turns outside any volley. — none exist; only volley turns are split.

SP05c
- SP05c O1: Part replies carry no rationale, so Deep dive reasons and tips have less to cite. — ship `{id, code}`; add optional `reason` in a later engine version if tips suffer.
- SP05c O2: `{parts: 1}` never exercised by a shipped evaluation. — unit tests only; owner edits YAML when wanted.
- SP05c O3: Part order vs `context_turns` when `{parts: 1}`. — accept (earlier parts of a long turn are read-only text).

SP05d
- SP05d O1: Router/`num_retries` behaviour of `adecisions` unverified. — call module-level `litellm.adecisions` directly; use Router only if a stub-transport test proves aliasing works.
- SP05d O2: TypeSafe rate limits and real latency. — 25 per cell, 2 cells; lower `max_concurrency` after first staging run if 429s.
- SP05d O3: `classifier` changes the product report schema and web types for an eval-only field. — accept (regen + `check:api`); alternative is a second blob in eval.
- SP05d O4: Representative-run only when `n_runs>1`. — `miti-jev` pins `n_runs: 1`; larger values ignored for the block.
- SP05d O5: Jev prompt wording is a first draft; accuracy unknown. — ship, read numbers, edit wording with a changelog bump.

SP06a
- SP06a O1: Voice files (~550 / ~970 lines) exceed the "~300 lines" rule. — follow owner's "merge to 2", note in PR; 3 modules if reviewer objects.
- SP06a O2: Does Identity Platform accept `CUSTOM_SMTP` via the same `notification.sendEmail` PATCH path as `identity-config.py`? — implement per Identity Toolkit schema, verify on staging first; fallback is one-time Firebase console setup (owner) with `check()` as guard.
- SP06a O3: Staging Firebase sender state unknown. — read-only check, then align to custom SMTP (needs staging Resend key seeded).

SP06b
- SP06b O1: Seeding fidelity: scripted engine returns minimal fixture reports, not schema-valid ones. — scripted engine exposes `output_schema()` = fixture subset model; else relax only the test double.
- SP06b O2: Tick count to reach `partial`/`running` scenarios with real queue stubs. — drive tick N times then stop the consumer; any unreachable scenario stays hand-written and is listed in the README.
- SP06b O3: Pin target. — 06a merge sha or main tip at coding time.
- SP06b O4: Rename `config/staging/` -> `config/eval/`? — no; if wanted, two PRs (image carries both dirs + env pointing at new, then delete old).

## Owner-only manual steps (consolidated)

| When | Step | PRD |
|---|---|---|
| W1/W2 | Approve the `production` environment deployment in `deploy-prod` (required reviewer); repeat for any later prod deploy that carries product changes (01, 06a) | 00, 01, 06a |
| W1 | Only if agent ADC cannot read/apply in `onolys` / `onolys-staging`: provide credentials or run `terraform apply` per `infra/README.md` | 00 |
| W1 | 08 visual screenshot glance (light/dark artifacts from the green `web-e2e` run) | 00 |
| W1 | Confirm ranking key if "exact match" meant something other than `count_error` sort | 02 O1 |
| W4 | Resend: verify sender domain (`onolys.com`, SPF/DKIM DNS) and create a sending-only API key | 06a |
| W4 | Seed `resend-api-key-prod` in Secret Manager (`seed-secrets.py --env prod --map RESEND_API_KEY=resend-api-key`, key via env); only the key itself is owner's if ADC can seed | 06a |
| W4 | Click-approve `production` on the verification `deploy-prod` run; confirm a real inbox receives reset + verification + change-email from the custom sender | 06a |
| W4 | If `CUSTOM_SMTP` PATCH is unsupported: one-time Firebase console sender setup | 06a O2 |
| W5 | Owner-visible click-through after deploy: one `miti-parts` run on a staged session completes | 05c |
| W5 | Optional: decide `config/staging/` rename | 06b O4 |
| W6 | Create TypeSafe account/API key; put it in Secret Manager as `typesafe-api-key` (eval staging/prod); agent wires map + Terraform plan/apply | 05d |
| W6 | Owner click-through on staging: one `miti-jev` session run completes, usage shows `typesafe/jev-1.14.0` | 05d |

No owner action: 03 (agent purges old data at deploy, staging then prod), 04, 05a, 05b, 06b (agent runs `gh variable` set/delete and Terraform plan/apply). GitHub var renames (06a `<ENV>_WIF_PROVIDER`/`<ENV>_DEPLOYER_SA`, resolver vars; 06b drop `EVAL_`) are agent-run with `gh variable`.
