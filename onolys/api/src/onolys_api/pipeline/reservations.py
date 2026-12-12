"""Atomically reserve the session's first run."""

from collections.abc import Callable
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, load, owned
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, error_status_fields
from onolys_api.sessions.state import entry_fields
from onolys_api.tasks.errors import Cancelled, PermanentError, RetryableError
from onolys_api.tasks.runner import TaskContext
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import SESSION_RUNNING
from onolys_api.utils.error_codes import ErrorCode


class StartOutcome(StrEnum):
    """Whether a session run was reserved or why it could not be."""

    STARTED = "started"
    NOT_READY = "not_ready"
    ALREADY = "already"


def _ready_to_start(session: SessionDoc) -> bool:
    """Require all inputs before taking the session into coding."""
    transcribe = session.steps.get(c.TASK_TRANSCRIBE)
    transcript_published = (
        session.state == c.SESSION_TRANSCRIBING
        and transcribe is not None
        and transcribe.status == c.TASK_DONE
    )
    return (
        (session.state == c.SESSION_DETECTING or transcript_published)
        and session.transcript_ready
        and session.has_final_change_goal
    )


def start_run(
    db: Db, uid: str, sid: str, run_id: str,
    code_version: str, start_progress: int, *,
    clinician: str, detection: dict[str, Any] | None = None,
    guard: Callable[[SessionDoc], None] | None = None,
) -> StartOutcome:  # fmt: skip
    """The one transaction that reserves the session's first run: checks, run doc,
    clinician assignment, `first_run_id` and the `running` transition. The run's units were
    charged at submit."""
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
        if guard is not None:
            guard(sess)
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
        assert sess.change_goal is not None
        run = RunDoc(
            uid=uid, session_id=sid, run_id=run_id, n_runs=sess.n_runs,
            preset=sess.preset, rating_id=latest[0].id if latest else None,
            stt=sess.stt, code_version=code_version,
            change_goal=sess.change_goal,
            clinician_speaker=clinician,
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
            "clinician_speaker": clinician,
            "clinician_detection": detection,
        }
        txn.create(run_ref, run.to_store())
        txn.update(sref, fields)
        txn.set(
            stref,
            {"state": SESSION_RUNNING, "step": None, **error_status_fields(None), "uid": uid,
             "progress": progress, "updated_at": now,
             **entry_fields(status, SESSION_RUNNING, None, now)},
            merge=True,
        )  # fmt: skip
        return StartOutcome.STARTED

    return in_transaction(db, txn_fn)


def dispatch_first_run(
    ctx: TaskContext, code_version: str, *, clinician: str | None = None,
    detection: dict[str, Any] | None = None, guard: Callable[[SessionDoc], None] | None = None,
) -> None:
    """Reserve the first run once and retry queueing with its stable task name."""
    def require_active(session: SessionDoc) -> None:
        if session.state == c.SESSION_CANCELLED:
            raise Cancelled()
        if session.state == c.SESSION_DELETING:
            raise NotFoundError()
        if guard is not None:
            guard(session)

    session = sessions_docs.get_session(ctx.db, ctx.uid, ctx.sid)
    require_active(session)
    run_id = session.first_run_id
    if session.state != SESSION_RUNNING:
        if clinician is None:
            raise PermanentError(ErrorCode.CLINICIAN_DETECTION_FAILED)
        run_id = uuid4().hex
        outcome = start_run(
            ctx.db, ctx.uid, ctx.sid, run_id, code_version, c.RUN_START_PROGRESS,
            clinician=clinician, detection=detection, guard=require_active,
        )
        if outcome is StartOutcome.NOT_READY:
            raise PermanentError(ErrorCode.INTERNAL_ERROR)
        if outcome is StartOutcome.ALREADY:
            run_id = sessions_docs.get_session(ctx.db, ctx.uid, ctx.sid).first_run_id
    if run_id is None:
        raise PermanentError(ErrorCode.INTERNAL_ERROR)
    try:
        ctx.enqueue(TaskPayload(kind=c.TASK_RUN, uid=ctx.uid, sid=ctx.sid, run_id=run_id))
    except Exception as exc:
        # An ambiguous enqueue failure must never abort a scorer already in flight.
        raise RetryableError(ErrorCode.UPSTREAM_UNAVAILABLE, exc=exc) from exc
