"""Handler wrapper for queue tasks. One retry rule, no app-level retry loop.

Per delivery: claim the step/run record (lease = deadline + 60 s), run the handler, then
- success: record `done` (the run publishes and completes its claim in one transaction);
- PermanentError: record `failed` + error code, answer 2xx (no retry);
- any other exception: `error_map.to_public` picks the public code and retry rule;
- RetryableError / TimeoutError: if another attempt is left (the claim counter < MAX_ATTEMPTS;
  X-CloudTasks-TaskRetryCount only for tasks without a claim) release the claim and answer 503 so
  Cloud Tasks retries; on the last attempt record `failed` and answer 2xx.
Duplicate deliveries find a terminal claim or answer 503 while work still holds the lease.
After a committed handoff, a replay may dispatch the stable next task while the lease is live.
The stale checks recover any work left behind (`sessions/sweep.py`).
Session transitions mirror session_status. Run mutations require the current numbered claim.
Logs carry codes and ids only, never text.
"""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from google.api_core.exceptions import GoogleAPIError
from google.cloud.firestore_v1 import DocumentSnapshot, Transaction
from pydantic import ValidationError

from onolys_api.external.cloud_tasks.queue import InProcessQueue, TaskPayload, TaskQueue
from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionError
from onolys_api.tasks.errors import (
    Cancelled,
    PermanentError,
    RetryableError,
    Superseded,
    TaskError,
    UploadFailedError,
    to_public,
)
from onolys_api.tasks.handlers import HandlerSpec, TaskHandler
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.constants import LEASE_GRACE_S, MAX_ATTEMPTS, TASK_DEADLINE_S
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError
from onolys_api.utils.log import log_context

ClaimOutcome = Literal["claimed", "done", "failed", "busy"]


@dataclass(frozen=True)
class Claim:
    """Result of claiming a step/run record: `claimed` (caller owns it now, `attempts` counts
    claims), `done`/`failed` (terminal: a duplicate delivery), `busy` (running inside its lease)."""

    outcome: ClaimOutcome
    attempts: int = 0
    resumed: bool = False


def decide_claim(
    status: str | None, started: datetime | None, attempts: int, now: datetime, lease_s: float
) -> Claim:
    """Shared claim rule. A `running` record older than the lease is re-claimable."""
    if status in (c.TASK_DONE, c.TASK_FAILED):
        return Claim(status, attempts)  # type: ignore[arg-type]
    if (
        status == c.TASK_RUNNING and started is not None
        and now < started + timedelta(seconds=lease_s)
    ):
        return Claim("busy", attempts)
    return Claim("claimed", attempts + 1)


def claim_step(
    db: Db, uid: str, sid: str, step: str, now: datetime, lease_s: float, *,
    failure_state: c.SessionState | None = None, resume_state: c.SessionState | None = None,
) -> Claim:
    """Take the session step's lease and increment its attempt count in the same write."""
    ref = db.client.document(paths.session(sid))
    owned(ref, uid)

    def txn_fn(txn) -> Claim:
        snap = ref.get(transaction=txn)
        if not snap.exists or (snap.to_dict() or {}).get("uid") != uid:
            raise NotFoundError()
        fields = snap.to_dict() or {}
        state = fields.get("state")
        rec = (fields.get("steps") or {}).get(step) or {}
        if failure_state is not None:
            if state == c.SESSION_CANCELLED:
                raise Cancelled()
            if state == c.SESSION_DELETING:
                raise NotFoundError()
            if state not in (failure_state, resume_state):
                raise Superseded()
            if state == resume_state and rec.get("status") == c.TASK_RUNNING:
                # The only operation left is enqueueing a stable task. Concurrent replays
                # can safely resume dispatch even while the old lease is live.
                return Claim("claimed", rec["attempts"], resumed=True)

        claim = decide_claim(
            rec.get("status"), rec.get("started"), rec.get("attempts", 0), now, lease_s
        )
        if claim.outcome == "claimed":
            txn.update(
                ref,
                {
                    f"steps.{step}.status": c.TASK_RUNNING,
                    f"steps.{step}.attempts": claim.attempts,
                    f"steps.{step}.started": now,
                    f"steps.{step}.error": None,
                },
            )
        return claim

    return in_transaction(db, txn_fn)


def _owned_run(db: Db, uid: str, sid: str, run_id: str, txn: Transaction):
    """Read both owned documents in the transaction, treating a deleting session as missing."""
    session = owned(db.client.document(paths.session(sid)), uid, transaction=txn)
    if session.get("state") == c.SESSION_DELETING:
        raise NotFoundError()
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))
    run = owned(run_ref, uid, transaction=txn)
    return session, run


