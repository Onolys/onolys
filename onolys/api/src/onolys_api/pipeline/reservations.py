"""Atomically reserve the session's first run."""

from enum import StrEnum

from pydantic import ValidationError

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, in_transaction, load, owned
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions.models import SessionDoc, error_status_fields
from onolys_api.sessions.state import entry_fields
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import SESSION_RUNNING


class StartOutcome(StrEnum):
    """Whether a session run was reserved or why it could not be."""

    STARTED = "started"
    NOT_READY = "not_ready"
    ALREADY = "already"


def _ready_to_start(session: SessionDoc) -> bool:
    """Require all inputs before taking the session into coding."""
    return (
        session.state == c.SESSION_AWAITING_INPUT
        and session.transcript_ready
        and session.speaker_confirmed
        and bool(session.clinician_speaker)
        and session.rating_submitted
    )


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
        snap = owned(sref, uid, transaction=txn)
        try:
            sess = load(SessionDoc, snap)
        except ValidationError:
            return StartOutcome.NOT_READY
        if sess.first_run_id:
            return StartOutcome.ALREADY
        if not _ready_to_start(sess):
            return StartOutcome.NOT_READY
        transcript = (
            db.client.document(paths.child(sid, c.TRANSCRIPTS_COLLECTION, c.TRANSCRIPT_ID))
            .get(transaction=txn)
            .to_dict()
            or {}
        )
        if not all(
            isinstance(transcript.get(k), str) and transcript[k] for k in ("sha256", "language")
        ):
            return StartOutcome.NOT_READY
        status_snap = owned(stref, uid, missing_ok=True, transaction=txn)
        status = status_snap.to_dict() if status_snap else {}
        latest = [s for s in newest.get(transaction=txn) if s.id != c.RATING_DRAFT_ID]
        now = utcnow()
        run = RunDoc(
            uid=uid, session_id=sid, run_id=run_id, n_runs=sess.n_runs,
            preset=sess.preset, rating_id=latest[0].id if latest else None,
            stt=sess.stt, code_version=code_version,
            change_goal=sess.change_goal or "",
            clinician_speaker=sess.clinician_speaker,
            language=transcript["language"], transcript_sha256=transcript["sha256"],
            coded_span=sess.coded_span,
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
             **entry_fields(sess.state, sess.stage_started_at, status, SESSION_RUNNING,
                            None, now)},
            merge=True,
        )  # fmt: skip
        return StartOutcome.STARTED

    return in_transaction(db, txn_fn)
