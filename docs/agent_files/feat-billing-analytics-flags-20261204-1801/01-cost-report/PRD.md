---
status: draft
summary: Read-only uv script giving layered real cost numbers (billing export + Anthropic/OpenAI cost APIs + Firestore usage) for prod, staging and eval, to set a per-user monthly price
date: 2026-12-04
---
# PRD: Cost report script (SP01)

Repo/branch: onolys, `feat/billing-analytics-flags` · Depends on: none (Phase 1) · Owns: `scripts/cost_report/**` (script, modules, `config.toml`, `categories.toml`, `design.toml`, README, `tests/`), `docs/onolys/reference/cost-report.md`, one row each in `scripts/README.md`, `docs/README.md`, `docs/onolys/reference/README.md`, a secrets note in `docs/onolys/reference/infra.md`; CI wiring: `.github/path-filters.yml` (`prod` flag), `scripts/ci/tests/path_filters_cases.json`, one step in `prod-guards` of `.github/workflows/prod-ci.yml`.

## TL;DR
One command, `uv run scripts/cost_report/cost_report.py --env prod --since 30d`, prints seven stacked layers: usage counts, raw bill by provider/service, unit costs, per-session average (per completed and per attempted session), per-active-user average (window and monthly), fixed infra, design estimate vs measured plus scenario table. Real $ come from GCP billing export (BigQuery) and the Anthropic/OpenAI admin cost APIs. Firestore only splits those $ across sessions. Output is averages only, with an optional CSV. Failed runs stay in every total and get their own line (count + $). Interviews have their own count, minutes and $ in every layer. It is a local, read-only terminal script only: no UI, web page, dashboard or service. The script never writes anywhere, and its pure logic is stdlib-only so CI tests run offline in seconds.

## Problem
The owner will price Onolys per user per month and has no measured cost. Firestore `run_info.usage.cost_usd` is an estimate (LiteLLM price map; `prices.yaml` says "no cache surcharge" [verified: `onolys/infra/prices.yaml` header]). It excludes STT, Gemini Live and all infra. Prod data is thin (few sessions), so numbers must be traceable: every aggregate is shown before anything derived from it.

## Goals / Non-Goals
| Goals | Non-goals |
|---|---|
| Real $ per session, per active user, per month, for prod, staging, eval | Any UI (web page, dashboard, API endpoint, scheduled job): local read-only terminal script only; monthly caps, budget alerts, Google Sheet |
| Layers in fixed order; each layer visible before its dependents | Per-specific-user rows anywhere (terminal or CSV) |
| Reconcile: attributed $ always sums to the billed $ | Firestore-only estimate mode (owner: billing export assumed on) |
| Offline unit tests, no live calls in CI | Writing to any cloud resource; Terraform for the admin secrets |
| Scenario calculator incl. worst case at daily caps | Prices for Jev; per-model split inside one run |

## Requirements
**CLI.** `--env prod|staging|eval|all` (default `prod`); one window: `--since 24h|7d|30d`, `--day YYYY-MM-DD`, `--month YYYY-MM` (default `--since 30d`); `--csv PATH`; `--scenario users=50,sessions=20,interviews=10,margin=70` (repeatable; optional `audio_min=`, `interview_min=`; `interviews` is a separate input with its own minutes and $, counted inside `sessions` because an interview creates a session, so `interviews <= sessions`, else error); `--net` (use cost net of credits); `--doctor` (checks each source, lists Anthropic workspaces and OpenAI projects so the owner can fill the config; computes nothing).
**Windows.** UTC only. Billing is daily at the provider APIs, so the window snaps to whole completed UTC days: `Nh` rounds up to whole days (`24h` = yesterday); end = 00:00 UTC today (month-to-date for the current month). The window is then clamped to billing-export coverage (first and last full day with rows) and the effective window and any clamp are printed first.
**Layers (prod, staging: 1-7; eval: 1-3 plus eval view).**
1. Usage counts: users (total signed up, active in window), sessions (started, completed, failed), failed runs (count), runs, interviews (own count: linked, orphan; counted inside sessions), audio minutes, interview minutes, LLM calls and tokens by provider/model (provider usage APIs; Firestore totals alongside with a coverage ratio).
2. Raw bill by provider and service: quantity, unit, gross $, credits, net $ (Speech-to-Text: 412 min, $6.59). Voice (interview) $ is its own line with interview minutes. Tax, adjustments and rounding rows are listed apart. Unmapped SKUs show as `other`.
3. Unit costs: $/audio minute, $/interview minute, effective $/1M tokens, $/run, $/interview.
4. Per-session average, every row shown two ways: per completed session (total cost / completed sessions, the true cost of a useful session) and per attempted session (total cost / started sessions); variable only, then plus fixed. Rows: all sessions, upload sessions, interview sessions (own count, minutes, $), a failed-runs line (count and $; failed runs stay in every total), plus one line for orphan-interview $ that is loaded onto the total.
5. Per-active-user average: window and monthly-normalized, variable then plus fixed; interviews per user (count, minutes, $) on their own line.
6. Fixed/base infra: each service and its $; interview line (count, minutes, variable $) repeated for reference, fixed $ is not split by session type.
7. Design estimate beside measured; scenario table (cost, price at margin, worst case at `SESSION_CAP_DAY` x `AI_CAP_DAY`), interviews as a separate scenario input with own minutes and $.
**Eval view** (from eval Firestore): $ per eval run, per model, average per transcript; raw totals first; Firestore estimate shown beside the billed total with a ratio (no scaling).
**Privacy.** Firestore reads use field selection, so transcripts, titles, goals and report text are never fetched. uids are used in memory only (distinct counts) and never printed or exported. When active users < 5 print "n=N: averages are near-individual, do not share".
**Read-only.** No write calls, no DML SQL; a static test enforces it.
**Warnings.** Print a warning when uncategorized (`other`) $ exceeds 2% of cost; when provider $ and the Firestore estimate differ by more than 10x. Initial `categories.toml` mapping ships with the script and is refined later from real export rows (Manual step 5).
**Degradation.** Missing admin key: that provider is skipped with a printed note (its $ absent from layers 2-7, flagged). Empty or missing billing table: print notice, still print layer 1, skip 2-7 for that env, exit code 3.

