"""`Engine.detect_clinician`: window prep, neutral labels, mapping back, failures."""

import pytest
import yaml
from helpers.litellm_capture import client as lite_client
from helpers.litellm_capture import mock_reply, route

from onolys_engine import (
    CLINICIAN_DETECTION_PIPELINE,
    ConfigError,
    Engine,
    FixtureClient,
    InputError,
    LLMBadOutput,
    MetricsCollector,
    fixture_client,
)
from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.transcript_v1 import TranscriptTurn
from onolys_engine.implementation.llm import DecisionRequest, LLMRequest
from onolys_engine.implementation.utils.constants import MITI_EVALUATION

pytestmark = pytest.mark.unit


def turn(i: int, speaker: str, text: str = "word") -> TranscriptTurn:
    return TranscriptTurn(id=f"t{i}", speaker=speaker, text=text)


def scripted(first_is: str = "clinician") -> FixtureClient:
    """A client that replies with a fixed role."""
    return FixtureClient(replies=lambda req: {"first_speaker_is": first_is})


@pytest.fixture
def engine(tmp_path) -> Engine:
    return from_pipeline(tmp_path, model="cheap", model_kind="chat", when="always")


def from_pipeline(folder, *, preceding_steps=(), **settings) -> Engine:
    steps = list(preceding_steps)
    if settings:
        engine = Engine.load(CLINICIAN_DETECTION_PIPELINE)
        source = engine.folder / "detect_clinician.md"
        (folder / source.name).write_bytes(source.read_bytes())
        steps.append({
            "use": "prepare.detect_clinician",
            "with": {"when": "clinician_unknown", "prompt": source.name, **settings},
        })
    (folder / "pipeline.yaml").write_text(yaml.safe_dump({"steps": steps}))
    return Engine.load(folder)


async def test_bundled_pipeline_declares_the_jev_route_and_missing_role_policy():
    engine = Engine.load(CLINICIAN_DETECTION_PIPELINE)
    assert engine.folder.name == CLINICIAN_DETECTION_PIPELINE
    assert CLINICIAN_DETECTION_PIPELINE not in Engine.evaluations()
    assert not Engine.load(MITI_EVALUATION).should_detect_clinician(None)
    with pytest.raises(ConfigError, match="has no protocol"):
        engine.protocol()
    client = fixture_client(CLINICIAN_DETECTION_PIPELINE)
    assert engine.clinician_detection_model == "typesafe/jev-1.14.0"
    assert engine.should_detect_clinician(None)
    assert not engine.should_detect_clinician("S1")
    result = await engine.detect_clinician([turn(1, "S1"), turn(2, "S2")], llm=client)
    (request,) = client.received
    assert isinstance(request, DecisionRequest)
    assert request.model == engine.clinician_detection_model
    assert result.speaker == "S1"


async def test_classifier_failure_does_not_try_another_model():
    engine = Engine.load(CLINICIAN_DETECTION_PIPELINE)
    client = FixtureClient(error=LLMBadOutput("invalid classifier answer"))
    with pytest.raises(LLMBadOutput):
        await engine.detect_clinician([turn(1, "S1"), turn(2, "S2")], llm=client)
    (request,) = client.received
    assert isinstance(request, DecisionRequest)
    assert request.model == engine.clinician_detection_model


async def test_removed_step_refuses_even_an_explicit_model_override(tmp_path):
    engine = from_pipeline(tmp_path)
    client = scripted()
    assert engine.clinician_detection_model is None
    assert not engine.should_detect_clinician(None)
    with pytest.raises(ConfigError, match="does not declare clinician detection"):
        await engine.detect_clinician(
            [turn(1, "S1"), turn(2, "S2")], llm=client, model="cheap", model_kind="chat",
        )
    assert client.received == []


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"model": "", "model_kind": "chat"}, "non-empty"),
        ({"model": "cheap"}, "model_kind"),
        ({"model": "cheap", "model_kind": "wrong"}, "model_kind"),
        ({"model": "cheap", "model_kind": "chat", "when": "typo"}, "when"),
    ],
)
def test_invalid_detector_step_fails_at_pipeline_load(tmp_path, options, message):
    with pytest.raises(ConfigError, match=message):
        from_pipeline(tmp_path, **options)


async def test_detection_runs_the_configured_pipeline_before_contacting_model(tmp_path):
    @step("detection_test.reject_input")
    def reject_input(state):
        raise InputError("rejected by preceding step")

    engine = from_pipeline(
        tmp_path, preceding_steps=[{"use": "detection_test.reject_input"}],
        model="cheap", model_kind="chat",
    )
    client = scripted()
    with pytest.raises(InputError, match="rejected by preceding step"):
        await engine.detect_clinician([turn(1, "S1"), turn(2, "S2")], llm=client)
    assert client.received == []


def lines(client: FixtureClient) -> list[str]:
    req = client.received[0]
    assert isinstance(req, LLMRequest)
    return next(message.content for message in req.messages if message.role == "user").splitlines()


async def test_window_is_first_ten_turns_of_the_top_two_speakers(engine):
    turns = [turn(i, "S1" if i % 2 else "S2", f"w{i}") for i in range(30)]
    turns.insert(3, turn(100, "S3", "a short aside"))
    client = scripted()
    await engine.detect_clinician(turns, llm=client)
    assert lines(client) == [f"{'AB'[i % 2]}: w{i}" for i in range(10)]


