"""Compose persisted Firestore paths and private blob object keys."""

import hashlib

from onolys_api.utils import constants as c


def collection(name: str, parent: str | None = None) -> str:
    """Resolve a Firestore name at the root or under a parent document."""
    return f"{parent}/{name}" if parent else name


def document(name: str, doc_id: str, parent: str | None = None) -> str:
    """Locate a Firestore record by ID in a root or nested collection."""
    return f"{collection(name, parent)}/{doc_id}"


def session(sid: str) -> str:
    """Address the top-level Firestore record for a session ID."""
    return document(c.SESSIONS_COLLECTION, sid)


def child_collection(sid: str, name: str) -> str:
    """Locate a named Firestore subcollection beneath the session record."""
    return collection(name, session(sid))


def child(sid: str, name: str, doc_id: str) -> str:
    """Address a specific record within one of the session's Firestore subcollections."""
    return document(name, doc_id, session(sid))


def relative_child(name: str, doc_id: str) -> str:
    """Build a collection and document path for writes relative to a session record."""
    return document(name, doc_id)


def usage_month(uid: str, month: str) -> str:
    """Address the Firestore counter record shared by one user's activity in a UTC month."""
    return document(c.USAGE_COLLECTION, f"{uid}_{month}")


def usage(uid: str, date: str) -> str:
    """Address the Firestore counter record shared by one user's activity on a date."""
    return document(c.USAGE_COLLECTION, f"{uid}_{date}")


def idempotency(uid: str, key: str) -> str:
    """Hash the user and request key together for a per-user deduplication record."""
    digest = hashlib.sha256(f"{uid}\0{key}".encode()).hexdigest()
    return document(c.IDEMPOTENCY_COLLECTION, digest)


def active_scan() -> str:
    """Locate the Firestore checkpoint used to resume the active-run sweep."""
    return document(c.MAINTENANCE_COLLECTION, c.ACTIVE_SCAN_ID)


def staging_key(uid: str, sid: str, upload_id: str) -> str:
    """Address a pending audio upload in the separate uploads namespace."""
    return c.STAGING_BLOB_KEY.format(uid=uid, sid=sid, upload_id=upload_id)


def original_key(uid: str, sid: str, fmt: str) -> str:
    """Locate the submitted recording under the session, preserving its detected format."""
    return c.ORIGINAL_BLOB_KEY.format(uid=uid, sid=sid, fmt=fmt)


def canonical_key(uid: str, sid: str) -> str:
    """Locate the normalized FLAC recording used for transcription."""
    return c.CANONICAL_BLOB_KEY.format(uid=uid, sid=sid)


def transcript_key(uid: str, sid: str) -> str:
    """Locate the session's main transcript JSON object."""
    return c.TRANSCRIPT_BLOB_KEY.format(uid=uid, sid=sid)


def transcript_upload_key(uid: str, sid: str, transcript_id: str) -> str:
    """Address a caller-supplied transcript JSON object by its transcript ID."""
    return c.TRANSCRIPT_UPLOAD_BLOB_KEY.format(uid=uid, sid=sid, transcript_id=transcript_id)


def report_key(uid: str, sid: str, report_id: str) -> str:
    """Locate the stored JSON for an individual report."""
    return c.REPORT_BLOB_KEY.format(uid=uid, sid=sid, report_id=report_id)


def session_prefix(uid: str, sid: str) -> str:
    """Select the session's stored objects for cleanup, excluding staged uploads."""
    return c.SESSION_BLOB_PREFIX.format(uid=uid, sid=sid)


def upload_prefix(uid: str, sid: str) -> str:
    """Select all pending uploads for one session from the separate staging namespace."""
    return c.UPLOAD_BLOB_PREFIX.format(uid=uid, sid=sid)


def audio_prefix(uid: str, sid: str) -> str:
    """Select the original and normalized recordings for deletion together."""
    return c.AUDIO_BLOB_PREFIX.format(uid=uid, sid=sid)


def run_prefix(uid: str, sid: str, run_id: str) -> str:
    """Keep one evaluation run's stored artifacts together within its session."""
    return c.RUN_BLOB_PREFIX.format(uid=uid, sid=sid, run_id=run_id)


def run_attempt_prefix(uid: str, sid: str, run_id: str, attempt: int, candidate: str) -> str:
    """Group one evaluation attempt's files by attempt number and candidate."""
    return c.RUN_ATTEMPT_BLOB_PREFIX.format(
        run_prefix=run_prefix(uid, sid, run_id), attempt=attempt, candidate=candidate,
    )


def artifact_key(prefix: str, name: str) -> str:
    """Place a named JSON artifact under the supplied storage directory."""
    return c.ARTIFACT_BLOB_KEY.format(prefix=prefix, name=name)
