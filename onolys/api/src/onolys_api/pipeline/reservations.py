"""Atomically reserve the session's first run."""

from typing import Literal

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions.models import error_status_fields
from onolys_api.sessions.state import entry_fields
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import SESSION_RUNNING

StartOutcome = Literal["started", "not_ready", "already"]

_READY_FIELDS = (
    "transcript_ready", "speaker_confirmed", "clinician_speaker", "rating_submitted",
)  # fmt: skip


def start_run(
    db: Db, uid: str, sid: str, run_id: str,
    code_version: str, start_progress: int,
) -> StartOutcome:  # fmt: skip
    """The one transaction that reserves the session's first run: checks, run doc,
    `first_run_id` and the `running` transition. The run's units were charged at submit."""
    sref = db.client.document(paths.session(sid))
    owned(sref, uid)
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))
    ratings = db.client.collection(paths.child_collection(sid, c.RATINGS_COLLECTION))
    newest = ratings.order_by("created_at", direction="DESCENDING").limit(1)

    def txn_fn(txn) -> StartOutcome:
        snap = sref.get(transaction=txn)
        sess = snap.to_dict() or {}
        if not snap.exists or sess.get("uid") != uid:
            raise NotFoundError()
        if sess.get("first_run_id"):
            return "already"
        if sess.get("state") != c.SESSION_AWAITING_INPUT or not all(
            sess.get(f) for f in _READY_FIELDS
        ):
            return "not_ready"
        if not isinstance(sess.get("clinician_speaker"), str):
            return "not_ready"
        transcript = (
            db.client.document(paths.child(sid, c.TRANSCRIPTS_COLLECTION, c.TRANSCRIPT_ID))
            .get(transaction=txn)
            .to_dict()
            or {}
        )
        if not all(
            isinstance(transcript.get(k), str) and transcript[k] for k in ("sha256", "language")
        ):
            return "not_ready"
        status_snap = owned(stref, uid, missing_ok=True, transaction=txn)
        status = status_snap.to_dict() if status_snap else {}
        latest = [s for s in newest.get(transaction=txn) if s.id != c.RATING_DRAFT_ID]
        units = sess.get("n_runs", 1)
        now = utcnow()
        run = RunDoc(
            uid=uid, session_id=sid, run_id=run_id, n_runs=units,
            preset=sess.get("preset"), rating_id=latest[0].id if latest else None,
            stt=sess.get("stt"), code_version=code_version,
            change_goal=sess.get("change_goal") or "",
            clinician_speaker=sess["clinician_speaker"],
            language=transcript["language"], transcript_sha256=transcript["sha256"],
            coded_span=sess.get("coded_span"),
        )  # fmt: skip
        progress = max(status.get("progress", 0), start_progress)
        fields = {
            "state": SESSION_RUNNING,
            "step": None,
            "error": None,
            "updated_at": now,
            "stage_started_at": now,
            "first_run_id": run_id,
        }
        txn.create(run_ref, run.to_store())
        txn.update(sref, fields)
        txn.set(
            stref,
            {"state": SESSION_RUNNING, "step": None, **error_status_fields(None), "uid": uid,
             "progress": progress, "updated_at": now,
             **entry_fields(sess["state"], sess.get("stage_started_at"), status, SESSION_RUNNING,
                            None, now)},
            merge=True,
        )  # fmt: skip
        return "started"

    return in_transaction(db, txn_fn)
