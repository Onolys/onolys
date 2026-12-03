"""Canonical JSON bytes and their sha256: the one content hash for gold and transcripts."""
import hashlib
import json


def canonical_bytes(obj) -> bytes:
    """Encode compact JSON with sorted keys and UTF-8 text, rejecting non-finite numbers."""
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def canonical_sha256(obj) -> str:
    """Fingerprint JSON content as a hex digest independent of formatting and key order."""
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()
