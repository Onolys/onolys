"""Popup context is limited to the transcript scope already shared by Compare."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from onolys_engine import CostEstimate
from onolys_eval.summary.projections import GoldProjection, ParsedRun

from onolys_eval_backend.compare.loader import (
    CompareLoader,
    CompareProjection,
    LoadedRun,
    LoadedSession,
)
from onolys_eval_backend.reports_routes import turn_popup


@pytest.mark.parametrize("turn_id, expected", [("t2", range(2, 8)), ("t8", range(4, 10))])
def test_turn_context_never_includes_text_outside_the_shared_coded_span(turn_id, expected):
    turns = [
        {"id": f"t{i}", "speaker": "A" if i % 2 == 0 else "B",
         "text": f"Saved line {i}." if 2 <= i < 10 else f"Excluded line {i}."}
        for i in range(12)
    ]
    source = SimpleNamespace(transcript=Mock(return_value={
        "sha256": "saved-hash", "transcript": {"turns": turns},
    }))
    gold = GoldProjection(None, {}, {}, None, None)
    parsed = ParsedRun("miti", "ok", None)
    cost = CostEstimate(None, True)
    runs = tuple(
        LoadedRun(
            {"sid": "shared", "source_sid": "saved", "run_id": key, "combo_key": key},
            {"transcript_sha256": "saved-hash", "clinician_speaker": "A",
             "coded_span": {"start_turn": start, "end_turn": end}},
            parsed, (), cost,
        )
        for key, start, end in [("a", 1, 11), ("b", 2, 10)]
    )
    view = SimpleNamespace(
        loader=CompareLoader(source, None),
        projection=CompareProjection({}, {"shared": LoadedSession(gold, ())}, runs, ()),
        sessions=[SimpleNamespace(session_id="shared", human=gold)],
        combos=[{"combo_key": key, "engine": "miti"} for key in ("a", "b")],
        keys=["a", "b"], common={},
    )

    payload = turn_popup(view, "shared", turn_id, include_context=True)

    assert [turn["id"] for turn in payload["context"]] == [f"t{i}" for i in expected]
    assert [turn["text"] for turn in payload["context"]] == [f"Saved line {i}." for i in expected]
    source.transcript.assert_called_once_with("saved")
    assert "context" not in turn_popup(view, "shared", turn_id)
