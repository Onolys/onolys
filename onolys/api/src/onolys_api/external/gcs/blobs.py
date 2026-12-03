"""Private blob storage, signed URLs and inline-or-blob JSON persistence."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from google.api_core.exceptions import NotFound, RequestRangeNotSatisfiable

from onolys_api.external.firestore.doc import BlobPointer
from onolys_api.utils.constants import (
    MAX_INLINE_BYTES,
    MAX_UPLOAD_BYTES,
    READ_URL_TTL_S,
    UPLOAD_URL_TTL_S,
)


class BlobNotFoundError(Exception):
    """An object read failed because its storage key is missing."""
    pass


@dataclass(frozen=True)
class SignedUpload:
    """Everything a client needs for a temporary PUT, including the exact headers to send."""
    url: str
    expires_at: datetime
    headers: dict[str, str]  # exactly what the client must send with the PUT
    method: str = "PUT"


class BlobStore(Protocol):
    """Storage interface for private objects and temporary access links."""
    @property
    def bucket(self) -> str:
        """Name of the container that holds the objects."""
        ...
    def uri(self, key: str) -> str:
        """Canonical gs:// address for a key, suitable for saving in a pointer."""
        ...
    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        """Write an in-memory payload with its media type."""
        ...
    def get_bytes(self, key: str) -> bytes:
        """Read the whole object into memory or raise if the key is missing."""
        ...
    def read_range(self, key: str, start: int, length: int) -> bytes:
        """Up to `length` bytes from `start`; fewer past EOF.

        BlobNotFoundError if missing, even when `length` <= 0.
        """
        ...

    def download_to(self, key: str, dst: Path) -> None:
        """Stream an object to a local file (BlobNotFoundError if missing)."""
        ...

    def upload_from(self, key: str, src: Path, content_type: str) -> None:
        """Copy an object from disk and supply its media type to the backend."""
        ...
    def exists(self, key: str) -> bool:
        """Check whether the backend has an object at the key."""
        ...
    def size(self, key: str) -> int | None:
        """Object length in bytes, with None marking a missing object."""
        ...
    def delete(self, key: str) -> bool:
        """Remove one object and report whether it was present."""
        ...
    def list_keys(self, prefix: str) -> list[str]:
        """Find objects by key prefix and return their names in sorted order."""
        ...
    def delete_prefix(self, prefix: str) -> int:
        """Remove objects whose keys start with the supplied string and report a count."""
        ...
    def signed_upload(
        self,
        key: str,
        content_type: str,
        max_bytes: int = MAX_UPLOAD_BYTES,
        expires_in: int = UPLOAD_URL_TTL_S,
        *, min_bytes: int = 0, create_only: bool = False,
    ) -> SignedUpload:
        """Issue a temporary PUT with byte limits and an option to reject overwrites."""
        ...
    def signed_read_url(self, key: str, expires_in: int = READ_URL_TTL_S) -> str:
        """Issue a temporary GET link for direct access to a private object."""
        ...


def _upload_headers(max_bytes: int, min_bytes: int, create_only: bool) -> dict[str, str]:
    """Validate byte limits and set GCS headers for those limits and optional create-only writes."""
    if not 0 <= min_bytes <= max_bytes:
        raise ValueError("Invalid upload size range")
    headers = {"x-goog-content-length-range": f"{min_bytes},{max_bytes}"}
    if create_only:
        headers["x-goog-if-generation-match"] = "0"
    return headers


def pack(blobs: BlobStore, key: str, payload: dict[str, Any]) -> BlobPointer | None:
    """Return None when `payload` fits inline; else store it at `key` and return the pointer."""
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    if len(data) <= MAX_INLINE_BYTES:
        return None
    blobs.put_bytes(key, data, "application/json")
    return BlobPointer(key=key, uri=blobs.uri(key), size_bytes=len(data))


def drop(blobs: BlobStore, pointer: BlobPointer | None) -> None:
    """Delete the blob a pointer names (a no-op without one): the one pointer removal."""
    if pointer is not None:
        blobs.delete(pointer.key)


def unpack(blobs: BlobStore, pointer: BlobPointer) -> dict[str, Any]:
    """Read the JSON object named by a stored pointer."""
    return json.loads(blobs.get_bytes(pointer.key))


_CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


