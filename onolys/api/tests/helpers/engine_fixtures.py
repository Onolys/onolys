"""Engine fixtures for the real-adapter api tests, read from the MITI evaluation's packaged data
and the one stub client (`FixtureClient`) answering the code, globals and tips calls from them."""

import json
from typing import Any

from onolys_engine import FixtureClient, Transcript, fixture_reply

from helpers.engine_data import FIXTURES
from onolys_api.utils.constants import MITI_EVALUATION

EVALUATION = FIXTURES / "evaluation"


def call_record(**fields) -> dict:
    """One `MetricsCollector.records` entry, for tests that need a call already recorded."""
    return {
        "tier": "mid", "unit": "u", "model": "fixture", "input_tokens": 0, "output_tokens": 0,
        "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": None, "latency_ms": 1.0,
        "attempts": 1, "ok": True, "error_kind": None, **fields,
    }


def load(name: str) -> Any:
    return json.loads((EVALUATION / name).read_text(encoding="utf-8"))


TRANSCRIPT = Transcript.model_validate(load("transcript.json"))
ROLED_TRANSCRIPT = TRANSCRIPT.model_copy(update={
    "turns": [
        turn.model_copy(update={"role": "clinician" if turn.speaker == "A" else "client"})
        for turn in TRANSCRIPT.turns
    ],
})
RESULT = load("miti_result.json")
REPORT = load("report_no_rating.json")
SUBJECT = "A"  # the clinician speaker id in the packaged transcript
RUN = RESULT["results"][0]


def patch_engine(monkeypatch, failures=(), tips_failure=None):
    """Make the real adapter's LLM a `FixtureClient` that answers from the fixtures.

    `failures` are raised one per coding call first; returns a counter dict (`code`, `tips`)."""
    from onolys_api.pipeline import engine as real

    calls = {"code": 0, "tips": 0}
    pending = list(failures)

    def replies(req):
        name = req.response_model.__name__
        if name == "CodeResponse":
            calls["code"] += 1
            return pending.pop(0) if pending else fixture_reply(req, MITI_EVALUATION)
        if name in {"GlobalsResponse", "ClinicianDetectionResponse"}:
            return fixture_reply(req, MITI_EVALUATION)
        calls["tips"] += 1
        return tips_failure if tips_failure is not None else fixture_reply(req, MITI_EVALUATION)

    monkeypatch.setattr(real, "_llm_from_preset", lambda preset: FixtureClient(replies=replies))
    return calls
