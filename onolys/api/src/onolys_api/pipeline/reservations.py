"""Atomically reserve a run slot and re-enter failed pipeline steps."""

from dataclasses import dataclass
from typing import Literal

from google.cloud.firestore_v1 import FieldFilter

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions.models import StepRecord, error_status_fields, retry_allowed
from onolys_api.sessions.state import entry_fields
from onolys_api.usage import charge as usage_charge
from onolys_api.usage.limits import LimitDefaults, decide_start, utc_month
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import (
    SESSION_AWAITING_INPUT,
    SESSION_FAILED,
    SESSION_QUEUED,
    SESSION_REPORT_READY,
    SESSION_RUNNING,
)

StartOutcome = Literal["started", "queued", "not_ready", "already", "concurrent"]


@dataclass(frozen=True)
class StartPolicy:
    """What differs between the automatic first run and a manual rerun or retry."""

    first_run: bool = False  # the session's first run: needs a submitted rating, records a hold
    allowed_states: tuple[str, ...] = (SESSION_AWAITING_INPUT,)
    n_runs: int | None = None  # None: the session's
    preset: str | None = None  # None: the session's
    coded_span: dict | None = None  # a first run always takes the session's
    retry_max: int | None = None  # set: this run is a retry (counted against the retry cap)
    charge: LimitDefaults | None = None  # set: charge the run's units in this transaction


FIRST_RUN = StartPolicy(first_run=True)

_READY_FIELDS = ("transcript_ready", "speaker_confirmed", "clinician_speaker")


