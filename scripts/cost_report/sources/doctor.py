"""`--doctor`: check each source and list provider workspaces/projects. Computes nothing."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from sources import providers
from sources.billing import pick_table

KEYS = (("anthropic", "ANTHROPIC_ADMIN_API_KEY", "anthropic_admin_key_secret", providers.list_anthropic_workspaces),
        ("openai", "OPENAI_ADMIN_API_KEY", "openai_admin_key_secret", providers.list_openai_projects))


def _list_tables(project: str, dataset: str) -> list[str]:
    """Table ids of a BigQuery dataset."""
    from google.cloud import bigquery

    return [t.table_id for t in bigquery.Client(project=project).list_tables(f"{project}.{dataset}")]


def run_doctor(envs: Mapping[str, Mapping], selected: list[str], *, environ: Mapping[str, str] | None = None,
               secret_reader: Callable = providers._secret_from_manager,
               list_tables: Callable = _list_tables, get: Callable = providers.http_get_json) -> list[str]:
    """Return report lines; each check is wrapped so one failure never hides the rest."""
    lines: list[str] = []
    for env in selected:
        cfg = envs[env]
        try:
            table = pick_table(list_tables(cfg["gcp_project"], cfg["billing_dataset"]))
            lines.append(f"[{env}] billing {cfg['gcp_project']}.{cfg['billing_dataset']}: "
                         + (f"table {table}" if table else "NO export table yet"))
        except Exception as e:  # noqa: BLE001 - doctor reports, never crashes
            lines.append(f"[{env}] billing: ERROR {type(e).__name__}")
    first = envs[selected[0]]
    for name, env_var, secret_key, lister in KEYS:
        key, reason = providers.lookup_admin_key(env_var, first[secret_key], first["secret_project"], environ,
                                                 secret_reader)
        if not key:
            lines.append(f"[{name}] skipped: {reason} ({env_var} or secret {first[secret_key]})")
            continue
        try:
            items = lister(key, get)
            lines.append(f"[{name}] key ok; {len(items)} id(s) for config.toml:")
            lines.extend(f"    {i['id']}  {i['name']}" for i in items)
        except Exception as e:  # noqa: BLE001
            lines.append(f"[{name}] ERROR {type(e).__name__}")
    return lines
