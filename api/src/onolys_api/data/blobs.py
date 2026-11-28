"""Large-object rule: inline in Firestore up to 500 KB, else a GCS JSON object + pointer."""

import json
from typing import Any

from onolys_api.constants import MAX_INLINE_BYTES
from onolys_api.data.models import BlobPointer
from onolys_api.storage.base import BlobStore


def pack(blobs: BlobStore, key: str, payload: dict[str, Any]) -> BlobPointer | None:
    """Return None when `payload` fits inline; else store it at `key` and return the pointer."""
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    if len(data) <= MAX_INLINE_BYTES:
        return None
    blobs.put_bytes(key, data, "application/json")
    return BlobPointer(key=key, uri=blobs.uri(key), size_bytes=len(data))


def unpack(blobs: BlobStore, pointer: BlobPointer) -> dict[str, Any]:
    return json.loads(blobs.get_bytes(pointer.key))
