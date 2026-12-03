"""Gold handling at session import: labeled, transcript-only, missing and span-mismatched."""

import pytest
from helpers.uploads import gold, transcript
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_engine import CodedSpan, Transcript

from onolys_eval_backend.eval_sessions import SessionImportError, SessionSource, resolve_gold
from onolys_eval_backend.uploads.common import write_json

PATH = "datasets/synthetic/one/gold.json"
SPAN = {"start_turn": 0, "end_turn": 2}


@pytest.fixture
def reader(tmp_path):
    return LocalBlobStore(tmp_path / "datasets")


def source(**overrides):
    return SessionSource(**{
        "dataset_id": "synthetic", "dataset_session_id": "one", "source": "dataset",
        "title": None, "transcript_path": "t.json", "gold_path": PATH, "change_goal": None,
        "coded_span": SPAN, **overrides,
    })


def resolve(reader, selected, span):
    return resolve_gold(
        reader, selected, Transcript.model_validate(transcript()),
        CodedSpan.model_validate(span) if span else None,
    )


def test_transcript_only_input_has_no_gold(reader):
    assert resolve(reader, source(gold_path=None), SPAN) is None


def test_gold_with_matching_span_is_returned(reader):
    write_json(reader, PATH, gold())
    assert resolve(reader, source(), SPAN).session_id == "one"


def test_advertised_gold_that_is_missing_fails_the_import(reader):
    with pytest.raises(SessionImportError, match="no longer available"):
        resolve(reader, source(), SPAN)


def test_gold_for_another_span_is_rejected(reader):
    write_json(reader, PATH, gold())
    with pytest.raises(SessionImportError, match="span"):
        resolve(reader, source(), {"start_turn": 0, "end_turn": 1})


def test_null_span_gold_fits_a_full_session_run(reader):
    write_json(reader, PATH, {**gold(), "coded_span": None})
    assert resolve(reader, source(coded_span=None), None).coded_span is None


def test_null_span_gold_does_not_fit_a_selected_span(reader):
    write_json(reader, PATH, {**gold(), "coded_span": None})
    with pytest.raises(SessionImportError, match="span"):
        resolve(reader, source(), SPAN)


def test_span_gold_does_not_fit_a_full_session_run(reader):
    write_json(reader, PATH, gold())
    with pytest.raises(SessionImportError, match="span"):
        resolve(reader, source(coded_span=None), None)


def test_gold_identity_is_still_checked(reader):
    write_json(reader, PATH, {**gold(), "session_id": "other"})
    with pytest.raises(SessionImportError, match="identity"):
        resolve(reader, source(), SPAN)
