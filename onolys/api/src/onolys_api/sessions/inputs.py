"""Transcript input and the clinician selection gate for recorded sessions."""

from collections.abc import Callable
from uuid import uuid4

from onolys_engine import Transcript

from onolys_api.external.cloud_tasks.queue import TaskQueue
from onolys_api.external.firestore.store import Db
from onolys_api.external.gcs import blobs as large
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.pipeline.engine import validate_coded_input
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions.lifecycle import owned_open
from onolys_api.sessions.models import SessionDoc, TranscriptDoc
from onolys_api.sessions.state import invalid_state, transition_plan
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    SAMPLE_MAX_CHARS,
    SAMPLES_PER_SPEAKER,
    SESSION_AWAITING_INPUT,
    SESSION_CANCELLED,
    SESSION_CREATED,
    SESSION_FAILED,
    SPEAKER_CONFIRM_STATES,
    TRANSCRIPT_ID,
    TRANSCRIPTS_COLLECTION,
    SessionState,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError
from onolys_api.utils.transcript_input import session_language, speaker_samples


def transcript_upload_session(db: Db, uid: str, sid: str) -> SessionDoc:
    """Typed transcripts belong only to newly created, non-interview sessions."""
    session = owned_open(db, uid, sid)
    if session.state != SESSION_CREATED or session.interview_id:
        raise invalid_state()
    return session


def store_transcript(
    db, blobs, uid: str, sid: str, session: SessionDoc, transcript: Transcript,
    clinician: str | None, *, transition_plan: Callable, transition_session: Callable,
    charge: LimitDefaults | None = None,
) -> None:  # fmt: skip
    """Synchronous storage/Firestore sequence; call from a worker thread when on the event loop."""
    # ONE transaction: the `created` check, the transcript doc and the move to
    # `awaiting_input` commit together, so two concurrent PUTs cannot both write.
    pointer = large.pack(
        blobs,
        paths.transcript_upload_key(uid, sid, uuid4().hex),
        transcript.model_dump(mode="json"),
    )  # a unique key: the losing PUT must not overwrite the winner's blob
    language = session_language(session.language, transcript.language)
    tdoc = TranscriptDoc.build(transcript, pointer, language)
    try:
        transition_session(db,
            uid, sid,
            transition_plan(
                to=SESSION_AWAITING_INPUT, step=None, only_from=(SESSION_CREATED,),
                flags={"transcript_ready": True, "speaker_confirmed": clinician is not None},
                extra_fields={
                    "clinician_speaker": clinician, "stt": None,
                    "language": language,
                },
            ),
            children=((
                paths.relative_child(TRANSCRIPTS_COLLECTION, TRANSCRIPT_ID), tdoc.to_store(), False,
            ),),
            charge=charge,
        )  # fmt: skip
    except Exception:
        if pointer is not None:
            blobs.delete(pointer.key)
        raise


def persist_transcript(
    db: Db, blobs: BlobStore, queue: TaskQueue, settings: Settings,
    uid: str, sid: str, session: SessionDoc, transcript: Transcript, clinician: str | None,
    request_id: str | None = None,
) -> SessionState:
    """Validate the coded selection, store once, and reconsider the first-run gate."""
    validate_coded_input(transcript, session.coded_span)
    store_transcript(
        db, blobs, uid, sid, session, transcript, clinician,
        transition_plan=transition_plan, transition_session=sessions_lifecycle.transition_session,
        charge=LimitDefaults.from_settings(settings),
    )
    maybe_start_first_run(db, queue, uid, sid, settings, request_id)
    return sessions_docs.get_session(db, uid, sid).state


def _ready_session(db: Db, uid: str, sid: str) -> SessionDoc:
    """Require a session open for reading with its transcript already stored."""
    session = owned_open(db, uid, sid)
    if not session.transcript_ready:
        raise invalid_state()
    return session


def _transcript(db: Db, uid: str, sid: str) -> Transcript:
    """Load the full text and speaker turns from the session's canonical document."""
    tdoc = sessions_docs.get_transcript(db, uid, sid, TRANSCRIPT_ID)
    assert tdoc.transcript is not None
    return tdoc.transcript


def _speakers(transcript: Transcript) -> list[dict]:
    """Gather short excerpts for known labels so the caller can identify the clinician."""
    return speaker_samples(
        transcript, skip_unknown=True, max_chars=SAMPLE_MAX_CHARS, per_speaker=SAMPLES_PER_SPEAKER
    )


def get_speakers(db: Db, uid: str, sid: str) -> tuple[list[dict], str | None]:
    """Read speaker samples and the clinician label already saved on the session, if any."""
    session = _ready_session(db, uid, sid)
    return _speakers(_transcript(db, uid, sid)), session.clinician_speaker


def confirm_speakers(
    db: Db, queue: TaskQueue, settings: Settings, uid: str, sid: str,
    clinician: str, request_id: str | None = None,
) -> SessionState:
    """Accept one clinician selection, including identical retries after work starts."""
    session = _ready_session(db, uid, sid)
    if session.state in (SESSION_FAILED, SESSION_CANCELLED):
        raise invalid_state()
    if session.speaker_confirmed:
        if session.clinician_speaker != clinician:
            raise invalid_state()
    else:
        if session.state not in SPEAKER_CONFIRM_STATES:
            raise invalid_state()
        speakers = {i["speaker"] for i in _speakers(_transcript(db, uid, sid))}
        if clinician not in speakers:  # a speaker label is transcript text: log only the count
            raise ApiError(
                ErrorCode.INVALID_PARAMETERS,
                detail=f"clinician speaker is none of the {len(speakers)} speakers in session {sid}"
            )
    outcome = sessions_lifecycle.confirm_speaker(db, uid, sid, clinician, SPEAKER_CONFIRM_STATES)
    if outcome == "conflict":
        raise invalid_state()
    maybe_start_first_run(db, queue, uid, sid, settings, request_id)
    return sessions_docs.get_session(db, uid, sid).state


def read_transcript(db: Db, uid: str, sid: str) -> tuple[Transcript, str | None]:
    """Project roles from the confirmed selection without changing the stored transcript."""
    session = _ready_session(db, uid, sid)
    transcript = _transcript(db, uid, sid)
    who = session.clinician_speaker if session.speaker_confirmed else None
    return transcript.model_copy(update={
        "turns": [
            turn.model_copy(update={
                "role": (
                    None if who is None or turn.speaker == "unknown"
                    else "clinician" if turn.speaker == who else "client"
                ),
            })
            for turn in transcript.turns
        ],
    }), who
