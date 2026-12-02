"""Packaged fixtures: the dialogue, recorded replies and the stub client built on them."""

import json

import pytest

from onolys_engine import (
    Engine,
    LLMBadOutput,
    RunOptions,
    RunRequest,
    fixture_client,
    fixture_reply,
    fixture_transcript,
)
from onolys_engine.implementation.utils.constants import MITI_EVALUATION

pytestmark = pytest.mark.unit
SPEAKERS = {"subject": "A", "other": "B"}


def test_fixture_transcript_is_the_packaged_dialogue():
    transcript = fixture_transcript(MITI_EVALUATION)
    folder = Engine.load(MITI_EVALUATION).folder / "fixtures" / "evaluation" / "transcript.json"
    assert [t.id for t in transcript.turns] == [
        t["id"] for t in json.loads(folder.read_text())["turns"]
    ]


async def run(hint: str = "ok"):
    return await Engine.load(MITI_EVALUATION).run(
        RunRequest(
            transcript=fixture_transcript(MITI_EVALUATION),
            speaker_map=SPEAKERS,
            change_goal="walk more",
        ),
        RunOptions(llm=fixture_client(MITI_EVALUATION, hint)),
    )


async def test_fixture_client_answers_a_whole_run_with_recorded_evidence():
    result = await run()
    assert result.output["tips"] and result.run_info.usage.calls > 0


async def test_fixture_client_hint_injects_a_tips_failure():
    result = await run("tips")
    assert result.output["tips"] == []


def test_fixture_reply_injects_bad_output_for_the_hinted_stage():
    class Req:
        response_model = type("TipsResponse", (), {})
        messages = []

    assert isinstance(fixture_reply(Req(), MITI_EVALUATION, "tips"), LLMBadOutput)
