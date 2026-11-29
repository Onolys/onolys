"""Firestore-backed `Repo`. Uses the project default database and the emulator when
FIRESTORE_EMULATOR_HOST is set.

uid discipline: collection queries go through `_uid_query`; documents addressed by id go
through `_owned`; both raise `NotFoundError` on a foreign or missing document. A test greps this
file so no function queries without one of the helpers.
"""

import os
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

from google.cloud import firestore
from onolys_engine import Transcript

from onolys_api import constants as c
from onolys_api.config import Settings
from onolys_api.data import docs as doc_data
from onolys_api.data import paths
from onolys_api.data.models import (
    ApiKeyDoc,
    IdempotencyDoc,
    InterviewDoc,
    InterviewState,
    RatingDoc,
    RatingDraftDoc,
    RecordingDoc,
    ReportDoc,
    RunDoc,
    SessionDoc,
    SessionError,
    SessionStatusDoc,
    TranscriptDoc,
    UsageDoc,
    UserDoc,
)
from onolys_api.data.store import Db
from onolys_api.data.store import owned as _owned
from onolys_api.pipeline import reservations as pipeline_reservations
from onolys_api.repo.base import (
    CancelOutcome,
    ChildWrite,
    InterviewLinkOutcome,
    Page,
    SessionPlan,
    StartOutcome,
)
from onolys_api.sessions import deletion as session_deletion
from onolys_api.sessions import lifecycle as session_lifecycle
from onolys_api.sessions import publication as session_publication
from onolys_api.sessions import sweep as session_sweep
from onolys_api.storage.base import BlobStore
from onolys_api.tasks import claims as task_claims
from onolys_api.tasks.claims import Claim
from onolys_api.usage import charge as usage_charge
from onolys_api.usage.limits import (
    Kind,
    LimitDefaults,
    ReserveUsageOutcome,
)
from onolys_api.voice import interviews as interview_lifecycle


def make_firestore_client(settings: Settings) -> firestore.Client:
    emulator = bool(os.environ.get("FIRESTORE_EMULATOR_HOST"))
    kwargs: dict[str, Any] = {
        "project": settings.gcp_project or ("demo-onolys" if emulator else None),
    }
    if emulator:
        from google.auth.credentials import AnonymousCredentials

        kwargs["credentials"] = AnonymousCredentials()
    return firestore.Client(**kwargs)


