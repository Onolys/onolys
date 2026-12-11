"""The `eval_runs/{id}` doc: one engine x one combo, the rollup record of a run.

Run refs are embedded (no units subcollection). The doc is bounded by `MAX_UNITS` cells x at
most `CELL_MAX_ATTEMPTS` attempts, which stays well under Firestore's 1 MiB document limit.
"""

from datetime import UTC, datetime, timedelta

from google.cloud.firestore import DELETE_FIELD
from onolys_api.external.firestore.doc import Doc
from onolys_api.external.firestore.store import (
    Db,
    NotFoundError,
    get_unowned_doc,
    in_transaction,
    load,
    query_unowned,
    update_unowned_doc,
)
from onolys_api.utils.error_codes import ErrorCode
from pydantic import ConfigDict

from onolys_eval_backend.access import owned_by
from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES,
    DELETE_MAX_ATTEMPTS,
    PREPARATION_CONFLICT_TTL_S,
    PREPARATION_MAX_ATTEMPTS,
    TERMINAL_RUN_STATES,
    ZERO_USAGE,
    ModelKind,
)
from onolys_eval_backend.errors import failed_update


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


def delete_attempt(run: dict) -> int:
    """Read the scheduled or last claimed deletion sequence."""
    return run.get("delete_n") or 1


def delete_limit(run: dict) -> int:
    """Read the attempt cap for this request, including an already booked attempt."""
    return run.get("delete_limit") or max(delete_attempt(run), DELETE_MAX_ATTEMPTS)


def delete_failed(run: dict) -> bool:
    """Distinguish a failed attempt with retries left from an exhausted deletion."""
    return (
        run.get("status") == "deleting"
        and bool(run.get("delete_error"))
        and delete_attempt(run) >= delete_limit(run)
    )


def pending_delete_attempt(run: dict, at: str) -> int | None:
    """Choose the next eligible sequence after a failed attempt or expired lease."""
    if run.get("status") != "deleting":
        return None
    lease_until = run.get("delete_lease_until")
    if lease_until and lease_until > at:
        return None
    attempt = delete_attempt(run) + bool(lease_until or run.get("delete_error"))
    return attempt if attempt <= delete_limit(run) else None


def _new_run_data(data):
    """Use Firestore's sortable creation timestamp."""
    saved = dict(data)
    if isinstance(saved.get("created_at"), str):
        saved["created_at"] = datetime.fromisoformat(saved["created_at"])
    return saved


