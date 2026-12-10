"""Start the first evaluation automatically once its inputs arrive."""

from uuid import uuid4

from onolys_api.external.cloud_tasks.queue import TaskPayload, TaskQueue
from onolys_api.external.firestore.store import Db, NotFoundError
from onolys_api.pipeline import reservations as pipeline_reservations
from onolys_api.runs import docs as run_docs
from onolys_api.sessions.models import SessionError
from onolys_api.sessions.state import advance
from onolys_api.utils import constants as c
from onolys_api.utils import log
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import RUN_START_PROGRESS, SESSION_FAILED
from onolys_api.utils.error_codes import ErrorCode


def maybe_start_first_run(
    db: Db, queue: TaskQueue, uid: str, sid: str, settings: Settings,
    request_id: str | None = None,
) -> None:  # fmt: skip
    """Queue the automatic evaluation when inputs are ready."""
    run_id = uuid4().hex
    outcome = pipeline_reservations.start_run(
        db, uid, sid, run_id, settings.git_sha, RUN_START_PROGRESS
    )
    if outcome is not pipeline_reservations.StartOutcome.STARTED:
        return
    try:
        queue.enqueue(
            TaskPayload(kind=c.TASK_RUN, uid=uid, sid=sid, run_id=run_id, request_id=request_id)
        )
    except Exception as e:
        log.failed(
            "run_failed", session_id=sid, run_id=run_id, step=c.TASK_RUN,
            error_code=ErrorCode.UPSTREAM_UNAVAILABLE.code, exc=e,
            request_id=request_id,
        )  # fmt: skip
        _compensate(db, uid, sid, run_id)
        advance(  # the failure hook refunds the session's charge in this transaction
            db, uid, sid, to=SESSION_FAILED, step=None,
            error=SessionError(
                code=ErrorCode.UPSTREAM_UNAVAILABLE.code, step=c.TASK_RUN,
                kind=ErrorCode.UPSTREAM_UNAVAILABLE.category,
            ),
        )  # fmt: skip


def _compensate(db, uid: str, sid: str, run_id: str) -> None:
    """The run never started: mark it failed. The upload unit is refunded by the failure hook
    of the `advance(FAILED)` that follows."""
    try:
        run_docs.update_run(
            db, uid, sid, run_id,
            {"status": c.TASK_FAILED, "error": ErrorCode.UPSTREAM_UNAVAILABLE.code},
        )
    except NotFoundError:
        pass
