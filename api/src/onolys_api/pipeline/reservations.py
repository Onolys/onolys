"""Atomically reserve evaluations and re-enter failed pipeline steps."""

from typing import Literal

from onolys_api import constants as c
from onolys_api.constants import (
    SESSION_AWAITING_INPUT,
    SESSION_FAILED,
    SESSION_REPORT_READY,
    SESSION_RUNNING,
)
from onolys_api.data import paths
from onolys_api.data.models import RunDoc, StepRecord, error_status_fields, retry_allowed, utcnow
from onolys_api.data.store import Db, NotFoundError, in_transaction, owned
from onolys_api.sessions.state import entry_fields
from onolys_api.usage.limits import LimitDefaults, decide_start

StartOutcome = Literal["started", "not_ready", "already", "daily_cap", "concurrent"]


def start_first_run(
    db: Db, uid: str, sid: str, run_id: str, date: str, defaults: LimitDefaults, max_active: int,
    code_version: str, start_progress: int,
) -> StartOutcome:  # fmt: skip
    sref = db.client.document(paths.session(sid))
    owned(sref, uid)
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    usage_ref = db.client.document(paths.usage(uid, date))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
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
        if sess.get("state") != SESSION_AWAITING_INPUT or not all(
            sess.get(f)
            for f in (
                "transcript_ready",
                "speaker_confirmed",
                "rating_submitted",
                "clinician_speaker",
            )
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
        user = user_ref.get(transaction=txn).to_dict() or {}
        usage = usage_ref.get(transaction=txn).to_dict() or {}
        latest = [s for s in newest.get(transaction=txn) if s.id != c.RATING_DRAFT_ID]
        now = utcnow()
        exempt = bool(sess.get("interview_id"))  # never counted
        units = sess.get("n_runs", 1)
        decided = decide_start(user, usage, defaults, max_active, exempt, units)
        if decided != "ok":
            outcome: StartOutcome = c.START_OUTCOME[decided]  # type: ignore[assignment]
            code = c.HELD_ERROR_CODE[outcome]
            txn.update(sref, {"error": {"code": code, "step": None}, "updated_at": now})
            txn.set(stref, {"error_code": code, "uid": uid, "updated_at": now}, merge=True)
            return outcome
        run = RunDoc(
            uid=uid, session_id=sid, run_id=run_id, n_runs=sess.get("n_runs", 1),
            preset=sess.get("preset"), rating_id=latest[0].id if latest else None,
            stt=sess.get("stt"), code_version=code_version, cap_date=date,
            change_goal=sess.get("change_goal") or "",
            clinician_speaker=sess["clinician_speaker"],
            language=transcript["language"], transcript_sha256=transcript["sha256"],
            counted=not exempt, units=units, coded_span=sess.get("coded_span"),
        )  # fmt: skip
        txn.create(run_ref, run.to_store())
        if not exempt:
            txn.set(
                usage_ref,
                {"uid": uid, "date": date, "runs": usage.get("runs", 0) + units},
                merge=True,
            )
        txn.set(user_ref, {"active_runs": user.get("active_runs", 0) + 1}, merge=True)
        txn.update(
            sref,
            {"first_run_id": run_id, "state": SESSION_RUNNING, "step": None, "error": None,
             "updated_at": now, "stage_started_at": now},
        )  # fmt: skip
        txn.set(
            stref,
            {"state": SESSION_RUNNING, "step": None, "error_code": None, "uid": uid,
             "progress": max(status.get("progress", 0), start_progress), "updated_at": now,
             **entry_fields(sess["state"], sess.get("stage_started_at"), status, SESSION_RUNNING,
                            None, now)},
            merge=True,
        )  # fmt: skip
        return "started"

    return in_transaction(db, txn_fn)


def start_run(
    db: Db, uid: str, sid: str, run_id: str, date: str, defaults: LimitDefaults, max_active: int,
    code_version: str, start_progress: int, allowed_states: tuple[str, ...],
    n_runs: int | None, preset: str | None, coded_span: dict | None = None,
    retry_max: int | None = None,
) -> StartOutcome:  # fmt: skip
    sref = db.client.document(paths.session(sid))
    owned(sref, uid)
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    usage_ref = db.client.document(paths.usage(uid, date))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))
    ratings = db.client.collection(paths.child_collection(sid, c.RATINGS_COLLECTION))
    newest = ratings.order_by("created_at", direction="DESCENDING").limit(1)

    def txn_fn(txn) -> StartOutcome:
        snap = sref.get(transaction=txn)
        sess = snap.to_dict() or {}
        if not snap.exists or sess.get("uid") != uid:
            raise NotFoundError()
        if sess.get("state") not in allowed_states or not (
            sess.get("transcript_ready")
            and sess.get("speaker_confirmed")
            and sess.get("clinician_speaker")
        ):
            return "not_ready"
        if retry_max is not None and not retry_allowed(sess, retry_max, "run"):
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
        user = user_ref.get(transaction=txn).to_dict() or {}
        usage = usage_ref.get(transaction=txn).to_dict() or {}
        latest = [s for s in newest.get(transaction=txn) if s.id != c.RATING_DRAFT_ID]
        # the free first run of an interview-linked session, same as start_first_run
        first = (
            (
                db.client.document(paths.child(sid, c.RUNS_COLLECTION, sess["first_run_id"]))
                .get(transaction=txn)
                .to_dict()
                or {}
            )
            if sess.get("first_run_id")
            else {}
        )
        if (
            sess.get("first_run_id")
            and (first or {}).get("transcript_sha256") != transcript["sha256"]
        ):
            return "not_ready"
        # Try again after a failed free run stays free: the free rating is owed
        exempt = (
            bool(sess.get("interview_id"))
            and (not sess.get("first_run_id")
                 or (sess.get("state") == SESSION_FAILED and first.get("counted") is False))
        )  # fmt: skip
        units = n_runs or sess.get("n_runs", 1)
        decided = decide_start(user, usage, defaults, max_active, exempt, units)
        if decided != "ok":
            return c.START_OUTCOME[decided]  # type: ignore[return-value]
        run = RunDoc(
            uid=uid, session_id=sid, run_id=run_id, n_runs=n_runs or sess.get("n_runs", 1),
            preset=preset or sess.get("preset"), rating_id=latest[0].id if latest else None,
            stt=sess.get("stt"), code_version=code_version, cap_date=date,
            change_goal=sess.get("change_goal") or "",
            clinician_speaker=sess["clinician_speaker"],
            language=transcript["language"], transcript_sha256=transcript["sha256"],
            counted=not exempt, units=units, coded_span=coded_span,
        )  # fmt: skip
        progress = (
            start_progress
            if sess["state"] in (SESSION_REPORT_READY, SESSION_FAILED)
            else max(status.get("progress", 0), start_progress)
        )
        now_ = utcnow()
        fields = {
            "state": SESSION_RUNNING,
            "step": None,
            "error": None,
            "updated_at": now_,
            "stage_started_at": now_,
        }
        if not sess.get("first_run_id"):
            fields["first_run_id"] = run_id
        if retry_max is not None:
            fields["retry_count"] = sess.get("retry_count", 0) + 1
        txn.create(run_ref, run.to_store())
        if not exempt:
            txn.set(
                usage_ref,
                {"uid": uid, "date": date, "runs": usage.get("runs", 0) + units},
                merge=True,
            )
        txn.set(user_ref, {"active_runs": user.get("active_runs", 0) + 1}, merge=True)
        txn.update(sref, fields)
        txn.set(
            stref,
            {"state": SESSION_RUNNING, "step": None, **error_status_fields(None, 0), "uid": uid,
             "progress": progress, "updated_at": fields["updated_at"],
             **entry_fields(sess["state"], sess.get("stage_started_at"), status, SESSION_RUNNING,
                            None, now_)},
            merge=True,
        )  # fmt: skip
        return "started"

    return in_transaction(db, txn_fn)


