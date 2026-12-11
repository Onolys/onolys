"""Eval-run read adapter for compare: group, cells, run docs, reports, transcripts, gold."""
import json
import re
from collections.abc import Sequence
from typing import Any

from onolys_api.external.gcs.blobs import BlobNotFoundError
from onolys_api.utils.error_codes import ErrorCode
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend import eval_view
from onolys_eval_backend.catalog import read_dataset
from onolys_eval_backend.compare.errors import CompareError, GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.constants import (
    GOLD_PREFIX,
    MAX_COMPARE_ATTEMPTS,
    MAX_UNITS,
)
from onolys_eval_backend.eval_sessions import (
    EvalSession,
    canonical_sha256,
    comparison_identity,
    session_set_hash,
)
from onolys_eval_backend.runs.responses import InputRef, SavedInputUnavailable
from onolys_eval_backend.runs.sources import saved_sessions


class ServiceEvalRunSource:
    """Eval-run read adapter; a fresh instance per request keeps its group snapshot isolated."""
    def __init__(
        self, services,
        max_runs: int = MAX_UNITS, max_attempts: int = MAX_COMPARE_ATTEMPTS,
    ):
        self.services = services
        self._selected: dict[str, dict] = {}
        self.max_runs, self.max_attempts = max_runs, max_attempts
        self._groups: dict[str, dict] = {}
        self._cells: dict[str, list[dict]] = {}
        self._sessions: dict[str, EvalSession] = {}

    def load_run_engines(self, run_ids: Sequence[str]) -> set[str]:
        """Check every run before the first projected cell or blob read and return its engine."""
        self._selected = {rid: self._read_run(rid) for rid in run_ids}
        self._sessions.clear()
        return {doc["engine"] for doc in self._selected.values()}

    def _read_run(self, run_id: str) -> dict:
        """Resolve an existing run for the allowlisted request."""
        doc = self.services.repository.get_run(run_id)
        if doc is None:
            raise SourceNotFound(run_id)
        return doc

    def eval_run(self, eval_run_id: str) -> dict[str, Any]:
        """Check the saved session set and pin the run data used by later reads in this request."""
        doc = self._selected.get(eval_run_id) or self._read_run(eval_run_id)
        sessions_raw = doc.get("sessions") or {}
        if not sessions_raw and doc["session_set_hash"] == "":
            raise CompareError(
                ErrorCode.INVALID_STATE, f"run {eval_run_id} has no prepared inputs",
            )
        planned = len(sessions_raw) * doc["repeats"]
        attempts = sum(len(s.get("runs") or []) for s in sessions_raw.values())
        if planned > self.max_runs or attempts > self.max_attempts:
            raise ReadLimitExceeded(eval_run_id)
        try:
            ref = InputRef.model_validate(doc["input"])
            missing = sessions_raw.keys() - self._sessions.keys()
            if missing:
                self._sessions.update(self.services.repository.get_sessions(sorted(missing)))
            pinned = saved_sessions(ref, sessions_raw, self._sessions)
        except (SavedInputUnavailable, ValueError) as exc:
            raise CompareError(
                ErrorCode.INVALID_PARAMETERS,
                f"run {eval_run_id} no longer matches its saved input sessions",
            ) from exc
        set_hash = session_set_hash(pinned)
        if set_hash != doc["session_set_hash"]:
            raise CompareError(
                ErrorCode.INVALID_PARAMETERS,
                f"run {eval_run_id} session set hash differs from its saved sessions",
            )
        self._groups[eval_run_id] = doc
        self._cells.pop(eval_run_id, None)
        self._sessions.update((session.sid, session) for session in pinned)
        sessions = [{"session_id": session.sid, "dataset_session_id": session.dataset_session_id,
                     "gold_sha256": session.gold_ref.sha256 if session.gold_ref else None,
                     "identity": canonical_sha256(comparison_identity(session)),
                     "transcript_sha256": session.transcript_ref.sha256}
                    for session in pinned]
        model = doc["route_snapshot"]["route"]["litellm_id"]
        combo = {**doc["combo"], "combo_key": eval_run_id, "litellm_id": model,
                 "provider": model.split("/")[0],
                 **{key: doc[key] for key in (
                     "engine", "engine_version", "status", "failed_units")}}
        keys = ("status", "session_count", "repeats", "cancelled_at")
        return {**{key: doc[key] for key in keys},
                "name": doc.get("name"), "dataset_id": ref.dataset_id, "upload_id": ref.upload_id,
                "sessions": sessions, "combo": combo,
                "progress": {key: doc[key] for key in ("done_units", "total_units")}}

    def cells(self, eval_run_id: str) -> list[dict[str, Any]]:
        """Project planned cells and saved attempts once per run snapshot for this request."""
        if eval_run_id not in self._groups:
            self.eval_run(eval_run_id)
        if eval_run_id not in self._cells:
            self._cells[eval_run_id] = [
                {**c, "combo_key": eval_run_id}
                for c in eval_view.list_cells(
                    self.services, eval_run_id, self._groups[eval_run_id],
                    sessions=self._sessions)]
        return self._cells[eval_run_id]

    def _session(self, sid):
        """Prefer the request's pinned session and signal when the repository cannot supply it."""
        session = self._sessions.get(sid) or self.services.repository.get_session(sid)
        if session is None:
            raise SourceNotFound(sid)
        return session

    def run_doc(self, sid: str, run_id: str) -> dict[str, Any]:
        """Read a loaded run's cell with its pinned transcript hash and coding inputs."""
        cell = self.services.repository.get_cell(run_id)
        if cell is None or cell.sid != sid or cell.eval_run_id not in self._groups:
            raise SourceNotFound(run_id)
        session = self._session(sid)
        return {
            **cell.model_dump(mode="json"),
            "transcript_sha256": self._groups[cell.eval_run_id]["sessions"][sid][
                "transcript_sha256"],
            "coded_span": session.coded_span.model_dump() if session.coded_span else None,
            "clinician_speaker": session.clinician_speaker,
        }

    def report(self, sid: str, run_id: str) -> dict[str, Any]:
        """Read a report after confirming the cell belongs to the loaded run and session."""
        self.run_doc(sid, run_id)
        try:
            report = self.services.repository.get_report(run_id)
        except BlobNotFoundError as exc:
            raise SourceNotFound(run_id) from exc
        if report is None:
            raise SourceNotFound(run_id)
        return {"report": report}

    def detection_verdict(self, cell: dict) -> bool | None:
        """Read a verdict from the authorized cell projection, fetching only overflow blobs."""
        overflow_cell = cell.get("detection_overflow_cell")
        if overflow_cell is None:
            return cell.get("detection_verdict")
        try:
            return eval_view.detection_verdict(self.services.repository.get_report(overflow_cell))
        except (BlobNotFoundError, ValueError):
            return None

    def transcript(self, sid: str) -> dict[str, Any]:
        """Read the session's stored transcript and hash its current content for verification."""
        session = self._session(sid)
        try:
            data = json.loads(self.services.blobs.get_bytes(session.transcript_ref.path))
        except BlobNotFoundError as exc:
            raise SourceNotFound(sid) from exc
        return {"sha256": canonical_sha256(data), "transcript": data}

    def dataset_info(self, dataset_id: str | None) -> dict[str, Any]:
        """Coverage and notes from the uploaded manifest; unknown when it cannot be read."""
        unknown = {"label_coverage": None, "dataset_notes": []}
        if not dataset_id:
            return unknown
        try:
            manifest = read_dataset(self.services.datasets, dataset_id)
        except (BlobNotFoundError, ValueError):  # absent or invalid: unknown, never guessed
            return unknown
        coverage = manifest.label_coverage
        return {"label_coverage": None if coverage is None else coverage.model_dump(),
                "dataset_notes": list(manifest.dataset_notes)}

    def gold(self, sha256: str) -> dict[str, Any]:
        """Read human labels by their pinned content hash after validating the blob key."""
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise GoldHashMismatch(sha256)
        try:
            return json.loads(self.services.blobs.get_bytes(f"{GOLD_PREFIX}/{sha256}.json"))
        except BlobNotFoundError as exc:
            raise SourceNotFound(sha256) from exc