def start_run(
    db: Db, uid: str, sid: str, run_id: str, max_active: int,
    code_version: str, start_progress: int, policy: StartPolicy,
) -> StartOutcome:  # fmt: skip
    """The one transaction that reserves a run: checks, `active_runs` slot, run doc, `running`
    transition. A first run or retry that cannot start (no free slot, or an older session of the
    user is already `queued`) is written `queued` and returns "queued"; a first run is not
    charged, a retry is charged and counted then (and keeps its run inputs on the session). The
    run's units are charged at submit; here a retry re-charges them when a refund released them,
    and a run bigger than the held charge pays the difference (429
    `monthly_cap_reached` writes nothing)."""
    sref = db.client.document(paths.session(sid))
    owned(sref, uid)
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))
    ratings = db.client.collection(paths.child_collection(sid, c.RATINGS_COLLECTION))
    newest = ratings.order_by("created_at", direction="DESCENDING").limit(1)
    required = (*_READY_FIELDS, "rating_submitted") if policy.first_run else _READY_FIELDS
    oldest = (
        db.client.collection(c.SESSIONS_COLLECTION)
        .where(filter=FieldFilter("uid", "==", uid))
        .where(filter=FieldFilter("state", "==", SESSION_QUEUED))
        .order_by("stage_started_at")
        .limit(1)
    )
    month = utc_month()

    def txn_fn(txn) -> StartOutcome:
        snap = sref.get(transaction=txn)
        sess = snap.to_dict() or {}
        if not snap.exists or sess.get("uid") != uid:
            raise NotFoundError()
        if policy.first_run and sess.get("first_run_id"):
            return "already"
        if sess.get("state") not in policy.allowed_states or not all(
            sess.get(f) for f in required
        ):
            return "not_ready"
        if policy.retry_max is not None and not retry_allowed(sess, policy.retry_max, "run"):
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
        latest = [s for s in newest.get(transaction=txn) if s.id != c.RATING_DRAFT_ID]
        # a rerun keeps the transcript the first run was reserved on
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
        if sess.get("first_run_id") and first.get("transcript_sha256") != transcript["sha256"]:
            return "not_ready"
        units = policy.n_runs or sess.get("n_runs", 1)
        now = utcnow()
        # a retry re-charges a refunded run; a manual run only tops up a held charge
        charged = policy.charge and (
            policy.retry_max is not None or usage_charge.charge_counted(sess.get("charge"))
        )
        usage_ref, usage = (
            usage_charge.read_charge_usage(db, txn, uid, usage_charge.charge_month(sess, month))
            if charged else (None, {})
        )
        busy = decide_start(user, max_active) != "ok"
        queues = policy.first_run or policy.retry_max is not None
        waiting = [w.id for w in oldest.get(transaction=txn)]
        if queues and not busy:  # FIFO: never jump an older waiting session
            busy = bool(waiting)
        if sess["state"] == SESSION_QUEUED and (busy or (waiting and waiting[0] != sid)):
            return "queued"  # still waiting its turn: nothing to write
        if busy and queues:
            queued = {
                "state": SESSION_QUEUED, "error": None, "updated_at": now, "stage_started_at": now,
            }
            if policy.retry_max is not None:
                # a busy retry is paid and counted now; it keeps its run inputs so the later start
                # is a plain one (no second charge, no second count)
                usage_charge.charge_in_transaction(
                    txn, sref, sess, usage_ref, usage, user, uid, month, units, policy.charge
                )
                queued |= {
                    "retry_count": sess.get("retry_count", 0) + 1, "n_runs": units,
                    "preset": policy.preset or sess.get("preset"), "coded_span": policy.coded_span,
                }
            txn.update(sref, queued)
            txn.set(
                stref,
                {"state": SESSION_QUEUED, "step": None, **error_status_fields(None, 0),
                 "uid": uid, "updated_at": now,
                 "progress": max(status.get("progress", 0), c.STATE_PROGRESS[SESSION_QUEUED]),
                 **entry_fields(sess["state"], sess.get("stage_started_at"), status,
                                SESSION_QUEUED, None, now)},
                merge=True,
            )  # fmt: skip
            return "queued"
        if busy:
            return "concurrent"
        if charged:
            usage_charge.charge_in_transaction(
                txn, sref, sess, usage_ref, usage, user, uid, month, units, policy.charge
            )
        run = RunDoc(
            uid=uid, session_id=sid, run_id=run_id, n_runs=units,
            preset=policy.preset or sess.get("preset"), rating_id=latest[0].id if latest else None,
            stt=sess.get("stt"), code_version=code_version,
            change_goal=sess.get("change_goal") or "",
            clinician_speaker=sess["clinician_speaker"],
            language=transcript["language"], transcript_sha256=transcript["sha256"],
            coded_span=(
                sess.get("coded_span")
                if policy.first_run or sess["state"] == SESSION_QUEUED
                else policy.coded_span
            ),
        )  # fmt: skip
        progress = (
            start_progress
            if sess["state"] in (SESSION_REPORT_READY, SESSION_FAILED)
            else max(status.get("progress", 0), start_progress)
        )
        fields = {
            "state": SESSION_RUNNING,
            "step": None,
            "error": None,
            "updated_at": now,
            "stage_started_at": now,
        }
        if not sess.get("first_run_id"):
            fields["first_run_id"] = run_id
        if policy.retry_max is not None:
            fields["retry_count"] = sess.get("retry_count", 0) + 1
        txn.create(run_ref, run.to_store())
        txn.set(user_ref, {"active_runs": user.get("active_runs", 0) + 1}, merge=True)
        txn.update(sref, fields)
        txn.set(
            stref,
            {"state": SESSION_RUNNING, "step": None, **error_status_fields(None, 0), "uid": uid,
             "progress": progress, "updated_at": now,
             **entry_fields(sess["state"], sess.get("stage_started_at"), status, SESSION_RUNNING,
                            None, now)},
            merge=True,
        )  # fmt: skip
        return "started"

    return in_transaction(db, txn_fn)


def retry_step(
    db: Db, uid: str, sid: str, step: str, to: str, max_retries: int, progress: int,
    charge: LimitDefaults | None = None,
) -> bool:
    """Reset the failed stage and increment the retry count if the session still qualifies.
    `charge` re-charges the month in the same transaction (a refunded failure); over the cap
    raises 429 `monthly_cap_reached` and writes nothing."""
    sref = db.client.document(paths.session(sid))
    owned(sref, uid)
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    month = utc_month()

    def txn_fn(txn) -> bool:
        snap = sref.get(transaction=txn)
        sess = snap.to_dict() or {}
        if not snap.exists or sess.get("uid") != uid:
            raise NotFoundError()
        if not retry_allowed(sess, max_retries, step):
            return False
        status_snap = owned(stref, uid, missing_ok=True, transaction=txn)
        status = status_snap.to_dict() if status_snap else {}
        if charge:
            user = user_ref.get(transaction=txn).to_dict() or {}
            usage_ref, usage = usage_charge.read_charge_usage(
                db, txn, uid, usage_charge.charge_month(sess, month)
            )
            usage_charge.charge_in_transaction(
                txn, sref, sess, usage_ref, usage, user, uid, month, sess.get("n_runs", 1), charge
            )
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
