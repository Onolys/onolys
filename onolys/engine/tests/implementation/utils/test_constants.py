"""Shared transcript limits and model kinds are importable from the engine."""

import pytest

from onolys_engine import (
    MODEL_KINDS,
    SESSION_TOO_LONG_MESSAGE,
    TRANSCRIPT_MAX_TURN_CHARS,
    TRANSCRIPT_MAX_TURNS,
)

pytestmark = pytest.mark.unit


def test_shared_transcript_limits():
    assert TRANSCRIPT_MAX_TURNS == 5_000
    assert TRANSCRIPT_MAX_TURN_CHARS == 20_000
    assert (
        SESSION_TOO_LONG_MESSAGE
        == "The coded portion exceeds 25 minutes; supply a narrower coded_span."
    )


def test_the_coded_portion_is_limited_by_time_only():
    import onolys_engine

    assert onolys_engine.MITI_MAX_CODED_MINUTES == 25
    assert not hasattr(onolys_engine, "MITI_MAX_CODED_WORDS")


def test_shared_model_kinds():
    assert MODEL_KINDS == ("chat", "classifier")
