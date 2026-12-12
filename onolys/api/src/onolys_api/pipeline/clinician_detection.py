"""Identify the clinician before handing an already submitted session to scoring."""

import time
from collections.abc import Callable
from typing import Any

from onolys_engine import ConfigError

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.pipeline.engine import clinician_detection_engine, detect_clinician
from onolys_api.pipeline.reservations import dispatch_first_run
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc
from onolys_api.tasks.errors import PermanentError, Superseded
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.transcription.transcribe import run_sync
from onolys_api.utils.constants import (
    SESSION_DETECTING,
    SESSION_RUNNING,
    TASK_DETECT_CLINICIAN,
    TRANSCRIPT_ID,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.transcript_input import inferred_clinician_speaker


def make_detect_clinician_handler(
    llm_factory: Callable[[SessionDoc], Any], *, code_version: str,
) -> Handler:
    """Resolve the clinician if the pipeline still calls for it, then dispatch scoring."""

    def handle(ctx: TaskContext) -> None:
        session = sessions_docs.get_session(ctx.db, ctx.uid, ctx.sid)
        ctx.require_step_attempt(session, TASK_DETECT_CLINICIAN)
        if session.state == SESSION_RUNNING:
            dispatch_first_run(ctx, code_version)
            return
        if session.state != SESSION_DETECTING:
            raise Superseded()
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
        if clinician_detection_engine().should_detect_clinician(clinician):
            try:
                llm = llm_factory(session)
            except ConfigError as exc:
                raise PermanentError(ErrorCode.CLINICIAN_DETECTION_FAILED, exc=exc) from exc
            ctx.check_deadline()
            clinician, record = run_sync(detect_clinician(
                doc.transcript.turns, llm=llm, deadline=time.monotonic() + ctx.remaining_s(),
            ))

        def require_attempt(current: SessionDoc) -> None:
            ctx.require_step_attempt(current, TASK_DETECT_CLINICIAN)

        dispatch_first_run(ctx, code_version, clinician=clinician, detection=record,
                           guard=require_attempt)

    return handle
