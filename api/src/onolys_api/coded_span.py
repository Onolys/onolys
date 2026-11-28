"""Validate selection and engine limits before reserving a run or calling a model."""

from onolys_engine import CodedSpan, InvalidCodedSpan, SessionTooLong, Transcript

from onolys_api.adapters.error_map import PUBLIC_MESSAGES
from onolys_api.engines import miti_engine
from onolys_api.errors import ApiError


def validate_coded_input(transcript: Transcript, span: CodedSpan | None) -> None:
    # Role and input-quality checks remain the engine's responsibility; the engine's early
    # checks need neither a confirmed clinician nor a goal, so upload can reject a bad span early.
    try:
        miti_engine().check_input(transcript, span)
    except (InvalidCodedSpan, SessionTooLong) as exc:
        raise ApiError.of(422, exc.code, PUBLIC_MESSAGES[exc.code]) from None
