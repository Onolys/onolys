"""Informational word coverage of located evidence."""

import pytest
from helpers.builders import inst, turn

from onolys_engine.implementation.core.state import Volley
from onolys_engine.implementation.scoring.coverage import coverage

pytestmark = pytest.mark.unit


def test_partial_words_union_and_uncounted_evidence():
    vs = [Volley("v1", [turn("t1", text="one two\tthree four")]),
          Volley("v2", [turn("t2", text="five six")])]

    def evidence(start, end, code, reason):
        return inst(0, code, "v1", "t1", start, end, counted=False, uncounted_reason=reason)

    result = coverage(vs, [evidence(1, 6, None, "uncoded"),
                           evidence(5, 9, "a", "downcounted"),
                           evidence(7, 8, None, "uncoded")])  # whitespace alone
    assert result == {
        "clinician_words": 6, "covered_words": 3, "residual_words": 3,
        "volleys": [
            {"volley_id": "v1", "clinician_words": 4, "covered_words": 3, "residual_words": 1},
            {"volley_id": "v2", "clinician_words": 2, "covered_words": 0, "residual_words": 2},
        ],
    }


def test_no_volleys_is_zero_coverage():
    assert coverage([], []) == {
        "clinician_words": 0, "covered_words": 0, "residual_words": 0, "volleys": [],
    }
