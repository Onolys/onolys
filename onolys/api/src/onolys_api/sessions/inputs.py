"""Transcript input and the clinician selection gate for recorded sessions."""

import time
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from onolys_engine import MetricsCollector, Transcript

from onolys_api.external.cloud_tasks.queue import TaskQueue
from onolys_api.external.firestore.store import Db
from onolys_api.external.gcs import blobs as large
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.pipeline.engine import detect_clinician, detection_llm, validate_coded_input
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions.lifecycle import owned_open
from onolys_api.sessions.models import SessionDoc, TranscriptDoc
from onolys_api.sessions.state import invalid_state, transition_plan
from onolys_api.tasks.errors import PermanentError, classify
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    DETECTION_DEADLINE_S,
    ERROR_CREDITS_EXHAUSTED,
    ERROR_DEADLINE_EXCEEDED,
    ERROR_UPSTREAM_UNAVAILABLE,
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
    clinician: str, *, transition_plan: Callable, transition_session: Callable,
    charge: LimitDefaults | None = None, detection: dict[str, Any] | None = None,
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
                # interim: SP05 start readiness still requires `speaker_confirmed` (Task 5 drops it)
                flags={"transcript_ready": True, "speaker_confirmed": True},
                extra_fields={
                    "clinician_speaker": clinician, "stt": None,
                    "language": language,
                    **({"clinician_detection": detection} if detection is not None else {}),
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


def _speakers_separated(transcript: Transcript) -> bool:
    """At least two distinct named speakers (the upload path's only separation rule)."""
    return len({t.speaker for t in transcript.turns if t.speaker != "unknown"}) >= 2


def _detect_before_charge(
    settings: Settings, session: SessionDoc, transcript: Transcript
) -> tuple[str, dict[str, Any]]:
    """Detect the clinician with a 30 s deadline; nothing is written or charged yet."""
    # lazy: transcription imports the session modules
    from onolys_api.transcription.transcribe import run_sync

    metrics = MetricsCollector()
    try:
        detection = run_sync(detect_clinician(
            transcript.turns, llm=detection_llm(settings, session.preset, session.title),
            metrics=metrics, deadline=time.monotonic() + DETECTION_DEADLINE_S,
        ))  # fmt: skip
    except PermanentError:
        raise ApiError.of(
            502, "clinician_detection_failed", "The clinician could not be identified."
        ) from None
    except Exception as exc:  # noqa: BLE001 - mapped to a stable public code
        if classify(exc).code in (ERROR_UPSTREAM_UNAVAILABLE, ERROR_DEADLINE_EXCEEDED):
            raise ApiError.of(
                503, "upstream_unavailable", "Service temporarily unavailable."
            ) from None
        if classify(exc).code == ERROR_CREDITS_EXHAUSTED:  # SP06 code passes through unchanged
            raise ApiError.of(
                502, ERROR_CREDITS_EXHAUSTED, "Something went wrong on our side. Try again later."
            ) from None
        raise ApiError.of(
            502, "clinician_detection_failed", "The clinician could not be identified."
        ) from None
    return detection.speaker, {
        "speaker": detection.speaker, "model": detection.model, "metrics": metrics.snapshot(),
    }


def persist_transcript(
    db: Db, blobs: BlobStore, queue: TaskQueue, settings: Settings,
    uid: str, sid: str, session: SessionDoc, transcript: Transcript, clinician: str | None,
    request_id: str | None = None,
) -> SessionState:
    """Validate, detect the clinician (before any write or charge), store once, start the run."""
    validate_coded_input(transcript, session.coded_span)
    if not _speakers_separated(transcript):
        raise ApiError.of(
            422, "speakers_not_separated", "The transcript must contain at least two speakers."
        )
    detection = None
    if clinician is None:  # every turn already has a role: no model call
        clinician, detection = _detect_before_charge(settings, session, transcript)
    store_transcript(
        db, blobs, uid, sid, session, transcript, clinician,
        transition_plan=transition_plan, transition_session=sessions_lifecycle.transition_session,
        charge=LimitDefaults.from_settings(settings), detection=detection,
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
        if clinician not in {i["speaker"] for i in _speakers(_transcript(db, uid, sid))}:
            raise ApiError.of(422, "invalid_parameters", "clinician_speaker: unknown speaker")
    outcome = sessions_lifecycle.confirm_speaker(db, uid, sid, clinician, SPEAKER_CONFIRM_STATES)
    if outcome == "conflict":
        raise invalid_state()
    maybe_start_first_run(db, queue, uid, sid, settings, request_id)
    return sessions_docs.get_session(db, uid, sid).state


def read_transcript(db: Db, uid: str, sid: str) -> tuple[Transcript, str | None]:
    """Project roles from the stored clinician speaker, leaving the stored transcript as is."""
    session = _ready_session(db, uid, sid)
    transcript = _transcript(db, uid, sid)
    who = session.clinician_speaker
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