## Architecture
Standalone PEP 723 script (`requires-python >=3.12`; deps `google-cloud-bigquery`, `google-cloud-firestore`, `google-cloud-secret-manager`, `httpx`), same pattern as `onolys/infra/scripts/seed-secrets.py`. Not a workspace member, imports nothing from `onolys/` or `eval/` (import-direction guard stays green).

```
cost_report.py   thin entry: args -> run
windows.py       parse/snap/clamp UTC windows
sources/         billing.py (BigQuery), providers.py (Anthropic+OpenAI, one paged-GET helper),
                 usage.py (Firestore prod/staging), eval_usage.py (eval Firestore)   # thin I/O, plain dicts out
categories.py    service/SKU -> category via categories.toml (ordered regex, first match)
attribution.py   share-weights, scaling, conservation
layers.py        build layers 1-7 as plain data
scenario.py      design estimate + scenario math
render.py        text tables + long-format CSV
```
Heavy imports happen inside `sources/*` functions only. `layers.run(sources, cfg, window)` takes injected source callables, so tests feed fixtures and never import Google or httpx.

**Data flow** per env: resolve window -> billing rows (BigQuery, `project.id` = env project, dataset per env, table discovered by `gcp_billing_export_v1_*`) -> categories -> provider $ (Anthropic/OpenAI, grouped by workspace/project, mapped to env by `config.toml`; unmapped shown as `unassigned`) -> Firestore usage records -> attribution -> layers -> render.

**Categories.** `llm` (Anthropic + OpenAI APIs + Vertex/Gemini API text SKUs), `stt` (Speech-to-Text), `voice` (Vertex Gemini Live/audio SKUs), then fixed: `compute` (Cloud Run), `storage`, `database` (Firestore), `logging`, `other`. Variable = llm + stt + voice. Fixed = all other billed $.

**Attribution (variable).**
| Pool | Weight per unit | Unit lands on |
|---|---|---|
| LLM $ (billed, all providers) | run `usage.cost_usd`; if unpriced, `input + 5*output` tokens scaled to priced runs | the run's session |
| STT $ | `recordings.duration_ms` of sessions whose transcribe step started in window | session |
| Voice $ | `interviews.duration_s` for interviews created in window | the interview's `session_id`; none = orphan |
Each pool is scaled so attributed = billed (scale factor printed in layer 3). Failed and retried runs keep their `run_info.usage` [verified: `pipeline/run.py:226` writes `usage` from the failure cause], so their cost stays in every total, is shown on its own line (count + $), and is amortized over completed sessions for the per-completed-session average (report published: `latest_report_version` set); the per-attempted-session average divides the same total by started sessions. An interview and the session it creates are one session (joined on `session_id`, counted once in sessions); interviews also keep their own count, minutes and $. Deleted sessions vanish from Firestore, so their billed $ is also amortized; layer 1 compares run counts with `usage/{uid}_{date}` counters to show the gap.
**Active user** = uid with >=1 session or interview created in window. **Fixed per user** = fixed $ / active users; monthly = window per-user x (365.25/12)/window_days, and fixed also shown as an absolute $/month.
**Firestore reads (no new indexes):** `sessions` where `updated_at >= start` (single-field), then per-session `runs` and `recordings` subcollections, filtered in memory; `interviews` by `created_at`; `users` by count aggregation. Eval: `eval_cells` (`usage`, `usage_cost_usd`, `route_snapshot`, `eval_run_id`, `ended`) and `eval_runs` [verified: `eval_cells.py:67-71`, `constants.py`].

