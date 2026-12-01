import pytest

from onolys_eval_backend.eval_sessions import (
    EXPERIMENT_INPUTS,
    BlobRef,
    EvalSession,
    session_set_hash,
)


def session(**changes) -> EvalSession:
    base = {
        "sid": "s", "input_sha256": "f", "transcript_ref": BlobRef(sha256="t", path="t.json"),
        "gold_ref": BlobRef(sha256="g", path="g.json"), "dataset_id": "d",
        "dataset_session_id": "one", "source": "dataset", "change_goal": "goal",
        "coded_span": {"start_turn": 0, "end_turn": 4}, "language": "en",
        "clinician_speaker": "A",
    }
    return EvalSession(**{**base, **changes})


def test_equal_inputs_and_order_give_one_hash():
    a, b = session(), session(dataset_session_id="two")
    assert session_set_hash([a, b]) == session_set_hash([b, session()])
    assert session_set_hash([session(title="renamed", sid="other")]) == session_set_hash([a])


@pytest.mark.parametrize("change", [
    {"coded_span": {"start_turn": 1, "end_turn": 4}},
    {"coded_span": None},
    {"language": "fr"},
    {"clinician_speaker": "B"},
    {"change_goal": "another goal"},
    {"gold_ref": None},
    {"transcript_ref": BlobRef(sha256="x", path="x.json")},
])
def test_each_comparison_input_changes_the_hash(change):
    assert session_set_hash([session(**change)]) != session_set_hash([session()])


def test_experiment_inputs_are_not_session_inputs():
    assert EXPERIMENT_INPUTS == ("engine", "combo", "repeats")
