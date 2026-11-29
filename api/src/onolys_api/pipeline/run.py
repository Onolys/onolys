"""The `run` task: the whole evaluation as one task.

The handler calls the `Evaluation` adapter in-process. `progress_cb(stage, status)` writes
`session_status.step` (the stage last `started`) and adds a finished stage's weight to `progress`
(a failed stage counts too); the value is `45 + sum(weights of finished stages)`, capped at 99 and
never lower than what is already shown, so a retry (which re-runs everything) stays flat until it
catches up. 100 belongs to `report_ready`.

Outcome: the report is validated against the report schema, stored verbatim (the db moves it to
GCS above 500 KB) under a deterministic report id (= run id), the run artifacts go to
`{uid}/{sid}/runs/{run_id}/{code,tips}.json`, and the session moves to `report_ready`
with the new `latest_report_version`. A code failure fails the run and the session; tips
failures arrive as report warnings and still ship (the adapter handles them). A redelivered or
retried task finds the stored report and only finishes the bookkeeping: one report per run.

Cap slot: every run is released exactly once (`released` flag on the run record), when the run
ends for good: success or failure (refunded per `charging.should_refund`: a system failure
always, a user/file fault only if no attempt called the evaluation, `llm_started` on the run
record), but not on a retryable failure with an attempt left. The refund runs here, before the
worker's `_fail`, which reads the outcome (`unit_kept`) into `SessionError.counted`.
"""

import json
import logging
import time
from collections.abc import Callable
from typing import Any, NoReturn

from onolys_engine import OutputInvalid, RunOptions
from pydantic import ValidationError

from onolys_api import logs
from onolys_api.constants import (
    MAX_ATTEMPTS,
    RUN_START_PROGRESS,
    STAGE_WEIGHTS,
    STAGES,
    TRANSCRIPT_ID,
)
from onolys_api.data import docs as data_docs
from onolys_api.data import paths
from onolys_api.data.blobs import BlobNotFoundError, BlobStore
from onolys_api.data.models import ReportDoc, transcript_sha256, utcnow
from onolys_api.data.store import NotFoundError
from onolys_api.pipeline.engine import Evaluation
from onolys_api.sessions import publication as sessions_publication
from onolys_api.sessions.lifecycle import ensure_active
from onolys_api.sessions.state import advance, stage_fields, transition_plan
from onolys_api.tasks.errors import Cancelled, PermanentError, TaskError, kind_for_code, to_public
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.transcription.transcribe import _run as run_coro
from onolys_api.usage.charge import invalid_run_snapshot, release_failed_run, release_once

ARTIFACTS = ("code", "tips")
MAX_PROGRESS = 99  # same as `progress.MAX_PROGRESS`


def _dumps(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, default=str).encode()


def make_run_handler(
    blobs: BlobStore, get_evaluation: Callable[[], Evaluation], settings=None
) -> Handler:
    """Register with `HandlerSpec(fn, scope="run")` (claim on the run record)."""

    def run(ctx: TaskContext) -> None:
        uid, sid, run_id = ctx.uid, ctx.sid, ctx.payload.run_id
        assert run_id
        db= ctx.db
        try:
            run_doc = data_docs.get_run(db, uid, sid, run_id)
        except ValidationError as exc:
            if not invalid_run_snapshot(exc):
                raise
            # Preserve cancellation/deletion even when the stored snapshot cannot load.
            session = data_docs.get_session(db, uid, sid)
            if session.state == "deleting":
                raise NotFoundError() from None
            if session.state == "cancelled":
                raise Cancelled() from None
            _input_mismatch(sid, run_id)
        date = run_doc.cap_date
        try:
            _execute(ctx, blobs, get_evaluation(), run_doc, settings)
        except Cancelled:
            raise  # the cancel already released the slot (released=true) and marked the run
        except (TaskError, TimeoutError) as e:
            retryable = isinstance(e, TimeoutError) or e.retryable
            if not retryable or ctx.attempt >= MAX_ATTEMPTS:
                code = e.code if isinstance(e, TaskError) else "deadline_exceeded"
                _release_or_log(db, uid, sid, run_id, code, date)
            raise
        except Exception as e:
            if isinstance(e, OutputInvalid):
                fields = {"validation": e.validation}
                if e.usage is not None:
                    fields["run_info"] = {
                        **(data_docs.get_run(db, uid, sid, run_id).run_info or {}),
                        "usage": e.usage.model_dump(mode="json"),
                    }
                data_docs.update_run(db, uid, sid, run_id, fields)
            code, retryable = to_public(e, ctx.attempt)
            if not retryable or ctx.attempt >= MAX_ATTEMPTS:
                _release_or_log(db, uid, sid, run_id, code, date)
            raise
        release_once(db, uid, sid, run_id, False, date)

    return run


def _release_or_log(db, uid: str, sid: str, run_id: str, code: str, date) -> None:
    """Final-attempt release. A failure here must not replace the run's real error (it decides
    the session's error code); the worker's `_fail` tries the release again and the server sweep
    repairs a slot that still leaks."""
    try:
        release_failed_run(db, uid, sid, run_id, kind_for_code(code), date)
    except Exception as e:  # noqa: BLE001
        logs.emit("run_release_failed", logging.ERROR, session_id=sid, run_id=run_id,
                  exc_class=type(e).__name__)  # fmt: skip