def retry_step(
    db: Db, uid: str, sid: str, step: str, to: str, max_retries: int, progress: int
) -> bool:
    sref = db.client.document(paths.session(sid))
    owned(sref, uid)
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))

    def txn_fn(txn) -> bool:
        snap = sref.get(transaction=txn)
        sess = snap.to_dict() or {}
        if not snap.exists or sess.get("uid") != uid:
            raise NotFoundError()
        if not retry_allowed(sess, max_retries, step):
            return False
        status_snap = owned(stref, uid, missing_ok=True, transaction=txn)
        status = status_snap.to_dict() if status_snap else {}
        now = utcnow()
        txn.update(sref, {
            "state": to, "step": step, "error": None,
            f"steps.{step}": StepRecord().model_dump(),
            "retry_count": sess.get("retry_count", 0) + 1,
            "updated_at": now, "stage_started_at": now,
        })  # fmt: skip
        txn.set(
            stref,
            {"state": to, "step": step, **error_status_fields(None, 0), "uid": uid,
             "progress": max(status.get("progress", 0), progress), "updated_at": now,
             **entry_fields(sess["state"], sess.get("stage_started_at"), status, to, step,
                            now)},
            merge=True,
        )  # fmt: skip
        return True

    return in_transaction(db, txn_fn)