def claim_run(db: Db, uid: str, sid: str, run_id: str, now: datetime, lease_s: float) -> Claim:
    """Take the run lease and count the attempt if the session still allows the run."""
    def txn_fn(txn) -> Claim:
        session, run = _owned_run(db, uid, sid, run_id, txn)
        d = run.to_dict() or {}
        claim = decide_claim(d.get("status"), d.get("started"), d.get("attempts", 0), now, lease_s)
        if claim.outcome in ("claimed", "busy"):
            _require_active_run(session)
        if claim.outcome == "claimed":
            txn.update(
                run.reference,
                {
                    "status": c.TASK_RUNNING,
                    "attempts": claim.attempts,
                    "started": now,
                    "error": None,
                },
            )
        return claim

    return in_transaction(db, txn_fn)


def _require_active_run(session: DocumentSnapshot) -> None:
    """Stop work after cancellation or when the session stops running."""
    state = session.get("state")
    if state == c.SESSION_CANCELLED:
        raise Cancelled()
    if state != c.SESSION_RUNNING:
        raise Superseded()


@dataclass(frozen=True)
class RunAttempt:
    """Guards run writes with the numbered claim held by this delivery."""
    db: Db
    uid: str
    sid: str
    run_id: str
    number: int

    def commit[T](
        self, effect: Callable[[Transaction, DocumentSnapshot, DocumentSnapshot], T],
    ) -> T:
        """Check the claim and apply its effect in one transaction."""
        return in_transaction(self.db, lambda txn: self._apply(txn, effect))

    def _apply(self, txn, effect):
        """Apply the effect only while this numbered attempt still owns the active run."""
        session, run = _owned_run(self.db, self.uid, self.sid, self.run_id, txn)
        if run.get("attempts") != self.number:
            raise Superseded()
        _require_active_run(session)
        if run.get("status") != c.TASK_RUNNING:
            raise Superseded()
        return effect(txn, session, run)

    def update(self, **fields) -> None:
        """Patch the run record while this delivery's numbered claim is still current."""
        self.commit(lambda txn, _session, run: txn.update(run.reference, fields))


@dataclass
class TaskContext:
    """Gives a feature handler access to its delivery, timing, storage and follow-up queue."""
    payload: TaskPayload
    db: Db
    queue: TaskQueue
    attempt: int  # 1-based
    deadline: datetime
    clock: Callable[[], datetime]

    @property
    def uid(self) -> str:
        """Read the owner from the queued delivery for document access."""
        return self.payload.uid

    @property
    def sid(self) -> str:
        """Read the queued session ID, which identifies the interview for sweep tasks."""
        return self.payload.sid

    @property
    def request_id(self) -> str | None:
        """Read the initiating request's trace ID when the queue payload carried one."""
        return self.payload.request_id

    @property
    def run_attempt(self) -> RunAttempt:
        """Create a write guard for the run ID and numbered attempt on this delivery."""
        assert self.payload.run_id
        return RunAttempt(
            self.db, self.uid, self.sid, self.payload.run_id, self.attempt,
        )

    def require_step_attempt(self, session: SessionDoc, step: str) -> None:
        """Reject writes by a step delivery after cancellation or a newer claim."""
        if session.state == c.SESSION_CANCELLED:
            raise Cancelled()
        if session.state == c.SESSION_DELETING:
            raise NotFoundError()
        record = session.steps.get(step)
        if record is None or record.status != c.TASK_RUNNING or record.attempts != self.attempt:
            raise Superseded()

    def remaining_s(self) -> float:
        """Measure time left against the runner's clock, allowing negatives after expiry."""
        return (self.deadline - self.clock()).total_seconds()

    def check_deadline(self) -> None:
        """Raise a retryable timeout once the handler's time budget is spent."""
        if self.remaining_s() <= 0:
            raise RetryableError(ErrorCode.DEADLINE_EXCEEDED)

    def enqueue(self, payload: TaskPayload, delay_s: float = 0.0) -> None:
        """Enqueue a follow-up task, carrying this task's request id."""
        if payload.request_id is None:
            payload = payload.model_copy(update={"request_id": self.request_id})
        self.queue.enqueue(payload, delay_s)


@dataclass(frozen=True)
class TaskResult:
    """Pairs the queue acknowledgement status with the delivery outcome."""
    status_code: int
    outcome: str


type FailRun = Callable[[RunAttempt, str, ErrorCode, datetime, BaseException | None], None]


