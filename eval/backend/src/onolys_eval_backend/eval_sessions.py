"""Import immutable eval inputs with content-addressed transcript and gold blobs."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from onolys_api.external.firestore.doc import Doc
from onolys_api.external.firestore.store import NotFoundError, get_unowned_doc, in_transaction, load
from onolys_api.external.gcs.blobs import BlobNotFoundError
from onolys_api.utils.transcript_input import (
    TranscriptInputError,
    inferred_clinician_speaker,
    session_language,
    validate_transcript_input,
)
from onolys_engine import MAX_CHANGE_GOAL_CHARS, CodedSpan, Engine, Transcript
from onolys_eval.canonical import canonical_bytes, canonical_sha256
from onolys_eval.constants import DEFAULT_EVALUATION
from onolys_eval.gold import Gold
from pydantic import BaseModel, Field

from onolys_eval_backend.constants import GOLD_PREFIX, TRANSCRIPT_PREFIX
from onolys_eval_backend.uploads.common import read_json


class SessionImportError(ValueError):
    """An input problem with a message safe to show."""


class BlobRef(BaseModel):
    """Location and content digest for a pinned transcript or reference label object."""
    sha256: str
    path: str


class EvalSession(Doc):
    """Fixed transcript, labels, and coding inputs shared by all cells using the session."""
    sid: str
    input_sha256: str
    transcript_ref: BlobRef
    gold_ref: BlobRef | None = None
    dataset_id: str | None = None
    dataset_session_id: str
    source: Literal["dataset", "upload"]
    title: str | None = None
    change_goal: str | None = Field(default=None, max_length=MAX_CHANGE_GOAL_CHARS)
    coded_span: CodedSpan | None = None
    language: str
    clinician_speaker: str


# Launch inputs that may differ between runs being compared: the experiment itself. Compare
# discloses them (combo labels, engine, repeats) and never rejects on them.
EXPERIMENT_INPUTS = ("engine", "combo", "repeats")


def comparison_identity(session: EvalSession) -> dict:
    """The pinned inputs the cells actually use; the one projection behind run equivalence.

    Two runs compare only when every session has equal identity here: item, transcript and
    gold content, selected span, language, clinician speaker and change goal."""
    return {
        "source": session.source,
        "item": session.dataset_id if session.source == "dataset" else session.dataset_session_id,
        "dataset_session_id": session.dataset_session_id,
        "transcript_sha256": session.transcript_ref.sha256,
        "gold_sha256": session.gold_ref.sha256 if session.gold_ref else None,
        "coded_span": session.coded_span.model_dump() if session.coded_span else None,
        "language": session.language,
        "clinician_speaker": session.clinician_speaker,
        "change_goal": session.change_goal,
    }


def legacy_session_set_hash(sessions: list[EvalSession]) -> str:
    """Verify run records made before comparison included per-session settings."""
    keys = ("source", "item", "dataset_session_id", "transcript_sha256", "gold_sha256")
    identities = [tuple(identity[key] for key in keys)
                  for identity in map(comparison_identity, sessions)]
    return canonical_sha256(sorted(identities, key=canonical_bytes))


def matches_saved_set(sessions: list[EvalSession], canonical: str, saved: str) -> bool:
    """Accept the current comparison hash or the older hash without per-session settings."""
    return saved == canonical or saved == legacy_session_set_hash(sessions)


def session_set_hash(sessions: list[EvalSession]) -> str:
    """Order-independent hash of the sessions' comparison identities."""
    identities = [comparison_identity(session) for session in sessions]
    return canonical_sha256(sorted(identities, key=canonical_bytes))


@dataclass(frozen=True)
class SessionSource:
    """Source paths and coding choices supplied before the session inputs are pinned."""
    dataset_id: str | None
    dataset_session_id: str
    source: str
    title: str | None
    transcript_path: str
    gold_path: str | None
    change_goal: str | None
    coded_span: dict | None
    language: str | None = None
    gold_sha256: str | None = None


def _pin(blobs, prefix: str, payload: dict) -> BlobRef:
    """Store canonical JSON under its digest and repair an object whose bytes differ."""
    digest = canonical_sha256(payload)
    ref = BlobRef(sha256=digest, path=f"{prefix}/{digest}.json")
    data = canonical_bytes(payload)
    if not blobs.exists(ref.path) or blobs.get_bytes(ref.path) != data:
        blobs.put_bytes(ref.path, data, "application/json")
    return ref


