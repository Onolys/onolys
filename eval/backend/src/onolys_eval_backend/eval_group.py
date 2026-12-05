"""The `eval_runs/{id}` doc: one engine x one combo, the rollup record of a run.

Run refs are embedded (no units subcollection). The doc is bounded by `MAX_UNITS` cells x at
most `CELL_MAX_ATTEMPTS` attempts, which stays well under Firestore's 1 MiB document limit.
"""

from datetime import UTC, datetime

from onolys_api.external.firestore.doc import Doc
from onolys_api.external.firestore.store import (
    Db,
    NotFoundError,
    get_unowned_doc,
    in_transaction,
    query_unowned,
    update_unowned_doc,
)
from pydantic import ConfigDict

from onolys_eval_backend.access import can_read_run
from onolys_eval_backend.constants import ACTIVE_RUN_STATES, ZERO_USAGE, ModelKind, RunTask


class _Record(Doc):
    """Firestore document model that retains fields beyond the shared document metadata."""
    model_config = ConfigDict(extra="allow")


def _utc_iso():
    """Current UTC time in ISO format for cancellation timestamps."""
    return datetime.now(UTC).isoformat()


def read_record(db: Db, ref):
    """The stored document as a plain dict, or None when it does not exist."""
    try:
        return get_unowned_doc(db, ref.path, _Record).model_dump(mode="json", exclude={"id"})
    except NotFoundError:
        return None


def update_record(db: Db, ref, updates):
    """Apply a partial Firestore update and raise KeyError if the document is gone."""
    try:
        update_unowned_doc(db, ref.path, updates)
    except NotFoundError as exc:
        raise KeyError(ref.id) from exc


def session_entry(dataset_session_id: str, order: int, transcript_sha256: str) -> dict:
    """Pin the transcript hash for reruns and start the session at its first cell."""
    return {
        "dataset_session_id": dataset_session_id,
        "order": order,
        "transcript_sha256": transcript_sha256,  # pinned: rerun refuses a changed transcript
        "cursor": 0,
        "active_run_id": None,
        "state": "pending",
        "runs": [],  # [{run_id, combo_key, repeat, attempt, status}]
    }


def build_run_doc(
    *,
    name,
    description,
    input,  # noqa: A002
    created_by,
    created_at,
    launch_id,
    task: RunTask,
    engine,
    combo,
    combo_key,
    model_kind: ModelKind,
    route_snapshot,
    repeats,
    eval_git_sha,
    protocol_version,
    engine_version,
    engine_git_sha,
    change_goal,
    language,
    coded_span,
    sessions: dict,
    total_units: int,
) -> dict:
    """One run = one engine (or the detection task) x one combo. All units start `pending`."""
    doc = {
        "name": name,
        "description": description,
        "input": input,
        "created_by": created_by,
        "created_at": created_at,
        "status": "queued",
        "cancel_requested": False,
        "cancelled_at": None,
        "launch_id": launch_id,
        "task": task,
        "engine": engine,
        "combo": combo,
        "combo_key": combo_key,
        "model_kind": model_kind,
        "route_snapshot": route_snapshot,
        "repeats": repeats,
        "change_goal": change_goal,
        "language": language,
        "coded_span": coded_span,
        "eval_git_sha": eval_git_sha,
        "protocol_version": protocol_version,
        "engine_version": engine_version,
        "engine_git_sha": engine_git_sha,
        "session_count": len(sessions),
        "total_units": total_units,
        "completed_units": 0,
        "done_units": 0,
        "failed_units": 0,
        "cancelled_units": 0,
        "usage": {**ZERO_USAGE, "cost_usd": 0.0},
        "cost_usd_est": 0.0,
        "unpriced_units": 0,
        "tick_seq": 1,
        "last_tick_at": None,
        "cells_wait": {},
        "sessions": sessions,
    }
    return doc


class RunOps:
    """Mixed into the repository; uses its `db` and `runs`."""

    def create_group(self, run_id, data):
        """Insert a run with a sortable creation timestamp and reject an existing ID."""
        from google.api_core.exceptions import AlreadyExists

        try:
            saved = dict(data)
            if isinstance(saved.get("created_at"), str):
                saved["created_at"] = datetime.fromisoformat(saved["created_at"])
            self.runs.document(run_id).create(saved)
        except AlreadyExists as exc:
            raise ValueError('Run already exists') from exc

    def get_run(self, run_id):
        """Read the saved fields as JSON-ready data, or None if the run is missing."""
        return read_record(self.db, self.runs.document(run_id))

    def delete_run(self, run_id):
        """Remove the run's rollup document from Firestore."""
        self.runs.document(run_id).delete()

    def find_duplicate_runs(self, dedupe_key: str, uid: str) -> list[dict]:
        """Find visible queued, running or completed runs with the same execution settings."""
        fields = ("combo_key", "engine", "status", "created_at", "engine_version")
        page = query_unowned(
            self.db, self.runs.id, _Record,
            where=(
                ("dedupe_key", "==", dedupe_key),
                ("status", "in", sorted({*ACTIVE_RUN_STATES, "done"})),
            ),
            projection=(*fields, "owner_uid", "share_reference", "input"),
            visible=lambda doc: can_read_run(doc.model_extra, uid),
        )
        return [
            {"run_id": doc.id, **doc.model_dump(mode="json", include=set(fields))}
            for doc in page.items
        ]

    def list_runs_page(self, uid: str, limit=100, after=None):
        """Merge the owner's and shared reference results in one stable cursor order."""
        if limit < 1:
            raise ValueError("limit must be positive")
        cursor = None if after is None else {
            "created_at": after[0],
            "__name__": self.runs.document(after[1]),
        }
        candidates = {}
        for field, value in (("owner_uid", uid), ("share_reference", True)):
            page = query_unowned(
                self.db, self.runs.id, _Record,
                where=((field, "==", value),),
                order=(("created_at", "DESCENDING"), ("__name__", "DESCENDING")),
                limit=limit + 1, cursor=cursor,
                visible=lambda doc: can_read_run(doc.model_extra, uid),
            )
            candidates.update({doc.id: doc for doc in page.items})
        ordered = sorted(
            candidates.values(), key=lambda doc: (doc.model_extra["created_at"], doc.id),
            reverse=True,
        )
        return ({
            doc.id: doc.model_dump(mode="json", exclude={"id"}) for doc in ordered[:limit]
        }, len(ordered) > limit)

    def update_run(self, run_id, updates):
        """Patch the supplied fields on an existing run's rollup document."""
        update_record(self.db, self.runs.document(run_id), updates)

    def cancel_run(self, run_id, at=None):
        """Request cancellation for an active run and preserve its first cancellation time."""
        ref = self.runs.document(run_id)

        def cancel(transaction):
            snapshot = ref.get(transaction=transaction)
            if not snapshot.exists:
                return False
            run = snapshot.to_dict()
            if run.get('status') in ACTIVE_RUN_STATES:
                stamp = run.get('cancelled_at') or at or _utc_iso()
                transaction.update(ref, {'cancel_requested': True, 'cancelled_at': stamp})
            return True

        return in_transaction(self.db, cancel)

    def list_active_runs(self, limit: int = 100, cursor: str | None = None):
        """Page through active runs and deletions in document ID order for recovery."""
        return query_unowned(
            self.db, self.runs.id, _Record,
            where=(("status", "in", sorted({*ACTIVE_RUN_STATES, "deleting"})),),
            order=(("__name__", "ASCENDING"),), limit=limit, cursor=cursor,
        )
