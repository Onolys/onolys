"""Private blob storage, signed URLs and inline-or-blob JSON persistence."""

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from google.api_core.exceptions import NotFound

from onolys_api.config import Settings
from onolys_api.constants import LOCAL_ENVS, MAX_INLINE_BYTES, MAX_UPLOAD_BYTES, UPLOAD_URL_TTL_S
from onolys_api.data.models import BlobPointer

READ_URL_TTL_S = 5 * 60


class BlobNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class SignedUpload:
    url: str
    expires_at: datetime
    headers: dict[str, str]  # exactly what the client must send with the PUT
    method: str = "PUT"


class BlobStore(Protocol):
    @property
    def bucket(self) -> str: ...
    def uri(self, key: str) -> str: ...
    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None: ...
    def get_bytes(self, key: str) -> bytes: ...
    def download_to(self, key: str, dst: Path) -> None:
        """Stream an object to a local file (BlobNotFoundError if missing)."""
        ...

    def upload_from(self, key: str, src: Path, content_type: str) -> None: ...
    def move(self, src_key: str, dst_key: str) -> None:
        """Server-side copy then delete (BlobNotFoundError if `src_key` is missing)."""
        ...

    def exists(self, key: str) -> bool: ...
    def size(self, key: str) -> int | None: ...
    def delete(self, key: str) -> bool: ...
    def list_keys(self, prefix: str) -> list[str]: ...
    def delete_prefix(self, prefix: str) -> int: ...
    def signed_upload(
        self,
        key: str,
        content_type: str,
        max_bytes: int = MAX_UPLOAD_BYTES,
        expires_in: int = UPLOAD_URL_TTL_S,
    ) -> SignedUpload: ...
    def signed_read_url(self, key: str, expires_in: int = READ_URL_TTL_S) -> str: ...


def pack(blobs: BlobStore, key: str, payload: dict[str, Any]) -> BlobPointer | None:
    """Return None when `payload` fits inline; else store it at `key` and return the pointer."""
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    if len(data) <= MAX_INLINE_BYTES:
        return None
    blobs.put_bytes(key, data, "application/json")
    return BlobPointer(key=key, uri=blobs.uri(key), size_bytes=len(data))


def unpack(blobs: BlobStore, pointer: BlobPointer) -> dict[str, Any]:
    return json.loads(blobs.get_bytes(pointer.key))


_CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


class GcsBlobStore:
    def __init__(self, client: Any, bucket: str, signer_email: str | None = None) -> None:
        self._client = client
        self._bucket_name = bucket
        self._bucket = client.bucket(bucket)
        self._signer_email = signer_email
        self._signing_creds: Any = None

    @property
    def bucket(self) -> str:
        return self._bucket_name

    def uri(self, key: str) -> str:
        return f"gs://{self._bucket_name}/{key}"

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        self._bucket.blob(key).upload_from_string(data, content_type=content_type)

    def get_bytes(self, key: str) -> bytes:
        try:
            return self._bucket.blob(key).download_as_bytes()
        except NotFound:
            raise BlobNotFoundError(key) from None

    def download_to(self, key: str, dst: Path) -> None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._bucket.blob(key).download_to_filename(str(dst))
        except NotFound:
            raise BlobNotFoundError(key) from None

    def upload_from(self, key: str, src: Path, content_type: str) -> None:
        self._bucket.blob(key).upload_from_filename(str(src), content_type=content_type)

    def move(self, src_key: str, dst_key: str) -> None:
        src = self._bucket.blob(src_key)
        try:
            self._bucket.copy_blob(src, self._bucket, dst_key)
        except NotFound:
            raise BlobNotFoundError(src_key) from None
        src.delete()

    def exists(self, key: str) -> bool:
        return bool(self._bucket.blob(key).exists())

    def size(self, key: str) -> int | None:
        blob = self._bucket.get_blob(key)
        return None if blob is None else blob.size

    def delete(self, key: str) -> bool:
        try:
            self._bucket.blob(key).delete()
            return True
        except NotFound:
            return False

    def list_keys(self, prefix: str) -> list[str]:
        return sorted(b.name for b in self._client.list_blobs(self._bucket_name, prefix=prefix))

    def delete_prefix(self, prefix: str) -> int:
        n = 0
        for blob in list(self._client.list_blobs(self._bucket_name, prefix=prefix)):
            try:
                blob.delete()
                n += 1
            except NotFound:
                pass
        return n

    def _signing_kwargs(self) -> dict[str, Any]:
        if not self._signer_email:
            return {}
        import google.auth
        from google.auth.transport.requests import Request

        # IAM signBlob needs cloud-platform; the storage client's token is devstorage-only.
        if self._signing_creds is None:
            self._signing_creds, _ = google.auth.default(scopes=[_CLOUD_PLATFORM_SCOPE])
        creds = self._signing_creds
        if not creds.valid:  # first use or expired (metadata tokens last ~1h)
            creds.refresh(Request())
        return {"service_account_email": self._signer_email, "access_token": creds.token}

    def signed_upload(
        self,
        key: str,
        content_type: str,
        max_bytes: int = MAX_UPLOAD_BYTES,
        expires_in: int = UPLOAD_URL_TTL_S,
    ) -> SignedUpload:
        range_header = {"x-goog-content-length-range": f"0,{max_bytes}"}
        url = self._bucket.blob(key).generate_signed_url(
            version="v4",
            expiration=timedelta(seconds=expires_in),
            method="PUT",
            content_type=content_type,
            headers=range_header,
            **self._signing_kwargs(),
        )
        return SignedUpload(
            url=url,
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_in),
            headers={"Content-Type": content_type, **range_header},
        )

    def signed_read_url(self, key: str, expires_in: int = READ_URL_TTL_S) -> str:
        return self._bucket.blob(key).generate_signed_url(
            version="v4",
            expiration=timedelta(seconds=expires_in),
            method="GET",
            **self._signing_kwargs(),
        )


def build_blobs(settings: Settings) -> BlobStore:
    """Local/test: LocalBlobStore (dir from FAKE_BLOB_DIR, else a temp dir). Cloud: GCS."""
    from onolys_api.data.local_blobs import LocalBlobStore

    if settings.env in LOCAL_ENVS and not settings.audio_bucket:
        root = os.environ.get("FAKE_BLOB_DIR")
        base = os.environ.get("FAKE_BLOB_BASE_URL")  # where clients reach the local signed URLs
        kw = {"base_url": base} if base else {}
        return LocalBlobStore(root=None if not root else Path(root), **kw)
    from google.cloud import storage

    client = storage.Client(project=settings.gcp_project or None)
    signer = os.environ.get("BLOB_SIGNER_EMAIL") or None  # IAM signBlob on Cloud Run
    return GcsBlobStore(client, settings.audio_bucket, signer_email=signer)
