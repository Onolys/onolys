"""Shared upload helpers: errors, stored-upload reads, response shape."""

import asyncio
import json
from datetime import UTC, datetime
from typing import Literal, NotRequired, TypedDict

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from onolys_api.external.firestore.store import in_transaction
from onolys_api.external.gcs.blobs import BlobStore

from onolys_eval_backend.access import owned_upload
from onolys_eval_backend.eval_group import read_record, update_record


class UploadSpeaker(TypedDict):
    speaker: str
    samples: list[str]


class UploadError(TypedDict):
    code: str
    message: str


class UploadResponse(TypedDict):
    upload_id: str
    status: Literal["awaiting_upload", "ready", "awaiting_speakers", "transcribing", "failed"]
    has_gold: bool
    speakers: list[UploadSpeaker]
    error: NotRequired[UploadError]


class UploadTarget(TypedDict):
    url: str
    method: str
    headers: dict[str, str]


class AudioUploadResponse(UploadResponse):
    upload: UploadTarget


def utc_now():
    return datetime.now(UTC)


def error(status, code, message):
    raise HTTPException(status, detail={"code": code, "message": message})


def bundle(request):
    return request.app.state.services


async def read_upload(request, upload_id):
    saved = await asyncio.to_thread(
        owned_upload, bundle(request).repository, upload_id, request.state.user_uid
    )
    if saved is None:
        error(404, "not_found", "Upload not found.")
    return saved


async def discard_candidate(bucket, path):
    # Only an unpublished, UUID-named candidate may be removed. Never remove a
    # published transcript: a run or concurrent reader may still reference it.
    delete = getattr(bucket, "delete", None)
    if delete is not None:
        try:
            await asyncio.to_thread(delete, path)
        except Exception:
            pass  # Best effort; cleanup must not turn a lost race into a user failure.


def response(upload_id, saved):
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
    @app.exception_handler(HTTPException)
    async def public_error(request, exc):
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


def read_json(blobs: BlobStore, key: str):
    return json.loads(blobs.get_bytes(key))


def write_json(blobs: BlobStore, key: str, data) -> None:
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    blobs.put_bytes(key, encoded, content_type="application/json")


class UploadOps:
    """Mixed into the repository; uses its `db` and `uploads`."""

    def create_upload(self, upload_id, data):
        from google.api_core.exceptions import AlreadyExists

        try:
            self.uploads.document(upload_id).create(data)
        except AlreadyExists as exc:
            raise ValueError('Upload already exists') from exc

    def get_upload(self, upload_id):
        return read_record(self.db, self.uploads.document(upload_id))

    def update_upload(self, upload_id, updates):
        update_record(self.db, self.uploads.document(upload_id), updates)

    def transition_upload(self, upload_id, expected, updates, *, match=None):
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