class RunOps:
    """Mixed into the repository; uses its `db` and `runs`."""

    def create_group(self, run_id, data):
        """Insert a run with a sortable creation timestamp and reject an existing ID."""
        from google.api_core.exceptions import AlreadyExists

        try:
            self.runs.document(run_id).create(_new_run_data(data))
        except AlreadyExists as exc:
            raise ValueError('Run already exists') from exc

    def create_groups(self, docs):
        """Register all runs of a new launch atomically before returning their IDs."""
        batch = self.db.client.batch()
        for rid, doc in docs.items():
            batch.create(self.runs.document(rid), _new_run_data({**doc, "eval_run_id": rid}))
        batch.commit()

    def get_runs(self, run_ids):
        """Load the saved run settings for one launch in a batch read."""
        refs = [self.runs.document(rid) for rid in run_ids]
        return {snap.id: load(_Record, snap).model_dump(mode="json", exclude={"id"})
                for snap in self.db.client.get_all(refs) if snap.exists}

    def recent_preparation_conflict(self, request_key, at):
        """Find an exact duplicate already established by a recent preparation attempt."""
        page = query_unowned(
            self.db, self.runs.id, _Record,
            where=(("preparation_conflict.key", "==", request_key),),
            projection=("preparation_conflict",),
        )
        cutoff = datetime.fromisoformat(at) - timedelta(seconds=PREPARATION_CONFLICT_TTL_S)
        return sorted({
            key for doc in page.items
            if datetime.fromisoformat(doc.preparation_conflict["at"]) > cutoff
            for key in doc.preparation_conflict["dedupe_keys"]
        })

    def claim_preparation(self, launch_id, owner, at, until):
        """Take a bounded lease, fencing a task whose delivery expired."""
        ref = self.runs.document(launch_id)

        def claim(transaction):
            doc = ref.get(transaction=transaction).to_dict() or {}
            prep = doc.get("preparation")
            if not prep or prep.get("lease_until", "") > at:
                return None
            # A repeated worker crash is converted to a saved failure on the next delivery.
            attempt = min(prep["attempt"] + 1, PREPARATION_MAX_ATTEMPTS + 1)
            transaction.update(ref, {
                "preparation.owner": owner, "preparation.lease_until": until,
                "preparation.attempt": attempt,
            })
            return {**doc, "preparation": {**prep, "attempt": attempt}}

        return in_transaction(self.db, claim)

    def finish_preparation(self, launch_id, owner, *, updates=None, error=None):
        """Apply pinned inputs or a saved failure to every run under the current lease."""
        ref = self.runs.document(launch_id)

        def finish(transaction):
            leader = ref.get(transaction=transaction).to_dict() or {}
            prep = leader.get("preparation")
            if not prep or prep.get("owner") != owner:
                return []
            if updates is None and error is None:
                transaction.update(ref, {
                    "preparation.owner": DELETE_FIELD, "preparation.lease_until": DELETE_FIELD,
                })
                return []
            refs = [self.runs.document(rid) for rid in prep["run_ids"] if rid != launch_id]
            docs = {snap.id: snap.to_dict() for snap in self.db.client.get_all(
                refs, transaction=transaction) if snap.exists} if refs else {}
            docs[launch_id] = leader
            at = _utc_iso()
            code, conflicts = error, []
            if updates and not prep["request"]["allow_duplicates"]:
                keys = sorted({fields["dedupe_key"] for fields in updates.values()})
                if any(self.find_duplicate_runs(key, transaction=transaction) for key in keys):
                    code, conflicts = ErrorCode.CONFLICT, keys
            ready = []
            for rid in prep["run_ids"]:
                if (doc := docs.get(rid)) is None:
                    continue
                fields = {"preparation_id": DELETE_FIELD, "last_tick_at": at}
                if doc["cancel_requested"]:
                    fields.update(status="cancelled", finished_at=at,
                                  cancelled_units=doc["total_units"],
                                  completed_units=doc["total_units"])
                elif code is not None:
                    fields.update(failed_update(code), finished_at=at)
                else:
                    fields.update(updates[rid])
                    ready.append(rid)
                if rid == launch_id:
                    fields["preparation"] = DELETE_FIELD
                    if conflicts:
                        fields["preparation_conflict"] = {
                            "key": prep["request_key"], "at": at, "dedupe_keys": list(conflicts),
                        }
                transaction.update(self.runs.document(rid), fields)
            return ready

        return in_transaction(self.db, finish)

    def get_run(self, run_id):
        """Read the saved fields as JSON-ready data, or None if the run is missing."""
        return read_record(self.db, self.runs.document(run_id))

    def delete_run(self, run_id):
        """Remove the run's rollup document from Firestore."""
        self.runs.document(run_id).delete()

    def request_delete(self, run_id: str, uid: str, at: str) -> tuple[str | None, int | None]:
        """Atomically reserve a deletion for the owner, or acknowledge existing work."""
        ref = self.runs.document(run_id)

        def request(transaction):
            run = ref.get(transaction=transaction).to_dict() or {}
            if not owned_by(run, uid):
                return None, None
            status = run["status"]
            if status not in TERMINAL_RUN_STATES and not delete_failed(run):
                return status, None
            first = delete_attempt(run) + 1 if status == "deleting" else 1
            transaction.update(ref, {
                "status": "deleting", "delete_n": first,
                "delete_limit": first + DELETE_MAX_ATTEMPTS - 1,
                "delete_error": None, "delete_lease_until": None, "delete_updated_at": at,
            })
            return "deleting", first

        return in_transaction(self.db, request)

    def claim_delete(self, run_id: str, n: int, at: str, until: str) -> dict | None:
        """Lease the expected attempt so only one delivery can start it."""
        ref = self.runs.document(run_id)

        def claim(transaction):
            run = ref.get(transaction=transaction).to_dict() or {}
            if pending_delete_attempt(run, at) != n:
                return None
            # Keep the cap fixed as the sequence advances.
            transaction.update(ref, {
                "delete_n": n, "delete_limit": delete_limit(run), "delete_error": None,
                "delete_lease_until": until, "delete_updated_at": at,
            })
            return run

        return in_transaction(self.db, claim)

    def finish_delete(self, run_id: str, n: int, at: str, error_code: str | None = None,
                      *, expired_only: bool = False) -> bool:
        """Finish the claimed attempt if it still owns the deletion sequence."""
        ref = self.runs.document(run_id)

        def finish(transaction):
            run = ref.get(transaction=transaction).to_dict() or {}
            until = run.get("delete_lease_until")
            if run.get("status") != "deleting" or delete_attempt(run) != n or not until:
                return False
            if expired_only and until > at:
                return False
            if error_code is None:
                transaction.delete(ref)
            else:
                transaction.update(ref, {
                    "delete_error": error_code, "delete_lease_until": None, "delete_updated_at": at,
                })
            return True

        return in_transaction(self.db, finish)

    def find_duplicate_runs(self, dedupe_key: str, *, transaction=None) -> list[dict]:
        """Find active or completed runs with the same execution settings."""
        fields = ("combo_key", "engine", "status", "created_at", "engine_version")
        page = query_unowned(
            self.db, self.runs.id, _Record,
            where=(
                ("dedupe_key", "==", dedupe_key),
                ("status", "in", sorted({*ACTIVE_RUN_STATES, "done"})),
            ),
            projection=fields,
            transaction=transaction,
        )
        return [
            {"run_id": doc.id, **doc.model_dump(mode="json", include=set(fields))}
            for doc in page.items
        ]

    def list_runs(self, fields: tuple[str, ...]) -> dict[str, dict]:
        """Stream the run directory in newest-first order with only the requested fields."""
        result = query_unowned(
            self.db, self.runs.id, _Record,
            order=(("created_at", "DESCENDING"), ("__name__", "DESCENDING")),
            projection=fields,
        )
        return {
            doc.id: doc.model_dump(mode="json", exclude={"id"}) for doc in result.items
        }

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
