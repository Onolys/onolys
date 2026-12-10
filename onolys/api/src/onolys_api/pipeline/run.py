"""The `run` task: the whole evaluation as one task.

The handler calls the `Evaluation` adapter in-process. `progress_cb(stage, status)` writes
`session_status.step` (the stage last `started`) and adds a finished stage's weight to `progress`
(a failed stage counts too); the value is `45 + sum(weights of finished stages)`, capped at 99 and
never lower than what is already shown, so a task re-delivery (which re-runs everything) stays flat
until it catches up. 100 belongs to `report_ready`.

The claimed attempt can publish one report and its artifacts. Publication marks the run done,
and moves the session to report_ready together.
"""

import json
import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, NoReturn

from onolys_engine import OutputInvalid, RunOptions
from pydantic import ValidationError

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import NotFoundError, load, owned
from onolys_api.external.gcs.blobs import BlobNotFoundError
from onolys_api.pipeline.engine import Evaluation
from onolys_api.reports.docs import ReportDoc
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import publication as sessions_publication
from onolys_api.sessions.lifecycle import write_session_in_transaction
from onolys_api.sessions.models import SessionDoc, SessionError, SessionStatusDoc, transcript_sha256
from onolys_api.sessions.state import stage_fields, transition_plan
from onolys_api.tasks.errors import Cancelled, PermanentError, Superseded
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import RunAttempt, TaskContext
from onolys_api.transcription.transcribe import run_sync
from onolys_api.usage.allowance import RefundLog, Usage, log_refund
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.constants import (
    MAX_PROGRESS,
    RUN_START_PROGRESS,
    SESSION_REPORT_READY,
    SESSION_RUNNING,
    STAGE_WEIGHTS,
    STAGES,
    STUB_HINT_KEY,
    TRANSCRIPT_ID,
)
from onolys_api.utils.error_codes import ErrorCode


def _dumps(obj: Any) -> bytes:
    """Encode artifact data as UTF-8 JSON, converting unsupported values to strings."""
    return json.dumps(obj, ensure_ascii=False, default=str).encode()


def make_run_handler(
    get_evaluation: Callable[[], Evaluation], settings=None
) -> Handler:
    """Run the evaluation and publish its result under the task's claim."""

    def run(ctx: TaskContext) -> None:
        claim = ctx.run_attempt
        try:
            run_doc = run_docs.get_run(ctx.db, ctx.uid, ctx.sid, claim.run_id)
        except ValidationError as exc:
            if not _invalid_run_snapshot(exc):
                raise
            _input_mismatch(ctx.sid, claim.run_id)
        _evaluate(ctx, get_evaluation(), run_doc, settings)

    return run


def _invalid_run_snapshot(exc: ValidationError) -> bool:
    """Only malformed pinned inputs, never unrelated document validation failures."""
    fields = {"change_goal", "clinician_speaker", "language", "transcript_sha256", "stt"}
    errors = exc.errors(include_input=False)
    return exc.title == "RunDoc" and bool(errors) and all(
        error["loc"] and error["loc"][0] in fields for error in errors
    )


def _input_mismatch(sid: str, run_id: str) -> NoReturn:
    """Record an unusable run snapshot by ID and fail the task permanently."""
    log.emit("run_input_invalid", logging.ERROR, reason="run_input_mismatch",
              session_id=sid, run_id=run_id)
    raise PermanentError(ErrorCode.INTERNAL_ERROR) from None


