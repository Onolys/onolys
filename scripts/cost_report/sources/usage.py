"""Prod/staging Firestore usage reads (read-only, field-selected, no new indexes).

Names verified in onolys/api/src/onolys_api/utils/constants.py (collections) and the doc models
(sessions/models.py, runs/docs.py, voice/docs.py, usage/docs.py). Transcripts, titles, goals,
report text and uids-as-output never leave this module: only the field lists below are fetched.
"""

from __future__ import annotations

from datetime import datetime

from sources.common import iso

SESSIONS = "sessions"
RUNS = "runs"
RECORDINGS = "recordings"
INTERVIEWS = "interviews"
USERS = "users"
USAGE = "usage"

# Never listed: title, change_goal, transcript*, report*, error text, client info.
SESSION_FIELDS = ("uid", "state", "created_at", "updated_at", "latest_report_version",
                  "interview_id", "steps.transcribe.started")
# counted/units/unit_kept/cap_date: the fields the day counter is built from (runs/docs.py).
RUN_FIELDS = ("status", "started", "ended", "run_info.usage", "counted", "units", "unit_kept", "cap_date")
RECORDING_FIELDS = ("duration_ms",)
INTERVIEW_FIELDS = ("uid", "state", "created_at", "duration_s", "session_id", "refunded", "reservation_date")
USAGE_FIELDS = ("date", "runs", "interviews")


def fetch_usage(project: str, start: datetime, end: datetime, client=None) -> dict:
    """Firestore usage for [start, end) UTC.

    Returns {"users_total": int, "sessions": [{id, uid, state, created_at, updated_at,
    latest_report_version, interview_id, transcribe_started, runs: [{status, started, ended,
    usage, counted, units, unit_kept, cap_date}], recordings: [{duration_ms}]}], "interviews": [{uid, state, created_at, duration_s,
    session_id, refunded, reservation_date}], "usage_counters": [{date, runs, interviews}]}. uid is kept only for
    distinct counts in memory; callers must never print it.
    """
    from google.cloud import firestore

    db = client or firestore.Client(project=project)
    users_total = db.collection(USERS).count().get()[0][0].value
    sessions = []
    # single-field filter on updated_at; the window end is applied in memory
    for snap in db.collection(SESSIONS).where("updated_at", ">=", start).select(SESSION_FIELDS).stream():
        d = snap.to_dict() or {}
        started = ((d.get("steps") or {}).get("transcribe") or {}).get("started")
        runs = [{"status": r.get("status"), "started": iso(r.get("started")), "ended": iso(r.get("ended")),
                 "usage": (r.get("run_info") or {}).get("usage"),
                 **{k: r.get(k) for k in ("counted", "units", "unit_kept", "cap_date")}}
                for r in (s.to_dict() or {} for s in snap.reference.collection(RUNS).select(RUN_FIELDS).stream())]
        recs = [{"duration_ms": (s.to_dict() or {}).get("duration_ms")}
                for s in snap.reference.collection(RECORDINGS).select(RECORDING_FIELDS).stream()]
        sessions.append({
            "id": snap.id, "uid": d.get("uid"), "state": d.get("state"),
            "created_at": iso(d.get("created_at")), "updated_at": iso(d.get("updated_at")),
            "latest_report_version": d.get("latest_report_version"),
            "interview_id": d.get("interview_id"), "transcribe_started": iso(started),
            "runs": runs, "recordings": recs,
        })
    interviews = []
    for snap in db.collection(INTERVIEWS).where("created_at", ">=", start).select(INTERVIEW_FIELDS).stream():
        d = snap.to_dict() or {}
        if d.get("created_at") is not None and d["created_at"] >= end:
            continue
        interviews.append({**{k: d.get(k) for k in ("uid", "state", "duration_s", "session_id", "refunded", "reservation_date")},
                           "created_at": iso(d.get("created_at"))})
    counters = [{k: (s.to_dict() or {}).get(k) for k in USAGE_FIELDS}
                for s in db.collection(USAGE).where("date", ">=", start.date().isoformat())
                .where("date", "<", end.date().isoformat()).select(USAGE_FIELDS).stream()]
    return {"users_total": users_total, "sessions": sessions, "interviews": interviews,
            "usage_counters": counters}
