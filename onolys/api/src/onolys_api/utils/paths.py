"""Compose persisted Firestore paths and private blob object keys."""

import hashlib

from onolys_api.utils import constants as c


def collection(name: str, parent: str | None = None) -> str:
    return f"{parent}/{name}" if parent else name


def document(name: str, doc_id: str, parent: str | None = None) -> str:
    return f"{collection(name, parent)}/{doc_id}"


def session(sid: str) -> str:
    return document(c.SESSIONS_COLLECTION, sid)


def child_collection(sid: str, name: str) -> str:
    return collection(name, session(sid))


def child(sid: str, name: str, doc_id: str) -> str:
    return document(name, doc_id, session(sid))


def relative_child(name: str, doc_id: str) -> str:
    return document(name, doc_id)


def usage(uid: str, date: str) -> str:
    return document(c.USAGE_COLLECTION, f"{uid}_{date}")


def idempotency(uid: str, key: str) -> str:
    digest = hashlib.sha256(f"{uid}\0{key}".encode()).hexdigest()
    return document(c.IDEMPOTENCY_COLLECTION, digest)


def active_scan() -> str:
    return document(c.MAINTENANCE_COLLECTION, c.ACTIVE_SCAN_ID)


def staging_key(uid: str, sid: str, upload_id: str) -> str:
    return c.STAGING_BLOB_KEY.format(uid=uid, sid=sid, upload_id=upload_id)


def original_key(uid: str, sid: str, fmt: str) -> str:
    return c.ORIGINAL_BLOB_KEY.format(uid=uid, sid=sid, fmt=fmt)


def canonical_key(uid: str, sid: str) -> str:
    return c.CANONICAL_BLOB_KEY.format(uid=uid, sid=sid)


def transcript_key(uid: str, sid: str) -> str:
    return c.TRANSCRIPT_BLOB_KEY.format(uid=uid, sid=sid)


def transcript_upload_key(uid: str, sid: str, transcript_id: str) -> str:
    return c.TRANSCRIPT_UPLOAD_BLOB_KEY.format(uid=uid, sid=sid, transcript_id=transcript_id)


def report_key(uid: str, sid: str, report_id: str) -> str:
    return c.REPORT_BLOB_KEY.format(uid=uid, sid=sid, report_id=report_id)


def session_prefix(uid: str, sid: str) -> str:
    return c.SESSION_BLOB_PREFIX.format(uid=uid, sid=sid)


def upload_prefix(uid: str, sid: str) -> str:
    return c.UPLOAD_BLOB_PREFIX.format(uid=uid, sid=sid)


def audio_prefix(uid: str, sid: str) -> str:
    return c.AUDIO_BLOB_PREFIX.format(uid=uid, sid=sid)


def run_prefix(uid: str, sid: str, run_id: str) -> str:
    return c.RUN_BLOB_PREFIX.format(uid=uid, sid=sid, run_id=run_id)


def run_attempt_prefix(uid: str, sid: str, run_id: str, attempt: int, candidate: str) -> str:
    return c.RUN_ATTEMPT_BLOB_PREFIX.format(
        run_prefix=run_prefix(uid, sid, run_id), attempt=attempt, candidate=candidate,
    )


def artifact_key(prefix: str, name: str) -> str:
    return c.ARTIFACT_BLOB_KEY.format(prefix=prefix, name=name)