def _evaluate(ctx, evaluation, run_doc, settings=None) -> None:
    """Verify the saved inputs, track progress under the task claim and publish the result."""
    claim = ctx.run_attempt
    db, uid, sid, run_id = claim.db, claim.uid, claim.sid, claim.run_id
    if any(not getattr(run_doc, field, None) for field in (
        "clinician_speaker", "language", "transcript_sha256"
    )) or not isinstance(run_doc.change_goal, str) or not run_doc.change_goal.strip():
        _input_mismatch(sid, run_id)
    try:
        transcript = sessions_docs.get_transcript(db, uid, sid, TRANSCRIPT_ID).transcript
    except (NotFoundError, BlobNotFoundError):
        _input_mismatch(sid, run_id)
    if transcript is None or transcript_sha256(transcript) != run_doc.transcript_sha256:
        _input_mismatch(sid, run_id)
    params = {
        "change_goal": run_doc.change_goal,
        "coded_span": (
            run_doc.coded_span.model_dump(exclude_none=True) if run_doc.coded_span else None
        ),
        "language": run_doc.language,
        "n_runs": run_doc.n_runs,
        "preset": run_doc.preset,
        "code_version": run_doc.code_version,
        "stt_run": run_doc.stt.run.model_dump() if run_doc.stt and run_doc.stt.run else None,
    }
    if settings is not None and settings.adapters == "stub":
        from onolys_api.external.stt.providers import stub_hint

        params[STUB_HINT_KEY] = stub_hint(sessions_docs.get_session(db, uid, sid).title)
    done: set[str] = set()
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))

    def progress_cb(stage: str, status: str) -> None:
        if stage not in STAGE_WEIGHTS:
            return
        if status == "started":
            fields = {"step": stage}
            status_fields = {"step": stage, **stage_fields(SESSION_RUNNING, stage, None)}
            total = None
        elif stage not in done:
            done.add(stage)
            total = min(MAX_PROGRESS, RUN_START_PROGRESS + sum(STAGE_WEIGHTS[s] for s in done))
            after = STAGES[STAGES.index(stage) + 1 :][:1]
            fields = {}
            status_fields = stage_fields(SESSION_RUNNING, after[0] if after else stage, None)
        else:
            return

        def update(txn, session, _run) -> None:
            snap = owned(stref, uid, transaction=txn)
            now = utcnow()
            status_update = {**status_fields, "stage_started_at": now}
            if total is not None:
                status_update["progress"] = max((snap.to_dict() or {}).get("progress", 0), total)
            write_session_in_transaction(
                txn, session.reference, stref, uid, fields, status_update, now,
            )

        try:
            claim.commit(update)
        except (NotFoundError, Cancelled, Superseded):
            raise
        except Exception as exc:
            log.emit("progress_write_failed", logging.WARNING, exc=exc)

    rctx = RunOptions(
        llm=None, metrics=None, request_id=ctx.request_id or "",
        deadline=time.monotonic() + max(0.0, ctx.remaining_s()),
    )  # fmt: skip
    # Preserve call accounting before the worker maps the original engine exception.
    try:
        out = run_sync(
            evaluation.run(
                rctx, transcript, {"subject": run_doc.clinician_speaker},
                params, progress_cb,
            )
        )  # fmt: skip
        schema_version = out.report.get("schema_version")
        if not isinstance(schema_version, str) or not schema_version.strip() or not out.run_info:
            raise PermanentError(ErrorCode.OUTPUT_INVALID)
    except Exception:
        if rctx.metrics is not None:
            # The collector contains call metadata and token/cost totals, never prompt text.
            try:
                claim.update(run_info={"metrics": rctx.metrics.snapshot()})
            except (NotFoundError, Cancelled, Superseded):
                raise
            except Exception as exc:
                log.emit("run_metrics_write_failed", logging.WARNING,
                          session_id=sid, run_id=run_id, exc=exc)
        raise

    doc = ReportDoc(
        version=0,  # assigned by publish_report
        run_id=run_id,
        report=out.report,
        report_schema_version=schema_version,
    )
    sessions_publication.publish_report(
        claim,
        doc,
        {
            "stage": None,
            "run_info": out.run_info,
            "validation": out.run_info.get("validation"),
        },
        lambda version: transition_plan(
            to=SESSION_REPORT_READY, step=None, latest_report_version=version
        ),
        artifacts={
            name: _dumps(out.artifacts[name])
            for name in c.RUN_ARTIFACT_NAMES
            if out.artifacts.get(name) is not None
        },
    )


def fail_run_attempt(
    attempt: RunAttempt, label: str, code: ErrorCode, now: datetime, cause: BaseException | None,
) -> None:
    """Fail the run and session and settle the charge under the same claim."""
    db, uid = attempt.db, attempt.uid
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, attempt.sid))

    def fail(txn, session, run_snap) -> RefundLog | None:
        status = owned(stref, uid, transaction=txn)
        run = run_snap.to_dict() or {}
        sess = session.to_dict() or {}
        usage = Usage.session(db, txn, uid, session.reference, sess)
        error = SessionError(code=code.code, step=label, kind=code.category)
        usage.refund(error, run_status=run.get("status"))
        error = error.model_copy(update={"counted": usage.counted})
        fields, status_fields = transition_plan(to=c.SESSION_FAILED, step=label, error=error)(
            load(SessionDoc, session), load(SessionStatusDoc, status),
        )
        run_fields = {"status": c.TASK_FAILED, "ended": now, "error": code.code}
        if isinstance(cause, OutputInvalid):
            run_fields["validation"] = cause.validation
            if cause.usage is not None:
                run_fields["run_info"] = {
                    **(run.get("run_info") or {}), "usage": cause.usage.model_dump(mode="json"),
                }
        txn.update(run_snap.reference, run_fields)
        write_session_in_transaction(txn, session.reference, stref, uid, fields, status_fields, now)
        return usage.refund_log

    log_refund(attempt.commit(fail))
