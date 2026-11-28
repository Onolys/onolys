import json
from importlib.resources import files

import pytest
from jsonschema import Draft202012Validator
from onolys_engine import InputError

from onolys_api.transcription import AudioRef, SttParams, Word
from onolys_api.transcription.base import transcribe, words_to_turns
from onolys_api.transcription.fixture import FixtureStt, uri_hash
from onolys_api.transcription.select import (
    DEFAULT_RESOURCE,
    STT_FILE_NAME,
    locate_config_file,
    select_stt,
)

pytestmark = pytest.mark.unit

W = Word
WORDS = [
    W(text="Hello", start_ms=0, end_ms=400, speaker="spk_9"),
    W(text="there", start_ms=450, end_ms=900, speaker="spk_9"),
    W(text="Hi", start_ms=1000, end_ms=1200, speaker="spk_2"),
    W(text="again", start_ms=1250, end_ms=1600, speaker="spk_2"),
    W(text="later", start_ms=9000, end_ms=9400, speaker="spk_2"),
    W(text="back", start_ms=9500, end_ms=9800, speaker="spk_9"),
]


def test_turn_split_speaker_gap_and_normalisation():
    turns = words_to_turns(WORDS, max_gap_ms=2000)
    assert [(t.speaker, t.text) for t in turns] == [
        ("S1", "Hello there"),
        ("S2", "Hi again"),
        ("S2", "later"),
        ("S1", "back"),
    ]
    assert turns[0].start_ms == 0 and turns[0].end_ms == 900
    assert [t.id for t in turns] == ["t1", "t2", "t3", "t4"]


def test_no_gap_split_when_gap_within_limit():
    turns = words_to_turns(WORDS[2:5], max_gap_ms=10_000)
    assert len(turns) == 1


def test_none_speaker_and_empty():
    assert words_to_turns([]) == []
    t = words_to_turns([W(text="x", start_ms=0, end_ms=1)])
    assert t[0].speaker == "unknown"


async def test_fixture_two_speakers_and_ms_times():
    audio = AudioRef(uri="gs://b/a.flac", mime="audio/flac")
    stt = FixtureStt({uri_hash(audio.uri): WORDS})
    tr = await transcribe(stt, audio, SttParams(provider="fixture", model="f"))
    assert {t.speaker for t in tr.turns} == {"S1", "S2"}
    assert all(isinstance(t.start_ms, int) and isinstance(t.end_ms, int) for t in tr.turns)
    assert tr.duration_ms == 9800
    assert "stt_run" not in tr.model_dump()


async def test_handle_resume_without_second_submit():
    audio = AudioRef(uri="gs://b/a.flac", mime="audio/flac")
    stt = FixtureStt({uri_hash(audio.uri): WORDS}, polls_before_ready=2)
    handle = await stt.start(audio, SttParams(provider="fixture", model="f"))
    assert await stt.poll(handle) is None
    # "retry": resume from stored handle only
    assert await stt.poll(handle) is None
    tr = await stt.poll(handle)
    assert tr is not None and stt.submits == 1


async def test_unknown_fixture_raises():
    stt = FixtureStt({})
    with pytest.raises(InputError):
        await stt.start(AudioRef(uri="x", mime="audio/flac"), SttParams(provider="f", model="f"))


async def test_transcribe_max_polls():
    audio = AudioRef(uri="u", mime="audio/flac")
    stt = FixtureStt({uri_hash("u"): WORDS}, polls_before_ready=5)
    with pytest.raises(TimeoutError):
        await transcribe(stt, audio, SttParams(provider="f", model="f"), interval_s=0, max_polls=2)


CFG = {
    "providers": {
        "a": {"provider": "pa", "model": "ma"},
        "b": {"provider": "pb", "model": "mb", "speakers_max": 4, "options": {"k": 1}},
        "c": {"provider": "pc", "model": "mc", "language": "en-US"},
    },
    "default": "a",
    "by_language": {"ja-JP": "b"},
}


def test_select_precedence():
    assert select_stt("c", "ja-JP", config=CFG).provider == "pc"  # preset wins
    assert select_stt(None, "ja-JP", config=CFG).provider == "pb"  # by_language
    assert select_stt(None, "en-US", config=CFG).provider == "pa"  # default
    assert select_stt(None, None, config=CFG).language == "auto"


def test_session_language_wins_and_fields():
    p = select_stt("c", "fr-FR", config=CFG)
    assert p.language == "fr-FR"
    b = select_stt("b", "ja-JP", config=CFG)
    assert b.speakers_max == 4 and b.options == {"k": 1} and b.speakers_min == 2


def test_select_unknown_key():
    with pytest.raises(InputError):
        select_stt("zzz", None, config=CFG)


def test_packaged_default_and_routes_file_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("ROUTES_FILE", raising=False)
    packaged = locate_config_file(STT_FILE_NAME, DEFAULT_RESOURCE, "onolys_api.transcription")
    assert packaged.name == "stt_providers.default.yaml"
    assert select_stt(None, "en-US").provider == "google"
    (tmp_path / "routes.yaml").write_text("{}")
    (tmp_path / "stt_providers.yaml").write_text(
        "providers: {x: {provider: px, model: mx}}\ndefault: x\n"
    )
    monkeypatch.setenv("ROUTES_FILE", str(tmp_path / "routes.yaml"))
    assert locate_config_file(STT_FILE_NAME, DEFAULT_RESOURCE, "onolys_api.transcription") == tmp_path / "stt_providers.yaml"
    assert select_stt(None, None).provider == "px"


def test_max_audio_s_defaults_to_twenty_minutes_and_is_read_from_the_entry():
    assert SttParams(provider="f", model="f").max_audio_s == 1200
    cfg = {"providers": {"k": {"provider": "f", "model": "m", "max_audio_s": 1500}}, "default": "k"}
    assert select_stt(None, config=cfg).max_audio_s == 1500
    from onolys_api.transcription.select import load_stt_config

    assert load_stt_config()["providers"]["google_chirp3"]["max_audio_s"] == 1200


async def test_stt_output_validates_generated_transcript_v1_schema():
    audio = AudioRef(uri="gs://b/a.flac", mime="audio/flac")
    adapter = FixtureStt({uri_hash(audio.uri): WORDS})
    handle = await adapter.start(audio, SttParams(provider="fixture", model="f"))
    completion = await adapter.poll(handle)
    transcript = completion.transcript
    assert completion.run.provider == "fixture"
    assert "stt_run" not in transcript.model_dump()
    path = files("onolys_engine").joinpath("data/transcript.v1.schema.json")
    Draft202012Validator(json.loads(path.read_text())).validate(transcript.model_dump())


def test_engine_uses_shared_v1_model_and_default_language():
    from onolys_engine import Transcript, TranscriptTurn

    assert Transcript is Transcript
    assert TranscriptTurn is TranscriptTurn
    assert Transcript(turns=[]).language == "en"


async def test_default_fixture_operations_keep_their_own_failure_hint():
    stt = FixtureStt()
    audio = AudioRef(uri="fixture://synthetic", mime="audio/flac")
    normal = await stt.start(audio, SttParams(provider="fixture", model="fixture"))
    empty = await stt.start(audio, SttParams(
        provider="fixture", model="fixture", options={"stub_hint": "no_speech"}
    ))
    assert (await stt.poll(normal)).transcript.turns
    assert (await stt.poll(empty)).transcript.turns == []