**Config (one source each, rule 19).** `config.toml`: per env GCP project, billing dataset, Anthropic workspace ids, OpenAI project ids, admin-key secret ids. `categories.toml`: SKU rules. `design.toml`: design assumptions (20 min audio, ~40k in/~4k out tokens per run, 10 min interview) and fallback list prices, each with source and date, printed with the estimate. Caps come from `onolys_api` config defaults (10 / 5): a test reads `utils/config.py` with `ast` and fails if `design.toml` drifts.

**Credentials.** ADC for BigQuery, Firestore, Secret Manager. Admin keys: env `ANTHROPIC_ADMIN_API_KEY` / `OPENAI_ADMIN_API_KEY`, else Secret Manager `anthropic-admin-api-key` / `openai-admin-api-key` in project `onolys`.

**Tests (`scripts/cost_report/tests/`, stdlib `unittest`, rule 3 of infra-rules).** Windows (month edges, clamp to billing start/end, `24h`/`36h`); category mapping (every fixture row maps once, totals conserved, unmapped -> `other`); attribution (sums equal billed, zero usage, unpriced runs, failed runs (own line, both denominators), interview+session counted once, interview own count/minutes/$ per layer, orphan interview, STT with no recordings); layer math; scenario and worst case (interviews a separate input, `interviews > sessions` rejected); CSV has no uid and one row per label; provider JSON parsing from recorded sample bodies; missing key and empty-table paths; read-only static guard; config drift (caps, env projects vs `onolys/infra/*/terraform.tfvars`). CI: `python3 -m unittest discover -s scripts/cost_report/tests` in `prod-guards` (no `uv sync`, well under 5 min, infra-rules 1). Live sources are checked manually via `--doctor`.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Layout | Entry + stdlib modules under `scripts/cost_report/`, heavy imports inside `sources/` | Single file | Tests import pure logic without cloud deps; `jscpd` covers `scripts/` so one shared HTTP helper |
| 2 | Source injection | Fixtures at the adapter boundary (plain dicts) | Firestore emulator, fake SDK classes | Rules 9/17 forbid fake SDKs; emulator job is heavy for a script; adapters stay thin |
| 3 | Window | Whole completed UTC days, clamped to billing coverage | Hour windows | Provider cost APIs are daily; avoids partial-day skew between sources and avoids deflated per-session numbers |
| 4 | Month boundary | `usage_start_time` in UTC | `invoice.month` | `invoice.month` is US Pacific; would not match Firestore/Anthropic UTC |
| 5 | $ basis | Gross cost headline; credits and net shown; `--net` flips | Net only | Credits and free tier vanish at scale; owner prices on steady-state cost |
| 6 | Per-session denominator | Both shown: per completed session (headline; total / completed = true cost of a useful session) and per attempted (started) session; failed runs stay in all totals and on their own line (count + $); retries, orphan interviews loaded on the total | Completed only; attempted only | Price must cover the cost of failures; both views expose the failure overhead (owner, 2026-12-04) |
| 7 | LLM scale factor | One factor per env over all providers | Per provider/model | `run_info.usage` is a per-run total, not per model |
| 8 | Eval | Estimate beside bill, ratio, no scaling | Scale like prod | Eval LLM calls are the product; Firestore view is the point |
| 9 | Extra dependency | `google-cloud-secret-manager` | `gcloud` subprocess | Same as `seed-secrets.py`; brief listed only three deps |
| 10 | Admin secrets | Manually created, no Terraform | Terraform shells | Only the script reads them; not wired to Cloud Run |
| 11 | Docs | `docs/onolys/reference/cost-report.md` (method, flags, config); README is usage only | Docs in README | docs-rules 5, 7, 9, 10 |
| 12 | Interviews | Own count, minutes and $ in every layer; `--scenario` takes interviews as a separate input, counted inside sessions (an interview creates a session), `interviews <= sessions` | Interviews folded into sessions only; interviews additive to sessions | Owner (2026-12-04): voice cost is a distinct driver, but an interview is a session |
| 13 | Interface | Local read-only terminal script only; no UI, web page, dashboard, API endpoint or job | Dashboard / web view | Owner (2026-12-04) |

