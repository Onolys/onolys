"""Eval Firestore reads (default database of project onolys-eval; read-only, field-selected).

Names verified in eval/backend/src/onolys_eval_backend/constants.py (`eval_cells`)
and eval_cells.py (EvalCell fields). Transcripts, reports and run names are never fetched.
"""

from __future__ import annotations

from datetime import datetime

from sources.common import iso

CELLS = "eval_cells"

# Excluded: report, report_pointer, error, run_info, description/name text.
CELL_FIELDS = ("eval_run_id", "status", "ended", "usage", "usage_cost_usd", "usage_unpriced",
               "route_snapshot.route.litellm_id")


def fetch_eval_usage(project: str, start: datetime, end: datetime, client=None) -> dict:
    """Eval cells ended in [start, end).

    Returns {"cells": [{eval_run_id, status, ended, usage, usage_cost_usd, usage_unpriced, model}],
    "runs": [{id, status, created_at, usage}]} (single-field `ended` / `created_at` filters).
    """
    from google.cloud import firestore

    db = client or firestore.Client(project=project)
    cells = []
    for snap in db.collection(CELLS).where("ended", ">=", start).select(CELL_FIELDS).stream():
        d = snap.to_dict() or {}
        if d["ended"] >= end:
            continue
        model = (((d.get("route_snapshot") or {}).get("route")) or {}).get("litellm_id")
        cells.append({"eval_run_id": d.get("eval_run_id"), "status": d.get("status"),
                      "ended": iso(d.get("ended")), "usage": d.get("usage") or {},
                      "usage_cost_usd": d.get("usage_cost_usd") or 0.0,
                      "usage_unpriced": bool(d.get("usage_unpriced")), "model": model})
    return {"cells": cells}