def read_transcript(blobs, session: EvalSession) -> Transcript:
    """Read and verify the exact input pinned when the session was imported."""
    data = json.loads(blobs.get_bytes(session.transcript_ref.path))
    if canonical_sha256(data) != session.transcript_ref.sha256:
        raise SessionImportError("Pinned transcript changed")
    return Transcript.model_validate(data)


def resolve_gold(reader, source: SessionSource, transcript: Transcript, span) -> Gold | None:
    """The gold for a labeled input, or None for a transcript-only input (no gold path).

    Discovery advertised this gold, so a missing object fails the import. A gold with no span
    covers the full session and so only fits a full-session run."""
    if not source.gold_path:
        return None
    try:
        raw_gold = read_json(reader, source.gold_path)
    except BlobNotFoundError:
        raise SessionImportError("Gold for this session is no longer available") from None
    if source.gold_sha256 is not None and canonical_sha256(raw_gold) != source.gold_sha256:
        raise SessionImportError("Gold does not match the published content hash")
    gold = Gold.model_validate(raw_gold)
    if source.dataset_id and (
        gold.dataset_id != source.dataset_id or gold.session_id != source.dataset_session_id
    ):
        raise SessionImportError("Gold identity mismatch")
    turn_ids = {t.id for t in transcript.turns}
    if any(row.turn_id not in turn_ids for row in gold.utterance_codes or []):
        raise SessionImportError("Gold refers to an unknown transcript turn")
    if gold.coded_span != span:
        raise SessionImportError("Gold span does not match the selected span")
    return gold


def ensure_session(services, source: SessionSource) -> str:
    """Validate and pin the run inputs, then create or reuse their content-derived session ID."""
    reader = services.datasets if source.source == "dataset" else services.session_bucket
    try:
        transcript = validate_transcript_input(read_json(reader, source.transcript_path))
        clinician = inferred_clinician_speaker(transcript)
    except TranscriptInputError as error:
        raise SessionImportError(error.message) from None
    if clinician is None or not any(t.role == "client" for t in transcript.turns):
        raise SessionImportError("Unresolved speakers")
    span = CodedSpan.model_validate(source.coded_span) if source.coded_span else None
    Engine.load(DEFAULT_EVALUATION).check_input(transcript, span)
    gold = resolve_gold(reader, source, transcript, span)
    gold_ref = (
        _pin(services.blobs, GOLD_PREFIX, gold.model_dump(mode="json", by_alias=True))
        if gold is not None
        else None
    )
    transcript_ref = _pin(services.blobs, TRANSCRIPT_PREFIX, transcript.model_dump(mode="json"))
    inputs = {
        "dataset_id": source.dataset_id,
        "dataset_session_id": source.dataset_session_id,
        "source": source.source,
        "transcript_ref": transcript_ref.model_dump(),
        "gold_ref": gold_ref.model_dump() if gold_ref else None,
        "change_goal": source.change_goal,
        "coded_span": span.model_dump() if span else None,
        "language": session_language(source.language or "auto", transcript.language),
        "clinician_speaker": clinician,
    }
    session = EvalSession(sid="", input_sha256="", title=source.title, **inputs)
    fingerprint = session_fingerprint(session)
    session = session.model_copy(update={"sid": fingerprint[:32], "input_sha256": fingerprint})
    services.repository.create_session(session)
    return session.sid


def session_fingerprint(session: EvalSession) -> str:
    """Hash coding inputs and source identity independently of the title and stored IDs."""
    return canonical_sha256(session.model_dump(exclude={"id", "sid", "title", "input_sha256"}))


class SessionOps:
    """Mixed into the repository; uses its `db` and `sessions`."""

    def create_session(self, session: EvalSession) -> None:
        """Save inputs once and verify an existing ID has the same full fingerprint."""
        ref = self.sessions.document(session.sid)

        def create(txn):
            snap = ref.get(transaction=txn)
            if snap.exists:
                if snap.get("input_sha256") != session.input_sha256:
                    raise ValueError("Session fingerprint mismatch")
                return
            txn.create(ref, session.to_store())

        in_transaction(self.db, create)

    def get_session(self, sid: str) -> EvalSession | None:
        """Load the pinned input record for one ID, or return None if it is missing."""
        try:
            return get_unowned_doc(self.db, self.sessions.document(sid).path, EvalSession)
        except NotFoundError:
            return None

    def get_sessions(self, sids: Iterable[str]) -> dict[str, EvalSession]:
        """Fetch the requested input records in one batch and omit missing documents."""
        refs = [self.sessions.document(sid) for sid in sids]
        if not refs:
            return {}
        return {snap.id: load(EvalSession, snap)
                for snap in self.db.client.get_all(refs) if snap.exists}