def _execute(ctx, blobs, evaluation, run_doc, settings=None) -> None:
    uid, sid, run_id, db= ctx.uid, ctx.sid, run_doc.run_id, ctx.db
    session = data_docs.get_session(db, uid, sid)
    if session.state == "deleting":
        raise NotFoundError()
    if session.state == "cancelled":
        raise Cancelled()

    try:  # a retry or redelivery after the report was stored only finishes the bookkeeping
        existing = data_docs.get_report(db, uid, sid, run_id, resolve=False)
    except NotFoundError:
        existing = None
    if existing is None:
        _evaluate(ctx, blobs, evaluation, run_doc, session, settings)  # publishes atomically
        return

    # a report stored by an older build without its bookkeeping: only finish that
    data_docs.update_run(db, uid, sid, run_id, {"stage": None})
    if data_docs.get_session(db, uid, sid).state != "report_ready":
        advance(
            db, uid, sid, to="report_ready", step=None,
            latest_report_version=existing.version,
        )  # fmt: skip


def _input_mismatch(sid: str, run_id: str) -> NoReturn:
    logs.emit("run_input_invalid", logging.ERROR, reason="run_input_mismatch",
              session_id=sid, run_id=run_id)
    raise PermanentError("internal_error") from None


def _evaluate(ctx, blobs, evaluation, run_doc, session, settings=None) -> None:
    uid, sid, run_id, db= ctx.uid, ctx.sid, run_doc.run_id, ctx.db
    if any(not getattr(run_doc, field, None) for field in (
        "clinician_speaker", "language", "transcript_sha256"
    )) or not isinstance(getattr(run_doc, "change_goal", None), str):
        _input_mismatch(sid, run_id)
    try:
        transcript = data_docs.get_transcript(db, uid, sid, TRANSCRIPT_ID).transcript
    except (NotFoundError, BlobNotFoundError):
        # A concurrent delete still wins over input-integrity failure.
        ensure_active(db, blobs, uid, sid)
        _input_mismatch(sid, run_id)
    if transcript is None or transcript_sha256(transcript) != run_doc.transcript_sha256:
        _input_mismatch(sid, run_id)
    params = {
        "change_goal": run_doc.change_goal,
        "seed": sid,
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
        from onolys_api.transcription.providers import stub_hint

        params["stub_hint"] = stub_hint(session.title)
    done: set[str] = set()

    def progress_cb(stage: str, status: str) -> None:
        if stage not in STAGE_WEIGHTS:
            return
        try:
            ensure_active(db, blobs, uid, sid)  # stage boundary: stop when cancelled/deleted
            if status == "started":
                data_docs.update_session(db,
                    uid, sid, {"step": stage},
                    status={
                        "step": stage,
                        "stage_started_at": utcnow(),  # web interpolates from here
                        **stage_fields("running", stage, None),
                    },
                )
            elif stage not in done:
                done.add(stage)
                total = RUN_START_PROGRESS + sum(STAGE_WEIGHTS[s] for s in done)
                shown = data_docs.get_status(db, uid, sid).progress
                after = STAGES[STAGES.index(stage) + 1 :][:1]  # the stage that starts next
                data_docs.update_session(db,
                    uid, sid, {},
                    status={
                        "progress": max(shown, min(MAX_PROGRESS, total)),
                        "stage_started_at": utcnow(),
                        **stage_fields("running", after[0] if after else stage, None),
                    },
                )
        except (NotFoundError, Cancelled):
            raise
        except Exception as e:  # progress is best effort: never fail the run for it
            logs.emit(
                "progress_write_failed",
                logging.WARNING,
                session_id=sid,
                run_id=run_id,
                exc_class=type(e).__name__,
            )

    rctx = RunOptions(
        llm=None, metrics=None, request_id=ctx.request_id or "",
        deadline=time.monotonic() + max(0.0, ctx.remaining_s()),
    )  # fmt: skip
    # Survives retries: a unit is spent.
    data_docs.update_run(db, uid, sid, run_id, {"llm_started": True})
    # Preserve call accounting before the worker maps the original engine exception.
    try:
        out = run_coro(
            evaluation.run(
                rctx, transcript, {"subject": run_doc.clinician_speaker},
                params, progress_cb,
            )
        )  # fmt: skip
    except Exception:
        if rctx.metrics is not None:
            # The collector contains call metadata and token/cost totals, never prompt text.
            try:
                data_docs.update_run(db,
                    uid, sid, run_id, {"run_info": {"metrics": rctx.metrics.snapshot()}}
                )
            except Exception as exc:
                logs.emit("run_metrics_write_failed", logging.WARNING,
                          session_id=sid, run_id=run_id, exc_class=type(exc).__name__)
        raise

    prefix = paths.run_prefix(uid, sid, run_id)
    for name in ARTIFACTS:
        if out.artifacts.get(name) is not None:
            blobs.put_bytes(paths.artifact_key(uid, sid, run_id, name), _dumps(out.artifacts[name]),
                            "application/json")  # fmt: skip
    ensure_active(db, blobs, uid, sid)  # a DELETE during the run must not leave artifacts
    # (and a cancel must not get a report: ensure_active raises Cancelled)
    doc = ReportDoc(
        version=0,  # assigned by `publish_report` inside its transaction
        run_id=run_id,
        report=out.report,
        report_schema_version=str(out.report.get("schema_version", "")),
    )
    # ONE transaction: report + run completion + `report_ready` + slot release, re-checking that
    # the session is still `running` (a cancel after the last `ensure_active` wins: no report).
    published = sessions_publication.publish_report(db,
        uid, sid, run_id, doc,
        {
            "stage": None,
            "run_info": out.run_info or out.report.get("run_info"),
            "validation": out.run_info.get("validation"),
            "artifacts_prefix": blobs.uri(prefix),
        },
        lambda version: transition_plan(
            to="report_ready", step=None, latest_report_version=version
        ),
        run_doc.cap_date,
    )  # fmt: skip
    if published is None:
        if data_docs.get_session(db, uid, sid).state == "cancelled":
            raise Cancelled()
        raise PermanentError("internal_error")
