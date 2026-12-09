"""Shared upload helpers: errors, stored-upload reads, response shape."""

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Literal, NotRequired, TypedDict

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from onolys_api.external.firestore.store import in_transaction
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.access import owned_upload
from onolys_eval_backend.eval_group import read_record, update_record
from onolys_eval_backend.logs import emit


class UploadSpeaker(TypedDict):
    """Observed speaker label and sample turns that help identify the clinician."""
    speaker: str
    samples: list[str]


class UploadError(TypedDict):
    """Stable failure code and its registry message for an upload that could not proceed."""
    code: str
    message: str


class UploadResponse(TypedDict):
    """Progress and speaker choices for a transcript or recording upload."""
    upload_id: str
    status: Literal["awaiting_upload", "ready", "awaiting_speakers", "transcribing", "failed"]
    has_gold: bool
    speakers: list[UploadSpeaker]
    error: NotRequired[UploadError]


class UploadTarget(TypedDict):
    """Signed destination, HTTP method, and headers for a direct recording transfer."""
    url: str
    method: str
    headers: dict[str, str]


class AudioUploadResponse(UploadResponse):
    """New recording upload state paired with the signed target for transferring the file."""
    upload: UploadTarget


def utc_now():
    """Use a timezone-aware UTC clock for stored timestamps and transcription deadlines."""
    return datetime.now(UTC)


def error(code: ErrorCode, *, field: str | None = None, detail: str | None = None):
    """Raise the HTTP error of a registry code: its status and message come from the registry.

    `field` names the offending input in the response. `detail` is internal: it is logged,
    never sent.
    """
    if detail is not None:
        emit(
            logging.getLogger(__name__), "upload_rejected", logging.WARNING,
            status=code.http_status, error_code=code, detail=detail,
        )
    body = {"code": code.code, "message": code.message}
    if field is not None:
        body["field"] = field
    raise HTTPException(code.http_status, detail=body)


def failed_update(code: ErrorCode) -> dict:
    """Stored upload update for a failure: the code and its registry message."""
    stored: UploadError = {"code": code.code, "message": code.message}
    return {"status": "failed", "error": stored}


def bundle(request):
    """Find the application services shared by upload routes and background tasks."""
    return request.app.state.services


async def read_upload(request, upload_id):
    """Look up an upload off the event loop and reveal it only to its owner."""
    saved = await asyncio.to_thread(
        owned_upload, bundle(request).repository, upload_id, request.state.user_uid
    )
    if saved is None:
        error(ErrorCode.NOT_FOUND)
    return saved


async def discard_candidate(bucket, path):
    """Try to delete an unpublished transcript after a competing update wins."""
    # Only an unpublished, UUID-named candidate may be removed. Never remove a
    # published transcript: a run or concurrent reader may still reference it.
    delete = getattr(bucket, "delete", None)
    if delete is not None:
        try:
            await asyncio.to_thread(delete, path)
        except Exception:
            pass  # Best effort; cleanup must not turn a lost race into a user failure.


def response(upload_id, saved):
    """Expose progress, speaker samples, and any failure from the stored upload record."""
    data = {
        "upload_id": upload_id,
        "status": saved["status"],
        "has_gold": saved["has_gold"],
        "speakers": saved.get("speakers", []),
    }
    if saved.get("error"):
        data["error"] = saved["error"]
    return data


def install_error_handler(app):
    """Wrap coded HTTP errors under the error key used by upload clients."""
    @app.exception_handler(HTTPException)
    async def public_error(request, exc):
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


def read_json(blobs: BlobStore, key: str):
    """Decode the JSON payload stored at a bucket object key."""
    return json.loads(blobs.get_bytes(key))


def write_json(blobs: BlobStore, key: str, data) -> None:
    """Store UTF-8 JSON with the JSON media type and reject nonfinite numbers."""
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    blobs.put_bytes(key, encoded, content_type="application/json")


class UploadOps:
    """Mixed into the repository; uses its `db` and `uploads`."""

    def create_upload(self, upload_id, data):
        """Insert the initial state and reject a duplicate upload ID."""
        from google.api_core.exceptions import AlreadyExists

        try:
            self.uploads.document(upload_id).create(data)
        except AlreadyExists as exc:
            raise ValueError('Upload already exists') from exc

    def get_upload(self, upload_id):
        """Load raw upload state so callers can apply access or task checks."""
        return read_record(self.db, self.uploads.document(upload_id))

    def update_upload(self, upload_id, updates):
        """Patch the stored record without requiring a particular upload state."""
        update_record(self.db, self.uploads.document(upload_id), updates)

    def transition_upload(self, upload_id, expected, updates, *, match=None):
        """Atomically apply changes only if the status and supplied fields still match."""
        ref = self.uploads.document(upload_id)

        def apply(transaction):
            snapshot = ref.get(transaction=transaction)
            if not snapshot.exists:
                return False
            saved = snapshot.to_dict()
            if (saved['status'] != expected
                    or any(saved.get(key) != value for key, value in (match or {}).items())):
                return False
            transaction.update(ref, updates)
            return True

        return in_transaction(self.db, apply)
