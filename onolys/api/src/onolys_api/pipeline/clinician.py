"""Identify the clinician and hand the already submitted session to scoring."""

import time
from collections.abc import Callable
from uuid import uuid4

from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.pipeline.engine import DetectionClient, detect_clinician
from onolys_api.pipeline.reservations import StartOutcome, start_run
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc
from onolys_api.tasks.errors import PermanentError, RetryableError, Superseded
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.transcription.transcribe import run_sync
from onolys_api.utils.constants import (
    RUN_START_PROGRESS,
    SESSION_DETECTING,
    SESSION_RUNNING,
    TASK_DETECT_CLINICIAN,
    TASK_RUN,
    TRANSCRIPT_ID,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.transcript_input import inferred_clinician_speaker


def make_detect_clinician_handler(
    llm_factory: Callable[[SessionDoc], DetectionClient], *, code_version: str,
) -> Handler:
    """Bind the model factory and reserve the first scoring run after detection."""

    def handle(ctx: TaskContext) -> None:
        session = sessions_docs.get_session(ctx.db, ctx.uid, ctx.sid)
        ctx.require_step_attempt(session, TASK_DETECT_CLINICIAN)
        run_id = session.first_run_id
        if session.state == SESSION_DETECTING:
            if not session.has_final_change_goal:
                raise PermanentError(
                    ErrorCode.INTERNAL_ERROR, detail="missing final change goal at detection"
                )
            try:
                doc = sessions_docs.get_transcript(ctx.db, ctx.uid, ctx.sid, TRANSCRIPT_ID)
            except NotFoundError as exc:
                raise PermanentError(ErrorCode.INTERNAL_ERROR, exc=exc) from exc
            assert doc.transcript is not None
            clinician = inferred_clinician_speaker(doc.transcript)
            record = None
            if clinician is None:
                llm, model_kind = llm_factory(session)
                ctx.check_deadline()
                clinician, record = run_sync(detect_clinician(
                    doc.transcript.turns, llm=llm, model_kind=model_kind,
                    deadline=time.monotonic() + ctx.remaining_s(),
                ))  # fmt: skip

            def require_attempt(current: SessionDoc) -> None:
                ctx.require_step_attempt(current, TASK_DETECT_CLINICIAN)

            run_id = uuid4().hex
            outcome = start_run(
                ctx.db, ctx.uid, ctx.sid, run_id, code_version, RUN_START_PROGRESS,
                clinician=clinician, detection=record, guard=require_attempt,
            )
            if outcome is StartOutcome.NOT_READY:
                raise PermanentError(ErrorCode.INTERNAL_ERROR)
            if outcome is StartOutcome.ALREADY:
                session = sessions_docs.get_session(ctx.db, ctx.uid, ctx.sid)
                run_id = session.first_run_id
        elif session.state != SESSION_RUNNING:
            raise Superseded()
        if run_id is None:
            raise PermanentError(ErrorCode.INTERNAL_ERROR)
        try:
            ctx.enqueue(TaskPayload(kind=TASK_RUN, uid=ctx.uid, sid=ctx.sid, run_id=run_id))
        except Exception as exc:
            # Retry dispatch with the reserved id. The scoring sweep handles a lost task;
            # an ambiguous enqueue failure must never abort a scorer already in flight.
            raise RetryableError(ErrorCode.UPSTREAM_UNAVAILABLE, exc=exc) from exc

    return handle
