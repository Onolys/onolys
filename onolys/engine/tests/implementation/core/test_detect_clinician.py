"""`Engine.detect_clinician`: window prep, neutral labels, mapping back, failures."""

import pytest

from onolys_engine import Engine, FixtureClient, InputError, MetricsCollector, fixture_client
from onolys_engine.implementation.core.transcript_v1 import TranscriptTurn
from onolys_engine.implementation.llm import DecisionRequest
from onolys_engine.implementation.utils.constants import MITI_EVALUATION

pytestmark = pytest.mark.unit


def turn(i: int, speaker: str, text: str = "word") -> TranscriptTurn:
    return TranscriptTurn(id=f"t{i}", speaker=speaker, text=text)


def scripted(first_is: str = "clinician") -> FixtureClient:
    """A client that answers the one question with a fixed choice."""
    other = "client" if first_is == "clinician" else "clinician"
    answer = {"choice": first_is, "probabilities": {first_is: 0.8, other: 0.2}}
    return FixtureClient(replies=lambda req: {"first_speaker": answer})


@pytest.fixture
def engine() -> Engine:
    return Engine.load(MITI_EVALUATION)


def lines(client: FixtureClient) -> list[str]:
    req = client.received[0]
    assert isinstance(req, DecisionRequest)
    return req.input.splitlines()


async def test_window_is_first_ten_turns_of_the_top_two_speakers(engine):
    turns = [turn(i, "S1" if i % 2 else "S2", f"w{i}") for i in range(30)]
    turns.insert(3, turn(100, "S3", "a short aside"))
    client = scripted()
    await engine.detect_clinician(turns, llm=client)
    assert len(lines(client)) == 10
    assert all(not ln.startswith("C") for ln in lines(client))
    assert "a short aside" not in client.received[0].input
    assert "w9" in client.received[0].input and "w10" not in client.received[0].input


async def test_all_turns_when_fewer_than_ten(engine):
    client = scripted()
    await engine.detect_clinician([turn(1, "S1"), turn(2, "S2"), turn(3, "S1")], llm=client)
    assert len(lines(client)) == 3


async def test_unknown_turns_are_dropped(engine):
    turns = [turn(1, "unknown", "mystery"), turn(2, "S1"), turn(3, "S2")]
    client = scripted()
    await engine.detect_clinician(turns, llm=client)
    assert "mystery" not in client.received[0].input
    assert len(lines(client)) == 2


@pytest.mark.parametrize("first_is", ["clinician", "client"])
async def test_mapping_returns_an_existing_label_in_both_outcomes(engine, first_is):
    turns = [turn(1, "Zed"), turn(2, "Amy"), turn(3, "Zed")]
    detection = await engine.detect_clinician(turns, llm=scripted(first_is))
    assert detection.first_speaker_is == first_is
    assert detection.speaker == ("Zed" if first_is == "clinician" else "Amy")
    assert detection.speaker in {"Zed", "Amy"}
    assert set(detection.probabilities) == {"clinician", "client"}
    assert detection.probabilities[first_is] == 0.8


async def test_prompt_contains_no_real_labels_and_caps_turn_text(engine):
    turns = [turn(1, "Zed", "x" * 5000), turn(2, "Amy", "hello")]
    client = scripted()
    await engine.detect_clinician(turns, llm=client)
    req = client.received[0]
    rendered = req.input + req.questions[0].instructions
    assert "Zed" not in rendered and "Amy" not in rendered
    assert lines(client)[0].startswith("A: ") and lines(client)[1].startswith("B: ")
    assert len(lines(client)[0]) < 1000
    assert req.model == "cheap"


async def test_top_two_by_words_and_first_seen_order(engine):
    turns = [turn(1, "Small", "hi"), turn(2, "Big", "a b c d e"), turn(3, "Mid", "a b c d")]
    client = scripted()
    detection = await engine.detect_clinician(turns, llm=client)
    assert lines(client) == ["A: a b c d e", "B: a b c d"]
    assert detection.speaker == "Big"


@pytest.mark.parametrize("speakers", [[], ["S1"], ["S1", "unknown"]])
async def test_fewer_than_two_speakers_raises(engine, speakers):
    turns = [turn(i, s) for i, s in enumerate(speakers)]
    client = scripted()
    with pytest.raises(InputError):
        await engine.detect_clinician(turns, llm=client)
    assert client.received == []


async def test_records_metrics_and_model(engine):
    metrics = MetricsCollector()
    detection = await engine.detect_clinician(
        [turn(1, "S1"), turn(2, "S2")], llm=scripted(), metrics=metrics
    )
    assert metrics.snapshot()["calls"] == 1
    assert detection.model == "fixture"


async def test_stub_client_picks_first_speaker_unless_hinted(engine):
    turns = [turn(1, "S1"), turn(2, "S2")]
    ok = await engine.detect_clinician(turns, llm=fixture_client(MITI_EVALUATION))
    other = await engine.detect_clinician(turns, llm=fixture_client(MITI_EVALUATION, "client"))
    assert (ok.speaker, other.speaker) == ("S1", "S2")


async def test_speaker_first_heard_after_the_window_is_still_b(engine):
    turns = [turn(i, "Talker", "long long long") for i in range(12)] + [turn(99, "Late", "ok")]
    client = scripted("client")
    detection = await engine.detect_clinician(turns, llm=client)
    assert all(ln.startswith("A: ") for ln in lines(client))
    assert detection.speaker == "Late"