async def test_all_turns_when_fewer_than_ten(engine):
    client = scripted()
    await engine.detect_clinician([turn(1, "S1"), turn(2, "S2"), turn(3, "S1")], llm=client)
    assert len(lines(client)) == 3


async def test_unknown_turns_are_dropped(engine):
    turns = [turn(1, "unknown", "mystery"), turn(2, "S1"), turn(3, "S2")]
    client = scripted()
    await engine.detect_clinician(turns, llm=client)
    assert "mystery" not in "\n".join(lines(client))
    assert len(lines(client)) == 2


@pytest.mark.parametrize("first_is", ["clinician", "client"])
async def test_mapping_returns_an_existing_label_in_both_outcomes(engine, first_is):
    turns = [turn(1, "Zed"), turn(2, "Amy"), turn(3, "Zed")]
    detection = await engine.detect_clinician(turns, llm=scripted(first_is))
    assert detection.first_speaker_is == first_is
    assert detection.speaker == ("Zed" if first_is == "clinician" else "Amy")
    assert detection.speaker in {"Zed", "Amy"}


async def test_prompt_contains_no_real_labels_and_caps_turn_text(engine):
    turns = [turn(1, "Zed", "x" * 5000), turn(2, "Amy", "hello")]
    client = scripted()
    await engine.detect_clinician(turns, llm=client)
    req = client.received[0]
    assert isinstance(req, LLMRequest)
    system, dialogue = req.messages
    assert (system.role, dialogue.role) == ("system", "user")
    rendered = system.content + dialogue.content
    assert "Zed" not in rendered and "Amy" not in rendered
    assert lines(client)[0].startswith("A: ") and lines(client)[1].startswith("B: ")
    assert len(lines(client)[0]) < 1000
    assert req.model == engine.clinician_detection_model == "cheap"
    assert engine.should_detect_clinician("Zed")
    assert req.response_model is not None
    schema = req.response_model.model_json_schema()
    assert schema["required"] == ["first_speaker_is"]
    assert schema["properties"]["first_speaker_is"]["enum"] == ["clinician", "client"]
    assert '"first_speaker_is"' in system.content
    assert '"clinician"' in system.content and '"client"' in system.content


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
    client = scripted()
    detection = await engine.detect_clinician(
        [turn(1, "S1"), turn(2, "S2")], llm=client, metrics=metrics, deadline=123.0,
    )
    assert metrics.snapshot()["calls"] == 1
    assert detection.model == "fixture"
    assert client.received[0].deadline == 123.0


async def test_anthropic_chat_adapter_rejects_an_invalid_role(engine):
    cheap = route(
        mock_reply('{"first_speaker_is": "observer"}'),
        litellm_id="anthropic/claude-sonnet-5-5",
        structured_output_mode="json_object",
    )
    with pytest.raises(LLMBadOutput):
        await engine.detect_clinician(
            [turn(1, "S1"), turn(2, "S2")], llm=lite_client({"cheap": cheap})
        )


async def test_stub_client_picks_first_speaker_unless_hinted(engine):
    turns = [turn(1, "S1"), turn(2, "S2")]
    ok = await engine.detect_clinician(turns, llm=fixture_client(CLINICIAN_DETECTION_PIPELINE))
    other = await engine.detect_clinician(turns, llm=fixture_client(CLINICIAN_DETECTION_PIPELINE, "client"))
    assert (ok.speaker, other.speaker) == ("S1", "S2")
    assert ok.probabilities is None and other.probabilities is None


async def test_classifier_uses_the_same_dialogue_without_the_chat_output_instructions(engine):
    turns = [turn(1, "RealClinician", "would you like to talk?"), turn(2, "RealClient", "yes")]
    chat, classifier = fixture_client(CLINICIAN_DETECTION_PIPELINE), fixture_client(CLINICIAN_DETECTION_PIPELINE, "client")
    await engine.detect_clinician(turns, llm=chat)
    metrics = MetricsCollector()
    detection = await engine.detect_clinician(
        turns, llm=classifier, model="jev", model_kind="classifier", metrics=metrics,
    )
    (request,) = classifier.received
    assert isinstance(request, DecisionRequest)
    assert request.model == "jev"
    assert request.input.splitlines() == lines(chat)
    (question,) = request.questions
    assert [choice for choice, _ in question.choices] == ["clinician", "client"]
    assert "JSON" not in question.instructions and "{{" not in question.instructions
    assert "RealClinician" not in request.input and "RealClient" not in request.input
    assert detection.speaker == "RealClient"
    assert detection.first_speaker_is == "client" and detection.model == "fixture"
    assert detection.probabilities == {"clinician": 0.1, "client": 0.9}
    assert metrics.snapshot()["calls"] == 1


async def test_speaker_first_heard_after_the_window_is_still_b(engine):
    turns = [turn(i, "Talker", "long long long") for i in range(12)] + [turn(99, "Late", "ok")]
    client = scripted("client")
    detection = await engine.detect_clinician(turns, llm=client)
    assert all(ln.startswith("A: ") for ln in lines(client))
    assert detection.speaker == "Late"