class TaskRunner:
    """Executes queue deliveries under the configured claim, retry and failure policies."""
    def __init__(
        self,
        db: Db,
        queue: TaskQueue,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        *,
        handlers: Mapping[c.TaskKind, TaskHandler],
        advance: Callable[..., None],
        fail_run: FailRun | None = None,
    ) -> None:
        self.db = db
        self.queue = queue
        self.clock = clock
        self.handlers = dict(handlers)
        self.advance = advance
        self.fail_run = fail_run
        self._deadline_s: float = TASK_DEADLINE_S
        if isinstance(queue, InProcessQueue):
            queue.bind(lambda p, retry: self.handle(p, retry).status_code)

    # ---- delivery ----

    def handle(self, payload: TaskPayload, retry_count: int = 0) -> TaskResult:
        """Run one delivery with the log ids bound (reset when it ends, however it ends).

        Interview tasks carry the interview id in `sid`, so it is bound as `session_id`.
        """
        handler = self.handlers.get(payload.kind)
        with log_context(
            session_id=payload.sid,
            run_id=payload.run_id,
            request_id=payload.request_id,
            step=(handler.spec.step if handler else None) or payload.kind,
        ):
            return self._handle(handler, payload, retry_count)

    def _handle(self, handler: TaskHandler | None, payload: TaskPayload, retry_count: int):
        """Resolve leases and duplicate deliveries before starting the handler with a deadline."""
        if handler is None:
            log.emit(
                "no_handler",
                logging.ERROR,
                session_id=payload.sid,
                request_id=payload.request_id,
                step=payload.kind,
            )
            return TaskResult(200, "skipped")  # nothing a retry could fix
        spec = handler.spec
        attempt = retry_count + 1  # un-claimed tasks (transcribe): Cloud Tasks' own counter
        last = attempt >= MAX_ATTEMPTS
        now = self.clock()
        lease_s = self._deadline_s + LEASE_GRACE_S
        if spec.scope == "run" and not payload.run_id:
            log.failed(
                "run_failed", session_id=payload.sid, step=spec.step or c.TASK_RUN,
                error_code=ErrorCode.INTERNAL_ERROR.code, exc=PermanentError,
                request_id=payload.request_id,
            )  # fmt: skip
            return TaskResult(200, "failed")
        try:
            if spec.claim:
                claim = self._claim(spec, payload, now, lease_s)
                if claim.outcome in ("done", "failed"):
                    return TaskResult(200, "duplicate")
                if claim.outcome == "busy":
                    return TaskResult(503, "busy")  # never 2xx: the live holder may crash
                # the app's budget counts CLAIMS: a lease-busy 503 is not an attempt (Cloud Tasks
                # still counts it), and a reclaimed crashed attempt is
                attempt = claim.attempts
                if not claim.resumed:
                    last = attempt >= MAX_ATTEMPTS
            ctx = TaskContext(
                payload, self.db, self.queue, attempt,
                now + timedelta(seconds=self._deadline_s), self.clock,
            )  # fmt: skip
            return self._execute(handler, ctx, last)
        except NotFoundError:
            return TaskResult(200, "gone")
        except Cancelled:
            return self._cancelled(spec, payload)
        except Superseded:
            return TaskResult(200, "superseded")

    def _execute(self, handler: TaskHandler, ctx: TaskContext, last: bool) -> TaskResult:
        """Call the handler, complete claims when required and classify failures."""
        spec = handler.spec
        try:
            handler.fn(ctx)
        except (NotFoundError, Cancelled, Superseded):
            raise
        except Exception as e:
            if spec.scope != "run" and self._is_cancelled(ctx.payload):
                return self._cancelled(spec, ctx.payload)
            if isinstance(e, TaskError):
                return self._on_error(spec, ctx, e, last)
            code, retryable = to_public(e, spec.failure_stage)
            err = RetryableError(code) if retryable else PermanentError(code)
            return self._on_error(spec, ctx, err, last, e)
        if spec.claim and spec.complete_claim:
            self._record(spec, ctx, status=c.TASK_DONE, ended=self.clock(), error=None)
        return TaskResult(200, "done")

    def _is_cancelled(self, p: TaskPayload) -> bool:
        """Check for cancellation, falling back to false if the session is missing or unreadable."""
        try:
            return sessions_docs.get_session(self.db, p.uid, p.sid).state == c.SESSION_CANCELLED
        except NotFoundError:
            return False
        except (GoogleAPIError, ValidationError) as exc:
            log.emit(
                "cancellation_check_failed", logging.WARNING, exc=log.unwrap_exception(exc),
            )
            return False

    def _cancelled(self, spec: HandlerSpec, p: TaskPayload) -> TaskResult:
        """Log a stopped delivery and acknowledge it so the queue drops it."""
        log.emit("task_cancelled", step=spec.step or c.TASK_RUN)  # ids come from the log context
        return TaskResult(200, "cancelled")

    # ---- records ----

    def _claim(self, spec: HandlerSpec, p: TaskPayload, now: datetime, lease_s: float):
        """Acquire the lease on either a run document or a step in the session record."""
        if spec.scope == "run":
            assert p.run_id
            return claim_run(self.db, p.uid, p.sid, p.run_id, now, lease_s)
        assert spec.step
        return claim_step(
            self.db, p.uid, p.sid, spec.step, now, lease_s,
            failure_state=spec.failure_state, resume_state=spec.resume_state,
        )

    def _record(self, spec: HandlerSpec, ctx: TaskContext, **fields) -> None:
        """Write outcome fields through the active run guard or into the session's named step."""
        if spec.scope == "run":
            ctx.run_attempt.update(**fields)
        elif spec.step:
            patch = {f"steps.{spec.step}.{key}": value for key, value in fields.items()}
            if spec.resume_state is not None:
                from onolys_api.sessions.lifecycle import transition_session
                from onolys_api.sessions.state import transition_plan

                step = spec.step

                apply = transition_plan(extra_fields=patch)

                def record_current_attempt(session, status):
                    ctx.require_step_attempt(session, step)
                    releasing = fields.get("status") == c.TASK_PENDING
                    if releasing and session.state != spec.failure_state:
                        # Dispatch replays use the committed claim and stable task name.
                        return None
                    return apply(session, status)

                transition_session(self.db, ctx.uid, ctx.sid, record_current_attempt)
            else:
                sessions_docs.update_session(self.db, ctx.uid, ctx.sid, patch)

    def _on_error(
        self, spec: HandlerSpec, ctx: TaskContext, e: TaskError, last: bool,
        cause: BaseException | None = None,
    ) -> TaskResult:  # fmt: skip
        """Release any claim for a retry when attempts remain. Otherwise record terminal failure."""
        p = ctx.payload
        logged_exc = cause or e.exc or e.__context__ or e
        if e.retryable and not last:
            if spec.claim:
                if spec.scope == "run":
                    self._record(spec, ctx, status=c.TASK_PENDING, error=e.code.code)
                else:
                    self._safe_write(
                        self._record, spec, ctx, status=c.TASK_PENDING, error=e.code.code
                    )
            log.emit(
                "task_retry", logging.WARNING, session_id=p.sid, run_id=p.run_id,
                step=spec.step or c.TASK_RUN, error_code=e.code.code, exc=logged_exc,
                request_id=p.request_id, detail=e.detail,
            )  # fmt: skip
            return TaskResult(503, "retry")
        self._fail(spec, ctx, e, logged_exc, cause)
        return TaskResult(200, "failed")

    def _fail(
        self, spec: HandlerSpec, ctx: TaskContext, error: TaskError, logged_exc: BaseException,
        cause: BaseException | None,
    ) -> None:
        """Record the final run or step failure, or just log an already-discarded upload."""
        p, code = ctx.payload, error.code
        label = spec.step or c.TASK_RUN
        if isinstance(error, UploadFailedError):
            log.emit(
                "upload_rejected", logging.WARNING, status="rejected", session_id=p.sid,
                step=label, error_code=code.code, exc=logged_exc,
                request_id=p.request_id, detail=error.detail,
            )  # fmt: skip
            return
        if spec.scope == "run":
            assert self.fail_run is not None
            self.fail_run(ctx.run_attempt, label, code, self.clock(), cause or error.exc)
        elif spec.failure_state is not None:
            def require_stage(session: SessionDoc) -> None:
                if session.state != spec.failure_state:
                    raise Superseded()
                if spec.claim:
                    ctx.require_step_attempt(session, label)

            self.advance(
                self.db, p.uid, p.sid, to=c.SESSION_FAILED, step=label,
                error=SessionError(code=code.code, step=label, kind=code.category),
                extra_fields={
                    f"steps.{label}.status": c.TASK_FAILED,
                    f"steps.{label}.ended": self.clock(),
                    f"steps.{label}.error": code.code,
                },
                guard=require_stage,
            )
        log.failed(
            "run_failed" if spec.scope == "run" else "step_failed", session_id=p.sid,
            run_id=p.run_id, step=label, error_code=code.code, exc=logged_exc,
            request_id=p.request_id, detail=error.detail,
        )  # fmt: skip
        if spec.scope == "run" or spec.failure_state is not None or self._is_cancelled(p):
            return
        self._safe_write(
            self._record, spec, ctx, status=c.TASK_FAILED, ended=self.clock(), error=code.code
        )
        self._safe_write(
            self.advance, self.db, p.uid, p.sid, to=c.SESSION_FAILED, step=label,
            error=SessionError(code=code.code, step=label, kind=code.category),
        )  # fmt: skip

    @staticmethod
    def _safe_write(fn, *args, **kw) -> None:
        """Log storage failures without retrying an already handled task."""
        try:
            fn(*args, **kw)
        except NotFoundError:
            pass
        except (ApiError, GoogleAPIError) as exc:
            if not isinstance(exc, ApiError) or exc.status != 409:
                log.emit("bookkeeping_failed", logging.ERROR, exc=log.unwrap_exception(exc))
