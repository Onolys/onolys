"""Store blobs in a local folder and sign upload/read URLs served by the app."""

import hashlib
import hmac
import os
import shutil
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode

from onolys_api.external.gcs.blobs import BlobNotFoundError, SignedUpload, _upload_headers
from onolys_api.utils.constants import (
    LOCAL_BLOB_ROUTE,
    MAX_UPLOAD_BYTES,
    READ_URL_TTL_S,
    UPLOAD_URL_TTL_S,
)


class LocalBlobStore:
    """Stores objects as files and issues temporary links served by the app."""
    def __init__(
        self,
        root: Path | None = None,
        bucket: str = "fake-bucket",
        base_url: str = "http://localhost:8000",
    ) -> None:
        self._root = Path(root) if root else None
        self._bucket = bucket
        self._base_url = base_url.rstrip("/")
        self._secret = os.urandom(32)

    @property
    def bucket(self) -> str:
        """Configured storage name used to form gs:// addresses."""
        return self._bucket

    @property
    def root(self) -> Path:
        """Create the storage directory on first access, using a temporary folder by default."""
        if self._root is None:
            self._root = Path(tempfile.mkdtemp(prefix="onolys-local-blobs-"))
        self._root.mkdir(parents=True, exist_ok=True)
        return self._root

    def uri(self, key: str) -> str:
        """Compose the gs:// address independently of the object's location on disk."""
        return f"gs://{self._bucket}/{key}"

    def _path(self, key: str) -> Path:
        """Resolve a key under the storage directory and reject unsafe path segments."""
        parts = key.split("/")
        if not key or key.startswith("/") or any(p in ("", ".", "..") for p in parts):
            raise ValueError("unsafe blob key")
        return self.root.joinpath(*parts)

    def put_bytes(
        self, key: str, data: bytes | bytearray, content_type: str = "application/octet-stream",
        *, create_only: bool = False,
    ) -> None:
        """Write data to disk, creating parent folders and optionally refusing to overwrite."""
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("xb" if create_only else "wb") as stream:
            stream.write(data)

    def get_bytes(self, key: str) -> bytes:
        """Read the file into memory or raise if the key has no file."""
        p = self._path(key)
        if not p.is_file():
            raise BlobNotFoundError(key)
        return p.read_bytes()

    def read_range(self, key: str, start: int, length: int) -> bytes:
        """Seek to the requested offset and read up to the requested byte count."""
        p = self._path(key)
        if not p.is_file():
            raise BlobNotFoundError(key)
        if length <= 0:
            return b""
        with p.open("rb") as stream:
            stream.seek(start)
            return stream.read(length)

    def download_to(self, key: str, dst: Path) -> None:
        """Copy a stored object to a caller's file, creating destination directories as needed."""
        p = self._path(key)
        if not p.is_file():
            raise BlobNotFoundError(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dst)

    def upload_from(self, key: str, src: Path, content_type: str) -> None:
        """Copy a caller's file into storage, creating parent directories as needed."""
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, p)

    def exists(self, key: str) -> bool:
        """Treat a key as present only when it resolves to a file."""
        return self._path(key).is_file()

    def size(self, key: str) -> int | None:
        """Read the file length in bytes from disk, or give None if the key has no file."""
        p = self._path(key)
        return p.stat().st_size if p.is_file() else None

    def delete(self, key: str) -> bool:
        """Remove the file and report whether the key had one."""
        p = self._path(key)
        if not p.is_file():
            return False
        p.unlink()
        return True

    def list_keys(self, prefix: str) -> list[str]:
        """Find matching files and return sorted keys with slash separators."""
        root = self.root
        keys = (p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        return sorted(k for k in keys if k.startswith(prefix))

    def delete_prefix(self, prefix: str) -> int:
        """Remove all matching files and report how many keys matched."""
        keys = self.list_keys(prefix)
        for k in keys:
            self.delete(k)
        return len(keys)

    def _sig(self, method: str, key: str, exp: int, ct: str, max_bytes: int,
             min_bytes: int = 0, create_only: bool = False) -> str:
        """Bind the method, key, deadline, media type, and upload rules to an HMAC."""
        msg = f"{method}\n{key}\n{exp}\n{ct}\n{max_bytes}\n{min_bytes}\n{create_only}".encode()
        return hmac.new(self._secret, msg, hashlib.sha256).hexdigest()

    def verify(self, method: str, key: str, exp: int, ct: str, max_bytes: int, sig: str,
               min_bytes: int = 0, create_only: bool = False) -> bool:
        """Accept only an unexpired request whose HMAC matches its signed details."""
        expected = self._sig(method, key, exp, ct, max_bytes, min_bytes, create_only)
        ok = hmac.compare_digest(expected, sig)
        return ok and exp >= time.time()

    def _url(self, method: str, key: str, expires_in: int, ct: str, max_bytes: int,
             min_bytes: int = 0, create_only: bool = False) -> str:
        """Build an app endpoint link with the expiry, access rules, and a matching signature."""
        exp = int(time.time()) + expires_in
        q = urlencode(
            {
                "m": method,
                "exp": exp,
                "ct": ct,
                "max": max_bytes,
                "min": min_bytes,
                "create_only": create_only,
                "sig": self._sig(method, key, exp, ct, max_bytes, min_bytes, create_only),
            }
        )
        return f"{self._base_url}{LOCAL_BLOB_ROUTE}/{quote(key)}?{q}"

    def signed_upload(
        self,
        key: str,
        content_type: str,
        max_bytes: int = MAX_UPLOAD_BYTES,
        expires_in: int = UPLOAD_URL_TTL_S,
        *, min_bytes: int = 0, create_only: bool = False,
    ) -> SignedUpload:
        """Create a temporary PUT to the app after validating the key and byte limits."""
        self._path(key)  # validates the key
        headers = _upload_headers(max_bytes, min_bytes, create_only)
        return SignedUpload(
            url=self._url("PUT", key, expires_in, content_type, max_bytes, min_bytes, create_only),
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_in),
            headers={
                "Content-Type": content_type,
                **headers,
            },
        )

    def signed_read_url(self, key: str, expires_in: int = READ_URL_TTL_S) -> str:
        """Validate the key and issue a temporary GET through the app."""
        self._path(key)
        return self._url("GET", key, expires_in, "", 0)