class GcsBlobStore:
    """Writes private objects to Cloud Storage and issues V4 links for temporary access."""
    def __init__(self, client: Any, bucket: str, signer_email: str | None = None) -> None:
        self.client = client
        self._bucket_name = bucket
        self._bucket = client.bucket(bucket)
        self._signer_email = signer_email
        self._signing_creds: Any = None

    @property
    def bucket(self) -> str:
        """Configured Cloud Storage container name used in object addresses."""
        return self._bucket_name

    def uri(self, key: str) -> str:
        """Compose the gs:// address for a Cloud Storage object without fetching it."""
        return f"gs://{self._bucket_name}/{key}"

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        """Upload an in-memory payload with its media type."""
        self._bucket.blob(key).upload_from_string(data, content_type=content_type)

    def get_bytes(self, key: str) -> bytes:
        """Download the entire object and translate a missing key to the storage error."""
        try:
            return self._bucket.blob(key).download_as_bytes()
        except NotFound:
            raise BlobNotFoundError(key) from None

    def read_range(self, key: str, start: int, length: int) -> bytes:
        """Request a byte slice from GCS and return empty data at or beyond the end."""
        blob = self._bucket.blob(key)
        if length <= 0:
            if not blob.exists():
                raise BlobNotFoundError(key)
            return b""
        try:
            return blob.download_as_bytes(start=start, end=start + length - 1)
        except NotFound:
            raise BlobNotFoundError(key) from None
        except RequestRangeNotSatisfiable:
            return b""  # start at/after EOF

    def download_to(self, key: str, dst: Path) -> None:
        """Create destination directories and stream the Cloud Storage object to disk."""
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._bucket.blob(key).download_to_filename(str(dst))
        except NotFound:
            raise BlobNotFoundError(key) from None

    def upload_from(self, key: str, src: Path, content_type: str) -> None:
        """Send a local file to Cloud Storage with its media type."""
        self._bucket.blob(key).upload_from_filename(str(src), content_type=content_type)

    def exists(self, key: str) -> bool:
        """Ask Cloud Storage whether it has an object at the key."""
        return bool(self._bucket.blob(key).exists())

    def size(self, key: str) -> int | None:
        """Read the byte count from Cloud Storage metadata, with None for an absent object."""
        blob = self._bucket.get_blob(key)
        return None if blob is None else blob.size

    def delete(self, key: str) -> bool:
        """Remove the Cloud Storage object and report false if it was already missing."""
        try:
            self._bucket.blob(key).delete()
            return True
        except NotFound:
            return False

    def list_keys(self, prefix: str) -> list[str]:
        """Collect matching Cloud Storage object names in sorted order."""
        return sorted(b.name for b in self.client.list_blobs(self._bucket_name, prefix=prefix))

    def delete_prefix(self, prefix: str) -> int:
        """Count matching objects removed from GCS, skipping objects that disappear first."""
        n = 0
        for blob in list(self.client.list_blobs(self._bucket_name, prefix=prefix)):
            try:
                blob.delete()
                n += 1
            except NotFound:
                pass
        return n

    def _signing_kwargs(self) -> dict[str, Any]:
        """Supply a valid cloud-platform token for IAM signing when a service account is set."""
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
        *, min_bytes: int = 0, create_only: bool = False,
    ) -> SignedUpload:
        """Sign a V4 PUT with media type, byte limits, and optional overwrite protection."""
        range_header = _upload_headers(max_bytes, min_bytes, create_only)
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
        """Sign a V4 GET for access to the private Cloud Storage object until expiry."""
        return self._bucket.blob(key).generate_signed_url(
            version="v4",
            expiration=timedelta(seconds=expires_in),
            method="GET",
            **self._signing_kwargs(),
        )


def build_blobs(
    *, bucket: str, project: str = "", signer_email: str = "", local: bool = False,
    local_root: str = "", local_base_url: str = "",
) -> BlobStore:
    """GCS bucket `bucket` (`project` and `signer_email` empty: the credentials' defaults).

    With `local` and no bucket: a LocalBlobStore in `local_root` (empty: a temp dir) whose signed
    URLs point at `local_base_url` (empty: the default).
    """
    from onolys_api.external.gcs.local import LocalBlobStore

    if local and not bucket:
        kw = {"base_url": local_base_url} if local_base_url else {}
        return LocalBlobStore(root=Path(local_root) if local_root else None, **kw)
    from google.cloud import storage

    client = storage.Client(project=project or None)
    return GcsBlobStore(client, bucket, signer_email=signer_email or None)
