# Cost report

**Audience:** maintainers and coding agents.

The cost report is a read-only script that turns the real Google Cloud bill, the Anthropic and OpenAI admin APIs and Firestore counts into seven layers of numbers: from raw usage to dollars per session, per active user and per month. It writes nothing to any system.

Example:

```bash
uv run scripts/cost_report/cost_report.py --env prod --since 30d
uv run scripts/cost_report/cost_report.py --env all --month 2026-11 --csv out.csv --scenario users=50,sessions=20,interviews=10,margin=70
```

Run it with `uv`, not plain `python3`: the script lists its own dependencies (BigQuery, Firestore, Secret Manager, httpx) and `uv` installs them. The script imports nothing from `onolys/` or `eval/`. [Script](../../../scripts/cost_report/cost_report.py) · [Usage README](../../../scripts/cost_report/README.md)

## Flags

| Flag | Meaning |
| --- | --- |
| `--env prod\|staging\|eval\|all` | Environment to report. Default `prod`. `all` runs prod, staging and eval one after another. |
| `--since 24h\|7d\|30d` | Last N completed days. Hours round up to whole days (`36h` is 2 days). Default `30d`. |
| `--day YYYY-MM-DD` | One completed UTC day. |
| `--month YYYY-MM` | One calendar month. The current month is month-to-date. |
| `--csv PATH` | Also write the results as long-format CSV (`env,layer,label,metric,value,unit`). |
| `--scenario K=V,...` | Layer 7 what-if row. Repeat the flag for more rows. See [Scenarios](#scenarios). |
| `--net` | Headline cost net of credits instead of gross. |
| `--doctor` | Check each source and list provider workspace and project ids. Computes no report. |
| `--billing-dataset DATASET` | Use this BigQuery dataset for every selected environment instead of the one in `config.toml`. |

`--since`, `--day` and `--month` are mutually exclusive. [Argument parser](../../../scripts/cost_report/cost_report.py) · [Window rules](../../../scripts/cost_report/windows.py)

## Windows

All windows are whole UTC days, from the first day up to but not including today. A partial day is never reported. The Google Cloud console and invoices use US Pacific time, so a daily figure can differ at the edges; every report prints a note saying so.

The billing export has its own first and last full day. The script clamps the window to that range and prints one note per clamp. If nothing overlaps, the report treats billing as empty (see [Exit codes](#degradation-and-exit-codes)).

## Layers

| Layer | Name | What it holds |
| --- | --- | --- |
| 1 | Usage | Users, sessions started, completed and failed, runs, interviews, audio and interview minutes, tokens by provider and model. Also a counter check: `counter_runs` and `counter_interviews` (sum of the `runs` and `interviews` fields of the `usage/{uid}_{date}` day counters for the window days) against `run_units` and `interview_units` (the same quantity rebuilt from the docs still in Firestore). `runs_missing` and `interviews_missing` are the differences, usage whose docs are gone (mostly deleted sessions). See [Counter check](#counter-check). |
| 2 | Raw bill | Billing rows by service with gross, credits and net, grouped into categories. Tax, adjustments and rounding errors are listed apart. |
| 3 | Unit costs | Dollars per audio minute, interview minute, million tokens, run and interview. |
| 4 | Per session | Averages per completed and per attempted session, variable cost alone and with a share of fixed cost. |
| 5 | Per active user | Window and monthly-normalized averages per active user. |
| 6 | Fixed infrastructure | Fixed services (compute, storage, database, logging, other). |
| 7 | Design estimate and scenarios | Design assumptions beside measured unit costs, plus one row per `--scenario`. Prod and staging only. |

The `eval` environment gets layers 1 to 3 and an eval view instead: Firestore's cost estimate for eval cells beside the billed LLM cost, per run, per model and per transcript. [Layer code](../../../scripts/cost_report/layers.py)

Billing categories come from [`categories.toml`](../../../scripts/cost_report/categories.toml): ordered regex rules on the export's service and SKU names, first match wins, unmatched rows are `other`. Variable categories are `llm`, `stt` and `voice`. Fixed categories are `compute`, `storage`, `database`, `logging` and `other`. The report warns when `other` is more than 2% of cost and names the unmapped SKUs. [Category code](../../../scripts/cost_report/categories.py)

## Counter check

Layer 1 compares each day counter with what the Firestore docs still show, day by day over the window (UTC days), in the same unit.

- Runs: `run_units` is the sum of `units` over runs with `counted` true and `unit_kept` not false, grouped by the run's `cap_date` (the UTC day its slot was reserved; the session's created day when absent). A run with `n_runs` 3 is 3 units. Exempt interview runs (`counted` false) and refunded runs add nothing, as in the counter. Runs are read from every fetched session (updated since the window start), not only sessions created in the window, because a run reserved in the window on an older session counts in the counter too.
- Interviews: `interview_units` is the number of interviews with `reservation_date` in the window that are not `refunded`.
- Gap: `runs_missing = counter_runs - run_units` and `interviews_missing = counter_interviews - interview_units`. A positive gap is usage whose docs are gone (deleted sessions or interviews). It is an approximation: it assumes a reservation updates the session's `updated_at`, and a day counter edited by hand shows up as a gap.

[Code](../../../scripts/cost_report/pipeline.py)

## Attribution

Layer 3 to 5 spread the billed variable dollars onto sessions so the attributed total equals the billed total to the cent.

- LLM dollars go by each run's recorded cost. A run with no price is weighted by input tokens plus 5 times output tokens, scaled to the priced runs.
- Speech-to-text dollars go by recording duration.
- Voice (live interview) dollars go by interview duration.
- Each pool is rounded to whole cents with the largest-remainder method.
- Dollars that cannot land on a listed session (an interview with no session, an unknown session id, or a pool with no weight) go to an orphan bucket that is loaded on the all-sessions total.
- Failed runs stay in every total and also show on their own line.
- Interviews are counted inside sessions, so a session that came from an interview is counted once.
- Fixed cost is shared across started sessions in proportion to how many each group started.
- An active user is a distinct user with a session or an interview created in the window. The script only counts users; no user id is printed.

[Attribution code](../../../scripts/cost_report/attribution.py)

## Scenarios

`--scenario users=50,sessions=20,interviews=10,margin=70` builds one layer 7 row. Keys:

| Key | Meaning |
| --- | --- |
| `users` | Required. Users per month. |
| `sessions` | Required. Sessions per user per month, interviews included. |
| `interviews` | Interviews per user per month. Default 0. Must not exceed `sessions`. |
| `margin` | Target margin in percent, below 100. Price is cost divided by `1 - margin/100`. Omitted means no price. |
| `audio_min` | Minutes per uploaded session. Default from `design.toml`. |
| `interview_min` | Minutes per interview. Default from `design.toml`. |

Numbers must be zero or more, and a key may appear once. A bad scenario is rejected before anything is fetched. Unit costs use the measured value when there is one, else the design estimate (LLM only), else count as 0 and are labelled `unpriced`. Each row also shows a worst case: every day a user hits both daily caps, so `session_cap_day` uploads (audio minutes and a run each) plus `ai_cap_day` interviews (interview minutes and a run each). The caps come from [`design.toml`](../../../scripts/cost_report/design.toml), which must equal the API defaults. [Scenario code](../../../scripts/cost_report/scenario.py)

## Config

| File | What it holds |
| --- | --- |
| [`config.toml`](../../../scripts/cost_report/config.toml) | Per environment: GCP project, billing dataset, Anthropic workspace ids, OpenAI project ids, admin key secret ids, secret project. |
| [`categories.toml`](../../../scripts/cost_report/categories.toml) | Category rules for billing rows. |
| [`design.toml`](../../../scripts/cost_report/design.toml) | Design assumptions, daily caps and fallback list prices, each with a source and date. |

The workspace and project id lists start empty. Run `--doctor`, then copy the ids it prints into `config.toml`. Until then, provider cost that maps to no environment appears as `unassigned` with a note.

## Sources

```mermaid
flowchart LR
    BQ["BigQuery billing export"] --> Layers
    Prov["Anthropic and OpenAI admin APIs"] --> Layers
    FS["Firestore counts"] --> Layers
    Layers["Layers 1 to 7"] --> Out["Terminal text and optional CSV"]
```

Source: [cost_report.py](../../../scripts/cost_report/cost_report.py), [billing adapter](../../../scripts/cost_report/sources/billing.py), [provider adapters](../../../scripts/cost_report/sources/providers.py), [usage adapter](../../../scripts/cost_report/sources/usage.py) and [eval adapter](../../../scripts/cost_report/sources/eval_usage.py).

- **Billing.** The standard `gcp_billing_export_v1_*` table in the environment's dataset, filtered to the environment's project, days in UTC.
- **Providers.** Anthropic `cost_report` and `usage_report/messages` and OpenAI `organization/costs`, daily buckets. Their cost is added to the `llm` category and mapped to environments by the workspace and project ids in `config.toml`.
- **Firestore.** Prod and staging read sessions, runs, recordings, interviews, daily usage counters and user counts with field lists. Eval reads `eval_cells`; the number of eval runs is the count of distinct run ids on those cells.

## Credentials

The script uses your Google application default credentials for BigQuery, Firestore and Secret Manager. Admin keys are read from the environment variable `ANTHROPIC_ADMIN_API_KEY` or `OPENAI_ADMIN_API_KEY` first, else from Secret Manager project `onolys` (`anthropic-admin-api-key`, `openai-admin-api-key`). Both providers' keys are read once and used for all environments. See [Secrets](infra.md#secrets).

## Degradation and exit codes

A missing source never stops the rest of the report. It adds a note or warning.

| Case | Behavior |
| --- | --- |
| Admin key missing or unreadable | That provider is skipped, a note says why (the error class only; a failed provider call is handled the same way), and its dollars are absent from layers 2 to 7. |
| Billing table missing, empty or fetch failed | Layers 2 to 7 are skipped for that environment, layer 1 still prints, and the report notes why. |
| Report warnings | `other` over 2%, provider cost and Firestore estimate more than 10 times apart, fewer than 5 active users, window under 28 days. |

| Exit code | Meaning |
| --- | --- |
| 0 | Success, or `--doctor` finished. |
| 2 | Bad arguments: invalid window, or invalid `--scenario`. |
| 3 | Billing export missing or empty for at least one selected environment. |
| 1 | Another failure in an environment. The class name goes to stderr, and the other environments still print. |

If an environment fails with code 1, a later code 3 does not replace it.

## Privacy

The script only reads. It selects fields explicitly, so transcripts, titles, goals, report text and error text are never fetched. User ids and session ids stay in memory for counting and attribution and are never printed or written to CSV. Output carries counts, dollars and fixed labels such as service, model and category. Errors print the exception class, never the message, so a key cannot leak.

## Limitations

- Billing export lags, so the most recent days may be clamped away.
- Day boundaries are UTC, not US Pacific.
- Only one billing export table is used per dataset (the lexically last).
- Anthropic's cost and usage endpoints are marked legacy by the vendor and may change.
- Averages over fewer than 5 users are near-individual; do not share them.
- Monthly figures from a window shorter than 28 days overstate cost per user.
- Category rules are an initial mapping; refine `categories.toml` from real export rows.

## Tests

```bash
python3 -m unittest discover -s scripts/cost_report/tests
```

The tests are stdlib only and use fixtures, so they need no credentials.
