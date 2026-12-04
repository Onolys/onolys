"""BigQuery billing-export adapter (read-only). Plain dicts out; google imports inside functions.

Table: `gcp_billing_export_v1_*` in the env's dataset (standard usage cost export), rows filtered by
`project.id`. Days are `usage_start_time` in UTC (not `invoice.month`, which is US Pacific).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

TABLE_PREFIX = "gcp_billing_export_v1_"

_DAY = "DATE(usage_start_time, 'UTC')"

ROWS_SQL = f"""
SELECT {_DAY} AS day,
       service.description AS service,
       sku.description AS sku,
       cost_type,
       usage.pricing_unit AS unit,
       SUM(usage.amount_in_pricing_units) AS quantity,
       SUM(cost) AS cost,
       SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) AS c), 0)) AS credits
FROM `{{table}}`
WHERE project.id = @project
  AND {_DAY} >= @start AND {_DAY} < @end
GROUP BY day, service, sku, cost_type, unit
"""

COVERAGE_SQL = """
SELECT MIN(usage_start_time) AS first_ts, MAX(usage_end_time) AS last_ts
FROM `{table}`
WHERE project.id = @project
"""


def pick_table(table_ids: list[str]) -> str | None:
    """The export table among a dataset's tables (lexically last when several), else None."""
    names = sorted(t for t in table_ids if t.startswith(TABLE_PREFIX))
    return names[-1] if names else None


def coverage_from(first_ts: datetime | None, last_ts: datetime | None) -> dict:
    """First/last FULL UTC days with data: a partial first or last day is excluded."""
    if first_ts is None or last_ts is None:
        return {"first_full_day": None, "last_full_day": None}
    first_ts, last_ts = first_ts.astimezone(timezone.utc), last_ts.astimezone(timezone.utc)
    first = first_ts.date()
    if first_ts != datetime(first.year, first.month, first.day, tzinfo=timezone.utc):
        first += timedelta(days=1)
    last = last_ts.date() - timedelta(days=1)  # the day holding the final timestamp is partial or just closed
    if last < first:
        return {"first_full_day": None, "last_full_day": None}
    return {"first_full_day": first, "last_full_day": last}


def fetch_billing(project: str, dataset: str, start: date, end: date, client=None) -> dict:
    """Billing rows for [start, end) plus coverage.

    Returns {"status": "ok"|"no_table"|"empty", "table": str|None, "rows": [{day, service, sku,
    cost_type, unit, quantity, cost, credits}], "coverage": {first_full_day, last_full_day}}.
    """
    from google.cloud import bigquery

    client = client or bigquery.Client(project=project)
    table_id = pick_table([t.table_id for t in client.list_tables(f"{project}.{dataset}")])
    if table_id is None:
        return {"status": "no_table", "table": None, "rows": [], "coverage": coverage_from(None, None)}
    table = f"{project}.{dataset}.{table_id}"
    scalar = bigquery.ScalarQueryParameter
    cov = list(client.query(COVERAGE_SQL.format(table=table), job_config=bigquery.QueryJobConfig(
        query_parameters=[scalar("project", "STRING", project)])).result())[0]
    coverage = coverage_from(cov["first_ts"], cov["last_ts"])
    config = bigquery.QueryJobConfig(query_parameters=[
        scalar("project", "STRING", project), scalar("start", "DATE", start), scalar("end", "DATE", end)])
    rows = [{"day": r["day"].isoformat(), "service": r["service"], "sku": r["sku"],
             "cost_type": r["cost_type"], "unit": r["unit"], "quantity": float(r["quantity"] or 0),
             "cost": float(r["cost"] or 0), "credits": float(r["credits"] or 0)}
            for r in client.query(ROWS_SQL.format(table=table), job_config=config).result()]
    return {"status": "ok" if cov["first_ts"] else "empty", "table": table_id, "rows": rows, "coverage": coverage}
