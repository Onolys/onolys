"""Anthropic + OpenAI admin cost/usage adapters and admin-key lookup. Plain dicts out.

Verified against vendor docs on 2026-12-04:
Anthropic  GET https://api.anthropic.com/v1/organizations/cost_report
  (https://platform.claude.com/docs/en/api/beta/organization/cost_report/retrieve)
  - params: starting_at, ending_at (RFC 3339), bucket_width=1d (only value), group_by[] in
    {description, workspace_id}, limit 1..31 (default 7) buckets, page.
  - response {data:[{starting_at, ending_at, results:[{amount, currency:"USD", workspace_id|null,
    description, model, cost_type, token_type, ...}]}], has_more, next_page}.
  - amount is a DECIMAL STRING IN CENTS ("123.45" USD = $1.23): divide by 100.
  - workspace_id null = the default workspace. Page with page=<next_page> while has_more.
  GET /v1/organizations/usage_report/messages
  (https://platform.claude.com/docs/en/api/beta/organization/usage_report/retrieve_messages)
  - bucket_width 1d|1h|1m, group_by[] incl. workspace_id and model, limit max 31 for 1d.
  - result fields: uncached_input_tokens, cache_creation{ephemeral_5m_input_tokens,
    ephemeral_1h_input_tokens}, cache_read_input_tokens, output_tokens, model, workspace_id.
  - Both are marked "legacy" (replaced by /v1/organizations/analytics/*); still served.
  Admin key goes in header x-api-key with anthropic-version 2023-06-01.
OpenAI  GET https://api.openai.com/v1/organization/costs
  (https://developers.openai.com/api/reference/resources/organization/subresources/audit_logs/subresources/usage)
  - params: start_time (unix s, required), end_time (exclusive), bucket_width=1d only,
    project_ids[], group_by[] in {project_id, line_item, ...}, limit 1..180 (default 7), page.
  - response {object:"page", data:[{object:"bucket", start_time, end_time (unix s),
    results:[{amount:{value:<number USD>, currency:"usd"}, line_item, project_id, ...}]}],
    has_more, next_page}. amount.value is a plain number in USD (not cents).
  Admin key goes in Authorization: Bearer.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from datetime import date, datetime, timezone
from decimal import Decimal

ANTHROPIC_BASE = "https://api.anthropic.com/v1/organizations"
OPENAI_BASE = "https://api.openai.com/v1/organization"
ANTHROPIC_PAGE_LIMIT = 31
OPENAI_PAGE_LIMIT = 180
UNASSIGNED = "unassigned"
DEFAULT_WORKSPACE = "default"
TIMEOUT_S = 30.0

GetJson = Callable[[str, Mapping[str, str], Mapping[str, object]], dict]


def skipped(provider: str, reason: str = "no key") -> dict:
    """Marker returned instead of data when a provider cannot be queried."""
    return {"provider": provider, "status": "skipped", "reason": reason}


def http_get_json(url: str, headers: Mapping[str, str], params: Mapping[str, object]) -> dict:
    """GET a JSON body with httpx (imported here so tests never need it)."""
    import httpx

    resp = httpx.get(url, headers=dict(headers), params=dict(params), timeout=TIMEOUT_S)
    resp.raise_for_status()
    return resp.json()


def paged_get(url: str, headers: Mapping[str, str], params: Mapping[str, object],
              get: GetJson = http_get_json) -> list[dict]:
    """Follow has_more/next_page and return the concatenated `data` buckets (shared by both vendors)."""
    buckets: list[dict] = []
    query = dict(params)
    while True:
        body = get(url, headers, query)
        buckets.extend(body.get("data", []))
        if not body.get("has_more") or not body.get("next_page"):
            return buckets
        query["page"] = body["next_page"]


def _secret_from_manager(project: str, secret_id: str) -> str | None:
    """Read the latest version of a secret (ADC). None only when the secret or version is absent
    (NotFound / FailedPrecondition); any other failure (no ADC, permission, library missing) raises."""
    from google.api_core import exceptions
    from google.cloud import secretmanager

    name = f"projects/{project}/secrets/{secret_id}/versions/latest"
    try:
        client = secretmanager.SecretManagerServiceClient()
        return client.access_secret_version(name=name).payload.data.decode().strip()
    except (exceptions.NotFound, exceptions.FailedPrecondition):
        return None


def lookup_admin_key(env_var: str, secret_id: str, project: str,
                     environ: Mapping[str, str] | None = None,
                     secret_reader: Callable[[str, str], str | None] = _secret_from_manager,
                     ) -> tuple[str | None, str | None]:
    """(key, None) when found; else (None, reason): "no key", or "Secret Manager error: <class>"
    (class name only: never the message or the key)."""
    env = os.environ if environ is None else environ
    if env.get(env_var):
        return env[env_var], None
    try:
        key = secret_reader(project, secret_id)
    except Exception as e:  # noqa: BLE001 - report the class, never the message
        return None, f"Secret Manager error: {type(e).__name__}"
    return (key, None) if key else (None, "no key")


def get_admin_key(env_var: str, secret_id: str, project: str,
                  environ: Mapping[str, str] | None = None,
                  secret_reader: Callable[[str, str], str | None] = _secret_from_manager) -> str | None:
    """Admin key from the environment variable, else Secret Manager; None when neither has it."""
    return lookup_admin_key(env_var, secret_id, project, environ, secret_reader)[0]


def _day(ts: str) -> str:
    """UTC calendar day of an RFC 3339 timestamp."""
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).date().isoformat()


def _rfc3339(d: date) -> str:
    """Midnight UTC of a date, RFC 3339."""
    return f"{d.isoformat()}T00:00:00Z"


def _unix(d: date) -> int:
    """Midnight UTC of a date, unix seconds."""
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())


def parse_anthropic_costs(buckets: list[dict]) -> list[dict]:
    """Flatten cost_report buckets to rows; cents-as-decimal-string -> USD float."""
    rows = []
    for b in buckets:
        for r in b.get("results", []):
            rows.append({
                "day": _day(b["starting_at"]),
                "workspace_id": r.get("workspace_id") or DEFAULT_WORKSPACE,
                "description": r.get("description"),
                "model": r.get("model"),
                "cost_usd": float(Decimal(r["amount"]) / 100),
            })
    return rows


def parse_anthropic_usage(buckets: list[dict]) -> list[dict]:
    """Flatten usage_report/messages buckets to per-day, workspace, model token rows."""
    rows = []
    for b in buckets:
        for r in b.get("results", []):
            cc = r.get("cache_creation") or {}
            rows.append({
                "day": _day(b["starting_at"]),
                "workspace_id": r.get("workspace_id") or DEFAULT_WORKSPACE,
                "model": r.get("model"),
                "input_tokens": r.get("uncached_input_tokens", 0),
                "cache_creation_tokens": sum(cc.values()) if cc else 0,
                "cache_read_tokens": r.get("cache_read_input_tokens", 0),
                "output_tokens": r.get("output_tokens", 0),
            })
    return rows


def parse_openai_costs(buckets: list[dict]) -> list[dict]:
    """Flatten organization/costs buckets to rows (amount.value is already USD)."""
    rows = []
    for b in buckets:
        day = datetime.fromtimestamp(b["start_time"], tz=timezone.utc).date().isoformat()
        for r in b.get("results", []):
            rows.append({
                "day": day,
                "project_id": r.get("project_id") or DEFAULT_WORKSPACE,
                "line_item": r.get("line_item"),
                "cost_usd": float(r["amount"]["value"]),
            })
    return rows


def fetch_anthropic(key: str | None, start: date, end: date,
                    get: GetJson = http_get_json) -> dict:
    """Costs and token usage by workspace for [start, end) UTC days; skipped marker without a key."""
    if not key:
        return skipped("anthropic")
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    window = {"starting_at": _rfc3339(start), "ending_at": _rfc3339(end),
              "bucket_width": "1d", "limit": ANTHROPIC_PAGE_LIMIT}
    cost = paged_get(f"{ANTHROPIC_BASE}/cost_report", headers,
                     {**window, "group_by[]": ["workspace_id", "description"]}, get)
    usage = paged_get(f"{ANTHROPIC_BASE}/usage_report/messages", headers,
                      {**window, "group_by[]": ["workspace_id", "model"]}, get)
    return {"provider": "anthropic", "status": "ok",
            "costs": parse_anthropic_costs(cost), "usage": parse_anthropic_usage(usage)}


def fetch_openai(key: str | None, start: date, end: date, get: GetJson = http_get_json) -> dict:
    """Costs by project and line item for [start, end) UTC days; skipped marker without a key."""
    if not key:
        return skipped("openai")
    headers = {"Authorization": f"Bearer {key}"}
    params = {"start_time": _unix(start), "end_time": _unix(end), "bucket_width": "1d",
              "limit": OPENAI_PAGE_LIMIT, "group_by": ["project_id", "line_item"]}
    buckets = paged_get(f"{OPENAI_BASE}/costs", headers, params, get)
    return {"provider": "openai", "status": "ok", "costs": parse_openai_costs(buckets)}


def list_anthropic_workspaces(key: str, get: GetJson = http_get_json) -> list[dict]:
    """Workspaces (id, name), first page of 100 (these list endpoints page by last_id, not next_page)."""
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    data = paged_get(f"{ANTHROPIC_BASE}/workspaces", headers, {"limit": 100}, get)
    return [{"id": w["id"], "name": w.get("name")} for w in data]


def list_openai_projects(key: str, get: GetJson = http_get_json) -> list[dict]:
    """Projects (id, name), first page of 100 (these list endpoints page by last_id, not next_page)."""
    headers = {"Authorization": f"Bearer {key}"}
    data = paged_get(f"{OPENAI_BASE}/projects", headers, {"limit": 100}, get)
    return [{"id": p["id"], "name": p.get("name")} for p in data]


def map_to_env(rows: list[dict], id_field: str, env_ids: Mapping[str, list[str]]) -> list[dict]:
    """Tag each row with its env via config id lists; ids in no list become `unassigned`."""
    lookup = {i: env for env, ids in env_ids.items() for i in ids}
    return [{**r, "env": lookup.get(r[id_field], UNASSIGNED)} for r in rows]
