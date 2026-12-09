"""Atomically reserve a run slot."""

from dataclasses import dataclass
from typing import Literal

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions.models import error_status_fields
from onolys_api.sessions.state import entry_fields
from onolys_api.usage import charge as usage_charge
from onolys_api.usage.limits import LimitDefaults, utc_month
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import (
    SESSION_AWAITING_INPUT,
    SESSION_FAILED,
    SESSION_REPORT_READY,
    SESSION_RUNNING,
)

StartOutcome = Literal["started", "not_ready", "already"]


@dataclass(frozen=True)
class StartPolicy:
    """What differs between the automatic first run and a manual rerun."""

    first_run: bool = False  # the session's first run: needs a submitted rating, records a hold
    allowed_states: tuple[str, ...] = (SESSION_AWAITING_INPUT,)
    n_runs: int | None = None  # None: the session's
    preset: str | None = None  # None: the session's
    coded_span: dict | None = None  # a first run always takes the session's
    charge: LimitDefaults | None = None  # set: charge the run's units in this transaction


FIRST_RUN = StartPolicy(first_run=True)

_READY_FIELDS = ("transcript_ready", "speaker_confirmed", "clinician_speaker")


def start_run(
    db: Db, uid: str, sid: str, run_id: str,
    code_version: str, start_progress: int, policy: StartPolicy,
) -> StartOutcome:  # fmt: skip
    """The one transaction that reserves a run: checks, run doc, `running`
    transition. The run's units are charged at submit; here a run bigger than the held charge
    pays the difference (429 `monthly_cap_reached` writes nothing)."""
    sref = db.client.document(paths.session(sid))
    owned(sref, uid)
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))
    ratings = db.client.collection(paths.child_collection(sid, c.RATINGS_COLLECTION))
    newest = ratings.order_by("created_at", direction="DESCENDING").limit(1)
    required = (*_READY_FIELDS, "rating_submitted") if policy.first_run else _READY_FIELDS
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
        # a manual run only tops up a held charge
        charged = policy.charge and usage_charge.charge_counted(sess.get("charge"))
        usage_ref, usage = (
            usage_charge.read_charge_usage(db, txn, uid, usage_charge.charge_month(sess, month))
            if charged else (None, {})
        )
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
            coded_span=sess.get("coded_span") if policy.first_run else policy.coded_span,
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
        txn.create(run_ref, run.to_store())
        txn.update(sref, fields)
        txn.set(
            stref,
            {"state": SESSION_RUNNING, "step": None, **error_status_fields(None), "uid": uid,
             "progress": progress, "updated_at": now,
             **entry_fields(sess["state"], sess.get("stage_started_at"), status, SESSION_RUNNING,
                            None, now)},
            merge=True,
        )  # fmt: skip
        return "started"

    return in_transaction(db, txn_fn)