class FirestoreRepo:
    def __init__(self, client: firestore.Client | Db, blobs: BlobStore | None = None) -> None:
        if isinstance(client, Db):
            self._db = client
        else:
            self._db = Db(client, blobs)
        self._client = self._db.client
        self._blobs = self._db.blobs

    # ---- ownership helpers (every id-addressed call starts here) ----

    def _top(self, name: str, doc_id: str):
        return self._client.document(paths.document(name, doc_id))

    def _child(self, parent, name: str, doc_id: str):
        return self._client.document(paths.document(name, doc_id, parent.path))

    def _children(self, parent, name: str):
        return self._client.collection(paths.collection(name, parent.path))

    def _owned_session(self, uid: str, sid: str, missing_ok: bool = False):
        ref = self._top(c.SESSIONS_COLLECTION, sid)
        return ref, _owned(ref, uid, missing_ok)

    def _owned_status(self, uid: str, sid: str, missing_ok: bool = False):
        ref = self._top(c.SESSION_STATUS_COLLECTION, sid)
        return ref, _owned(ref, uid, missing_ok)

    def _session_ref(self, uid: str, sid: str):
        return self._owned_session(uid, sid)[0]

    # ---- users ----

    def get_user(self, uid: str) -> UserDoc | None:
        return doc_data.get_user(self._db, uid)

    def ensure_user(self, uid: str) -> UserDoc:
        return doc_data.ensure_user(self._db, uid)

    # ---- sessions ----

    def create_session(
        self, uid: str, sid: str, session: SessionDoc, status: SessionStatusDoc
    ) -> None:
        return doc_data.create_session(self._db, uid, sid, session, status)

    def create_session_for_interview(
        self, uid: str, iid: str, sid: str, session: SessionDoc, status: SessionStatusDoc,
        draft: RatingDraftDoc,
    ) -> InterviewLinkOutcome:  # fmt: skip
        from onolys_api.sessions.creation import create_session_for_interview

        return create_session_for_interview(self._db, uid, iid, sid, session, status, draft)

    def get_session(self, uid: str, sid: str) -> SessionDoc:
        return doc_data.get_session(self._db, uid, sid)

    def get_status(self, uid: str, sid: str) -> SessionStatusDoc:
        return doc_data.get_status(self._db, uid, sid)

    def update_session(
        self, uid: str, sid: str, fields: dict[str, Any], status: dict[str, Any] | None = None
    ) -> None:
        return doc_data.update_session(self._db, uid, sid, fields, status)

    def transition_session(
        self, uid: str, sid: str, plan: SessionPlan, children: tuple[ChildWrite, ...] = ()
    ) -> None:
        return session_lifecycle.transition_session(self._db, uid, sid, plan, children)

    def publish_report(
        self, uid: str, sid: str, run_id: str, doc: ReportDoc, run_fields: dict[str, Any],
        plan_for: Callable[[int], SessionPlan], date: str | None,
    ) -> ReportDoc | None:  # fmt: skip
        return session_publication.publish_report(
            self._db, uid, sid, run_id, doc, run_fields, plan_for, date
        )

    def confirm_speaker(
        self, uid: str, sid: str, clinician: str, states: tuple[str, ...]
    ) -> Literal["written", "same", "conflict"]:
        return session_lifecycle.confirm_speaker(self._db, uid, sid, clinician, states)

    def list_sessions(
        self, uid: str, limit: int = 20, cursor: str | None = None
    ) -> Page[SessionDoc]:
        return doc_data.list_sessions(self._db, uid, limit, cursor)

    def fail_stale_session(
        self,
        uid: str,
        sid: str,
        state: str,
        before: datetime,
        error: SessionError | None,
        to: str = "failed",
        release_runs: bool = False,
    ) -> bool:
        return session_sweep.fail_stale_session(
            self._db, uid, sid, state, before, error, to, release_runs
        )

    def reconcile_active_runs(self, uid: str) -> int:
        return session_sweep.reconcile_active_runs(self._db, uid)

    def list_sessions_stuck(self, state: str, before: datetime, limit: int) -> list[SessionDoc]:
        from onolys_api.sessions.sweep_scan import list_sessions_stuck

        return list_sessions_stuck(self._db, state, before, limit)

    def list_uids_with_active_runs(self, limit: int) -> list[str]:
        from onolys_api.sessions.sweep_scan import list_uids_with_active_runs

        return list_uids_with_active_runs(self._db, limit)

    def delete_session(self, uid: str, sid: str) -> bool:
        return doc_data.delete_session(self._db, uid, sid)

    def discard_failed_upload(self, uid: str, sid: str, code: str) -> None:
        return session_deletion.discard_failed_upload(self._db, uid, sid, code)

    # ---- recordings ----

    def add_recording(self, uid: str, sid: str, rid: str, rec: RecordingDoc) -> None:
        return doc_data.add_recording(self._db, uid, sid, rid, rec)

    def list_recordings(self, uid: str, sid: str) -> list[RecordingDoc]:
        return doc_data.list_recordings(self._db, uid, sid)

    # ---- transcripts (large-object rule) ----

    def put_transcript(self, uid: str, sid: str, tid: str, transcript: Transcript) -> None:
        return doc_data.put_transcript(self._db, uid, sid, tid, transcript)

    def get_transcript(self, uid: str, sid: str, tid: str, resolve: bool = True) -> TranscriptDoc:
        return doc_data.get_transcript(self._db, uid, sid, tid, resolve)

    # ---- ratings ----

    def put_rating_revision(self, uid: str, sid: str, rating_id: str, doc: RatingDoc) -> None:
        return doc_data.put_rating_revision(self._db, uid, sid, rating_id, doc)

    def get_rating(self, uid: str, sid: str, rating_id: str) -> RatingDoc:
        return doc_data.get_rating(self._db, uid, sid, rating_id)

    def latest_rating(self, uid: str, sid: str) -> RatingDoc | None:
        return doc_data.latest_rating(self._db, uid, sid)

    def put_rating_draft(self, uid: str, sid: str, draft: RatingDraftDoc) -> None:
        return doc_data.put_rating_draft(self._db, uid, sid, draft)

    def get_rating_draft(self, uid: str, sid: str) -> RatingDraftDoc | None:
        return doc_data.get_rating_draft(self._db, uid, sid)

    # ---- runs ----

    def create_run(self, uid: str, sid: str, run_id: str, run: RunDoc) -> None:
        return doc_data.create_run(self._db, uid, sid, run_id, run)

    def get_run(self, uid: str, sid: str, run_id: str) -> RunDoc:
        return doc_data.get_run(self._db, uid, sid, run_id)

    def update_run(self, uid: str, sid: str, run_id: str, fields: dict[str, Any]) -> None:
        return doc_data.update_run(self._db, uid, sid, run_id, fields)

    def claim_step(self, uid: str, sid: str, step: str, now: datetime, lease_s: float) -> Claim:
        return task_claims.claim_step(self._db, uid, sid, step, now, lease_s)

    def claim_run(self, uid: str, sid: str, run_id: str, now: datetime, lease_s: float) -> Claim:
        return task_claims.claim_run(self._db, uid, sid, run_id, now, lease_s)

    def list_runs(self, uid: str, sid: str) -> list[RunDoc]:
        return doc_data.list_runs(self._db, uid, sid)

    def get_run_by_id(self, uid: str, run_id: str) -> RunDoc:
        return doc_data.get_run_by_id(self._db, uid, run_id)

    # ---- reports (large-object rule) ----

    def put_report(self, uid: str, sid: str, report_id: str, doc: ReportDoc) -> None:
        return doc_data.put_report(self._db, uid, sid, report_id, doc)

    def get_report(self, uid: str, sid: str, report_id: str, resolve: bool = True) -> ReportDoc:
        return doc_data.get_report(self._db, uid, sid, report_id, resolve)

    def get_report_by_version(
        self, uid: str, sid: str, version: int, resolve: bool = True
    ) -> ReportDoc:
        return doc_data.get_report_by_version(self._db, uid, sid, version, resolve)

    def list_reports(self, uid: str, sid: str) -> list[ReportDoc]:
        return doc_data.list_reports(self._db, uid, sid)

    # ---- api keys ----

    def get_api_key(self, keyid: str) -> ApiKeyDoc | None:
        return doc_data.lookup_api_key_for_auth(self._db, keyid)

    def create_api_key(self, uid: str, keyid: str, doc: ApiKeyDoc) -> None:
        return doc_data.create_api_key(self._db, uid, keyid, doc)

    def rotate_api_key(self, uid: str, keyid: str, doc: ApiKeyDoc, at: datetime) -> None:
        from onolys_api.auth.deps import rotate_api_key

        return rotate_api_key(self._db, uid, keyid, doc, at)

    def revoke_active_api_keys(self, uid: str, at: datetime) -> None:
        from onolys_api.auth.deps import revoke_active_api_keys

        return revoke_active_api_keys(self._db, uid, at)

    def active_api_key(self, uid: str) -> ApiKeyDoc | None:
        return doc_data.active_api_key(self._db, uid)

    def revoke_api_key(self, uid: str, keyid: str, at: datetime) -> None:
        return doc_data.revoke_api_key(self._db, uid, keyid, at)

    def mark_api_key_used(self, uid: str, keyid: str, at: datetime) -> None:
        return doc_data.mark_api_key_used(self._db, uid, keyid, at)

    # ---- usage + idempotency ----

    def get_usage(self, uid: str, date: str) -> UsageDoc:
        return doc_data.get_usage(self._db, uid, date)

    def add_usage(self, uid: str, date: str, runs: int = 0, tokens: int = 0) -> UsageDoc:
        return doc_data.add_usage(self._db, uid, date, runs, tokens)

    def reserve_usage(
        self, uid: str, kind: Kind, date: str, defaults: LimitDefaults, max_active: int
    ) -> ReserveUsageOutcome:
        return usage_charge.reserve_usage(self._db, uid, kind, date, defaults, max_active)

    def release_usage(self, uid: str, kind: Kind, date: str, refund: bool, units: int = 1) -> None:
        return usage_charge.release_usage(self._db, uid, kind, date, refund, units)

    def release_run_slot(
        self, uid: str, sid: str, run_id: str, refund: bool, date: str | None
    ) -> bool:
        return usage_charge.release_run_slot(self._db, uid, sid, run_id, refund, date)

    def cancel_session(
        self, uid: str, sid: str, date: str, defaults: LimitDefaults
    ) -> CancelOutcome:
        return session_lifecycle.cancel_session(self._db, uid, sid, date, defaults)

    def get_usage_doc(self, uid: str, date: str) -> UsageDoc:
        return doc_data.get_usage_doc(self._db, uid, date)

    def start_first_run(
        self, uid: str, sid: str, run_id: str, date: str, defaults: LimitDefaults, max_active: int,
        code_version: str, start_progress: int,
    ) -> StartOutcome:  # fmt: skip
        return pipeline_reservations.start_first_run(
            self._db, uid, sid, run_id, date, defaults, max_active, code_version, start_progress,
        )

    def start_run(
        self, uid: str, sid: str, run_id: str, date: str, defaults: LimitDefaults, max_active: int,
        code_version: str, start_progress: int, allowed_states: tuple[str, ...],
        n_runs: int | None, preset: str | None, coded_span: dict | None = None,
        retry_max: int | None = None,
    ) -> StartOutcome:  # fmt: skip
        return pipeline_reservations.start_run(
            self._db, uid, sid, run_id, date, defaults, max_active, code_version,
            start_progress, allowed_states, n_runs, preset, coded_span, retry_max,
        )

    def retry_step(
        self, uid: str, sid: str, step: str, to: str, max_retries: int, progress: int
    ) -> bool:
        return pipeline_reservations.retry_step(self._db, uid, sid, step, to, max_retries, progress)

    # ---- interviews ----

    def create_interview(self, uid: str, iid: str, doc: InterviewDoc) -> None:
        return doc_data.create_interview(self._db, uid, iid, doc)

    def create_interview_reserved(
        self, uid: str, iid: str, doc: InterviewDoc, defaults: LimitDefaults, max_active: int
    ) -> ReserveUsageOutcome | Literal["open_exists"]:
        return interview_lifecycle.create_interview_reserved(
            self._db, uid, iid, doc, defaults, max_active
        )

    def get_interview(self, uid: str, iid: str) -> InterviewDoc:
        return doc_data.get_interview(self._db, uid, iid)

    def list_open_interviews(self, uid: str) -> list[InterviewDoc]:
        return doc_data.list_open_interviews(self._db, uid)

    def transition_interview(
        self, uid: str, iid: str, from_states: tuple[InterviewState, ...],
        to_state: InterviewState, fields: dict[str, Any] | None = None,
        refund_rule: tuple[datetime, float] | tuple[datetime, float, int] | None = None,
    ) -> InterviewDoc | None:  # fmt: skip
        return interview_lifecycle.transition_interview(
            self._db, uid, iid, from_states, to_state, fields, refund_rule
        )

    def update_interview(self, uid: str, iid: str, fields: dict[str, Any]) -> None:
        return doc_data.update_interview(self._db, uid, iid, fields)

    def update_interview_if_conn(
        self, uid: str, iid: str, conn_id: str, fields: dict[str, Any]
    ) -> bool:
        return interview_lifecycle.update_interview_if_conn(self._db, uid, iid, conn_id, fields)

    def get_idempotency(self, uid: str, key: str) -> IdempotencyDoc | None:
        return doc_data.get_idempotency(self._db, uid, key)

    def put_idempotency(self, uid: str, key: str, doc: IdempotencyDoc) -> bool:
        return doc_data.put_idempotency(self._db, uid, key, doc)

    def delete_idempotency(self, uid: str, key: str) -> None:
        return doc_data.delete_idempotency(self._db, uid, key)
