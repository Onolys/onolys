"""Stored object and document addresses stay stable across data callers."""

import hashlib
import json

import pytest

from onolys_api.external.gcs import blobs
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.utils import paths


@pytest.mark.parametrize(("actual", "expected"), [
    (lambda: paths.session("s"), "sessions/s"),
    (lambda: paths.child("s", "transcripts", "current"), "sessions/s/transcripts/current"),
    (lambda: paths.child_collection("s", "reports"), "sessions/s/reports"),
    (lambda: paths.usage("u", "2026-11-28"), "usage/u_2026-11-28"),
    (lambda: paths.active_scan(), "_maintenance/sweep_active_runs"),
    (lambda: paths.staging_key("u", "s", "upload"), "uploads/u/s/upload"),
    (lambda: paths.original_key("u", "s", "wav"), "u/s/audio/original.wav"),
    (lambda: paths.canonical_key("u", "s"), "u/s/audio/canonical.flac"),
    (lambda: paths.transcript_key("u", "s"), "u/s/transcript.json"),
    (lambda: paths.transcript_upload_key("u", "s", "unique"), "u/s/transcripts/unique.json"),
    (lambda: paths.report_key("u", "s", "run-v1"), "u/s/reports/run-v1.json"),
    (lambda: paths.session_prefix("u", "s"), "u/s/"),
    (lambda: paths.upload_prefix("u", "s"), "uploads/u/s/"),
    (lambda: paths.run_prefix("u", "s", "r"), "u/s/runs/r/"),
    (lambda: paths.run_attempt_prefix("u", "s", "r", 2, "abc"), "u/s/runs/r/attempts/2-abc/"),
    (lambda: paths.artifact_key("u/s/runs/r/attempts/2-abc/", "code"), "u/s/runs/r/attempts/2-abc/code.json"),
    (lambda: paths.audio_prefix("u", "s"), "u/s/audio/"),
])
def test_existing_addresses(actual, expected):
    assert actual() == expected


def test_idempotency_keeps_null_separated_hash():
    assert paths.idempotency("u", "key") == (
        "idempotency/" + hashlib.sha256(b"u\0key").hexdigest()
    )


def test_blob_boundary_and_unicode_roundtrip(tmp_path):
    from onolys_api.utils.constants import MAX_INLINE_BYTES

    store = LocalBlobStore(tmp_path)
    overhead = len(json.dumps({"text": ""}, separators=(",", ":")).encode())
    payload = {"text": "a" * (MAX_INLINE_BYTES - overhead)}
    key = paths.transcript_key("u", "s")
    assert blobs.pack(store, key, payload) is None
    assert not store.exists(key)
    payload["text"] += "é"
    pointer = blobs.pack(store, key, payload)
    assert pointer is not None
    assert pointer.size_bytes == MAX_INLINE_BYTES + 2
    assert blobs.unpack(store, pointer) == payload