## Manual steps (owner)
1. Create Anthropic Admin key (and OpenAI admin key if used); store as `anthropic-admin-api-key`, `openai-admin-api-key` in project `onolys`.
2. Grant own account: BigQuery Data Viewer + Job User on the three billing datasets' projects, Firestore viewer on all three, Secret Manager accessor on the two secrets.
3. After export tables appear (about a day), run `--doctor`; copy workspace/project ids into `config.toml`.
4. Confirm export type is Standard usage cost (table `gcp_billing_export_v1_<ID>`).
5. After running a few sessions and interviews, share real export rows (Speech-to-Text, Vertex Gemini Live, Gemini API SKUs) so `categories.toml` can be refined; until then the initial mapping ships and the script warns when uncategorized > 2%.

## Risks / Open Questions
- [RESOLVED: verified 2026-12-04 — each project is on its own billing account (onolys 01C837-…, onolys-staging 011842-…, onolys-eval 01A20B-…), so each owner-created dataset receives its own export; keep table discovery per dataset + project.id filter + --billing-dataset override] One billing account has one standard export. If all three projects share an account, only one dataset fills, and rows carry every project. Plan: discover the table per dataset and always filter `project.id`; add `--billing-dataset` override. Confirm account layout when tables appear.
- [DEFERRED: fill from real export rows after owner runs a few sessions and interviews; ship initial mapping + warn when uncategorized > 2%] Real service and SKU descriptions for Speech-to-Text, Vertex Gemini Live (audio tokens) and Gemini API are unseen; fill `categories.toml` from the first export rows. Warn when `other` > 2% of cost.
- [RESOLVED: verify against docs during implementation; warn when provider $ and Firestore estimate differ > 10x (owner)] Verify against docs at implementation: Anthropic `cost_report` / `usage_report/messages` shapes, amount units (cents vs USD), `group_by` workspace, daily-only buckets; OpenAI `organization/costs` `group_by` project. Guard: warn when provider $ and Firestore estimate differ by >10x.
- [RESOLVED: implementer decides from billing data and code; default weight by audio duration (owner)] Whether Chirp 3 bills retried transcription twice; default weight is duration only (retry cost amortized).
- [RESOLVED: interviews are a separate `--scenario` input and counted inside sessions (an interview creates a session); `interviews <= sessions` enforced (owner)] `interviews` <= `sessions` in `--scenario`.
- [RESOLVED: default database; verify in eval/infra (owner)] Eval Firestore database id (default assumed); verify in `eval/infra`.
- [RESOLVED: Gemini Live and STT are real billed $, split by duration, per brief] ; [RESOLVED: no per-user rows; averages only]
- [DEFERRED] Splitting semi-variable infra (storage, logging, Cloud Run request CPU) from truly fixed; v1 divides all non-LLM/STT/voice $ by active users, overstating per-user cost at low volume.
- Risk: windows under 28 days overstate monthly per-user cost (weekly actives are heavier users); print a caution. Billing starts at enable date, so the first month is partial (handled by clamp). Few prod sessions give noisy averages, hence design estimate alongside. `invoice` and console may differ at Pacific day boundaries (note printed).
- Risk: no ruff/lint job covers `scripts/`; [DEFERRED].

## Acceptance Criteria
- `uv run scripts/cost_report/cost_report.py --env all --month 2026-12` prints, per env, layers in the specified order; each aggregate precedes the figures built on it.
- Sum of attributed LLM, STT and voice $ equals the billed variable $ to the cent (test and printed reconciliation line).
- No uid, email, session id or free text in terminal or CSV output; static test passes; script and tests contain no write calls.
- Missing admin key, empty billing table, unmapped workspace and unmapped SKUs each produce an explicit printed note; empty billing exits 3.
- Scenario `users=50,sessions=20,interviews=10,margin=70` prints cost, price at margin and worst-case-at-caps rows, with design estimate beside measured.
- `python3 -m unittest discover -s scripts/cost_report/tests` passes offline; `prod-guards` runs it; the path-filter case table covers `scripts/cost_report/**`.
- Failed runs are included in every total and printed on their own line (count + $); the per-session average prints per completed session and per attempted session.
- Interviews show own count, minutes and $ in every layer; `--scenario` takes `interviews=` separately and rejects `interviews > sessions`.
- Local read-only terminal script only: no UI, web page, dashboard or service added.
- Docs page, README, indexes and `infra.md` note updated; docs link check passes.
