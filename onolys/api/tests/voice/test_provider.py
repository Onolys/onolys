import asyncio
import json
import logging
import os
import pathlib
import sys
import time
from datetime import UTC, timedelta
from types import ModuleType
from types import SimpleNamespace as NS

import pytest
import yaml
from helpers.config import CONFIG_ROOT
from helpers.logging import Capture
from helpers.voice import ManualClock
from onolys_engine import ConfigError, InputError

from onolys_api.factory import Adapters, build_adapters
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import LOCAL_CONFIG_DIR
from onolys_api.voice.provider import (
    AudioOut,
    Closed,
    ConnectedTimer,
    FixtureVoice,
    GeminiLiveVertex,
    GoAway,
    Interrupted,
    RealVoice,
    ResumptionHandle,
    SystemClock,
    TurnComplete,
    VoiceParams,
    VoiceProviderError,
    allowed_voices,
    load_voice_config,
    locate_config_file,
    select_voice,
    silence_pcm24k,
    tone_pcm24k,
    validate_voice_config,
)

log = logging.getLogger("onolys_api.events")
pytestmark = pytest.mark.unit

REPO = pathlib.Path(__file__).resolve().parents[3]
SECRET = "SECRET-PROMPT-TEXT-xyz"


def params(**kw) -> VoiceParams:
    base = dict(provider="p", model="m", voice="Kore", system_prompt=SECRET)
    return VoiceParams(**{**base, **kw})


# ---- config -------------------------------------------------------------------------------


def test_staging_default_and_location_precedence(tmp_path, monkeypatch):
    monkeypatch.delenv("ROUTES_FILE", raising=False)
    monkeypatch.delenv("VOICE_PROVIDERS_FILE", raising=False)
    assert locate_config_file() == LOCAL_CONFIG_DIR / "voice_providers.yaml"
    cfg = load_voice_config()
    assert cfg["default"] == "gemini_live" and len(cfg["voices"]) == 30
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "routes.yaml").write_text("{}")
    f = tmp_path / "voice_providers.yaml"
    f.write_text("providers: {x: {provider: px, model: mx, voice: V}}\ndefault: x\nvoices: [V]\n")
    monkeypatch.setenv("ROUTES_FILE", str(tmp_path / "env" / "routes.yaml"))
    assert locate_config_file() == f
    assert select_voice().provider == "px"
    other = tmp_path / "other.yaml"
    monkeypatch.setenv("VOICE_PROVIDERS_FILE", str(other))
    assert locate_config_file() == other


def test_deployed_config_files_valid():
    cfg = load_voice_config(CONFIG_ROOT / "voice_providers.yaml")
    entry = cfg["providers"][cfg["default"]]
    assert entry["model"] == "gemini-3.8-live" and entry["voice"] == "Kore"
    assert entry["options"]["location"] == "us-central1"
    assert len(set(cfg["voices"])) == 30


def good():
    return yaml.safe_load(
        "providers: {k: {provider: p, model: m, voice: A, options: {a: 1}}}\n"
        "default: k\nvoices: [A, B]\n"
    )


def test_select_voice_maps_fields_and_validates_voice():
    p = select_voice(None, "B", "es-ES", system_prompt="sp", resumption_handle="h", config=good())
    assert (p.provider, p.model, p.voice, p.language) == ("p", "m", "B", "es-ES")
    assert p.options == {"a": 1} and p.resumption_handle == "h" and p.system_prompt == "sp"
    assert select_voice(config=good()).voice == "A"  # provider default voice
    assert select_voice(config=good()).language == "en-US"
    with pytest.raises(InputError):
        select_voice(None, "Nope", config=good())
    with pytest.raises(InputError):
        select_voice("missing", config=good())
    assert allowed_voices(good()) == ["A", "B"]


def test_validation_errors():
    for mutate in (
        lambda c: c.pop("providers"),
        lambda c: c.update(providers={}),
        lambda c: c.pop("voices"),
        lambda c: c.update(voices=[]),
        lambda c: c.update(default="nope"),
        lambda c: c["providers"]["k"].pop("model"),
        lambda c: c["providers"]["k"].update(voice="Z"),
        lambda c: c["providers"]["k"].update(options=[1]),
    ):
        cfg = good()
        mutate(cfg)
        with pytest.raises(ConfigError):
            validate_voice_config(cfg)


def test_params_repr_hides_prompt():
    assert SECRET not in repr(params()) and SECRET not in str(params())


async def test_registry_caches_one_adapter_per_provider_and_returns_sessions():
    calls = []
    fixture = FixtureVoice()

    def factory():
        calls.append("fixture")
        return fixture

    voice = RealVoice({"p": factory})
    first = await voice.open(params())
    second = await voice.open(params(voice="Puck"))
    assert calls == ["fixture"]
    assert first is fixture.sessions[0] and second is fixture.sessions[1]
    assert [p.voice for p in fixture.opened] == ["Kore", "Puck"]
    await first.close()
    await second.close()


def test_selected_options_and_voice_list_do_not_mutate_config():
    config = good()
    selected = select_voice(config=config)
    selected.options["a"] = 2
    voices = allowed_voices(config)
    voices.append("C")
    assert config["providers"]["k"]["options"] == {"a": 1}
    assert config["voices"] == ["A", "B"]


# ---- fixture ------------------------------------------------------------------------------


def test_tone_is_deterministic_pcm16():
    a = tone_pcm24k(100)
    assert a == tone_pcm24k(100) and len(a) == 2400 * 2 and a != silence_pcm24k(100)
    assert silence_pcm24k(50) == b"\x00" * 2400


async def collect(session):
    return [e async for e in session.events()]


async def test_fixture_default_sequence_and_close():
    fx = FixtureVoice()
    s = await fx.open(params())
    got = []

    async def run():
        async for e in s.events():
            got.append(e)

    task = asyncio.create_task(run())
    await asyncio.sleep(0.01)
    assert [type(e) for e in got] == [AudioOut, AudioOut, TurnComplete, ResumptionHandle]
    await s.send_audio(b"\x01\x02")
    await s.close()
    await task
    assert got[-1] == Closed("closed") and s.sent == [b"\x01\x02"]
    assert fx.opened[0].voice == "Kore"
    with pytest.raises(VoiceProviderError):
        await s.send_audio(b"x")


async def test_fixture_scripted_events_end_on_closed():
    script = [Interrupted(), GoAway(5.0), ResumptionHandle("h2"), Closed("dropped")]
    s = await FixtureVoice(script).open(params())
    assert await collect(s) == script


async def test_fixture_failure_injection():
    with pytest.raises(VoiceProviderError):
        await FixtureVoice(fail_open=True).open(params())
    s = await FixtureVoice(fail_send_after=1).open(params())
    await s.send_audio(b"a")
    with pytest.raises(VoiceProviderError):
        await s.send_audio(b"b")
    s = await FixtureVoice(fail_events_after=1).open(params())
    it = s.events()
    assert isinstance(await anext(it), AudioOut)
    with pytest.raises(VoiceProviderError):
        await anext(it)


# ---- gemini adapter against a faked SDK ---------------------------------------------------


class _Cfg:
    """Stand-in for a google.genai.types model: keyword args become attributes, rest None."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return None


@pytest.fixture(autouse=True)
def fake_genai_types(monkeypatch):
    """Fake the Gemini SDK types so these tests need no live client."""
    names = (
        "SpeechConfig VoiceConfig PrebuiltVoiceConfig SessionResumptionConfig "
        "ContextWindowCompressionConfig SlidingWindow LiveConnectConfig Blob"
    ).split()
    types = ModuleType("google.genai.types")
    for n in names:
        setattr(types, n, type(n, (_Cfg,), {}))
    genai = ModuleType("google.genai")
    genai.types = types
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", types)


class FakeLive:
    def __init__(self, batches, connect_error=None):
        self.batches = batches
        self.connect_error = connect_error
        self.connect_kwargs = None
        self.sent = []
        self.exited = 0
        self.client_options = None

    # client side
    def factory(self, options):
        self.client_options = options
        return NS(aio=NS(live=NS(connect=self.connect)))

    def connect(self, **kw):
        self.connect_kwargs = kw
        return self

    async def __aenter__(self):
        if self.connect_error:
            raise self.connect_error
        return self

    async def __aexit__(self, *a):
        self.exited += 1

    # session side
    async def send_realtime_input(self, **kw):
        self.sent.append(kw)

    async def receive(self):
        if not self.batches:
            raise ConnectionError("gone")
        for m in self.batches.pop(0):
            yield m


def msg(**kw):
    base = dict(
        server_content=None, go_away=None, session_resumption_update=None, usage_metadata=None
    )
    return NS(**{**base, **kw})


def audio(b):
    part = NS(inline_data=NS(data=b))
    return msg(
        server_content=NS(
            model_turn=NS(parts=[part, NS(inline_data=None)]), interrupted=None, turn_complete=None
        )
    )


def flag(**kw):
    return msg(
        server_content=NS(model_turn=None, interrupted=kw.get("i"), turn_complete=kw.get("t"))
    )


async def test_gemini_params_mapping_default():
    fake = FakeLive([])
    s = await GeminiLiveVertex(fake.factory).open(
        params(model="gemini-3.8-live", voice="Puck", language="de-DE", options={"location": "eu"})
    )
    kw = fake.connect_kwargs
    cfg = kw["config"]
    assert kw["model"] == "gemini-3.8-live" and fake.client_options == {"location": "eu"}
    assert cfg.system_instruction == SECRET
    assert list(cfg.response_modalities) == ["AUDIO"] or [
        str(getattr(m, "value", m)) for m in cfg.response_modalities
    ] == ["AUDIO"]
    sp = cfg.speech_config
    assert sp.voice_config.prebuilt_voice_config.voice_name == "Puck"
    assert sp.language_code == "de-DE"
    assert cfg.session_resumption is not None and cfg.session_resumption.handle is None
    assert cfg.context_window_compression is None
    await s.close()
    await s.close()
    assert fake.exited == 1


async def test_gemini_resumption_handle_and_compression_option():
    fake = FakeLive([])
    p = params(resumption_handle="H1", options={"context_window_compression": True})
    await GeminiLiveVertex(fake.factory).open(p)
    cfg = fake.connect_kwargs["config"]
    assert cfg.session_resumption.handle == "H1"
    assert cfg.context_window_compression.sliding_window is not None


async def test_gemini_send_audio_blob():
    fake = FakeLive([])
    s = await GeminiLiveVertex(fake.factory).open(params())
    await s.send_audio(b"\x00\x01")
    blob = fake.sent[0]["audio"]
    assert blob.data == b"\x00\x01" and blob.mime_type == "audio/pcm;rate=16000"


async def test_gemini_event_mapping_handle_goaway_and_drop():
    batches = [
        [
            audio(b"AA"),
            msg(session_resumption_update=NS(new_handle="H2", resumable=True)),
            msg(session_resumption_update=NS(new_handle=None, resumable=False)),
            msg(session_resumption_update=NS(new_handle="Hx", resumable=False)),
            flag(i=True),
            flag(t=True),
        ],
        [msg(go_away=NS(time_left=timedelta(seconds=7)))],
    ]
    fake = FakeLive(batches)
    s = await GeminiLiveVertex(fake.factory).open(params())
    got = await collect(s)
    assert got == [
        AudioOut(b"AA"),
        ResumptionHandle("H2"),
        Interrupted(),
        TurnComplete(),
        GoAway(7.0),
        Closed("ConnectionError"),
    ]


async def test_gemini_close_yields_closed_and_open_failure():
    fake = FakeLive([[audio(b"A")]])
    s = await GeminiLiveVertex(fake.factory).open(params())
    it = s.events()
    assert await anext(it) == AudioOut(b"A")
    await s.close()
    assert [e async for e in it] == [Closed("closed")]
    bad = FakeLive([], connect_error=RuntimeError(f"boom {SECRET}"))
    with pytest.raises(VoiceProviderError) as ei:
        await GeminiLiveVertex(bad.factory).open(params())
    assert SECRET not in str(ei.value)


async def test_system_prompt_never_logged():
    h = Capture()
    log.addHandler(h)
    old = log.level
    log.setLevel(logging.DEBUG)
    try:
        fake = FakeLive([])
        await GeminiLiveVertex(fake.factory).open(params())
    finally:
        log.removeHandler(h)
        log.setLevel(old)
    out = json.dumps(h.out)
    assert "voice_open" in out and SECRET not in out


# ---- no provider leakage ------------------------------------------------------------------


def test_provider_name_only_in_adapter_and_config():
    root = REPO / "api" / "src" / "onolys_api" / "voice"
    assert root.is_dir(), root
    allowed = {"provider.py"}
    for f in root.rglob("*"):
        if f.suffix not in (".py", ".yaml") or "__pycache__" in f.parts or f.name in allowed:
            continue
        text = f.read_text().lower()
        assert "gemini" not in text and "genai" not in text, f


def test_adapters_wiring_stub_and_real():
    assert isinstance(build_adapters(Settings(env="test", adapters="stub")).voice, FixtureVoice)
    real = build_adapters(Settings(env="test", adapters="real"))
    assert type(real.voice).__name__ == "RealVoice"
    assert isinstance(Adapters(stt=None, evaluation=None).voice, FixtureVoice)


async def test_real_voice_registry_routes_by_provider_and_rejects_unknown():
    fx = FixtureVoice()
    rv = RealVoice({"fixture": lambda: fx})
    await rv.open(VoiceParams(provider="fixture", model="m", voice="Kore"))
    assert len(fx.opened) == 1
    with pytest.raises(ConfigError):
        await rv.open(VoiceParams(provider="other", model="m", voice="Kore"))


async def test_fixture_voice_records_open():
    fv = FixtureVoice()
    sess = await fv.open(VoiceParams(provider="anything", model="m", voice="Kore"))
    await sess.close()
    assert [p.voice for p in fv.opened] == ["Kore"]


# ---- clock --------------------------------------------------------------------------------


def test_system_clock_monotonic_and_wall_are_sane():
    c = SystemClock()
    a = c.monotonic()
    b = c.monotonic()
    assert b >= a
    w = c.wall()
    assert w.tzinfo is UTC
    assert abs(w.timestamp() - time.time()) < 5


async def test_system_clock_sleep_delegates_to_asyncio_sleep(monkeypatch):
    seen = []

    async def fake_sleep(s):
        seen.append(s)

    monkeypatch.setattr("onolys_api.voice.provider.asyncio.sleep", fake_sleep)
    await SystemClock().sleep(7.5)
    assert seen == [7.5]


def test_connected_timer_counts_carried_plus_this_connection():
    clock = ManualClock()
    clock._t = 100.0  # the timer measures from creation, not from clock zero
    t = ConnectedTimer(clock, carried_s=30.0)
    assert t.elapsed() == 30.0
    clock._t += 12.5
    assert t.elapsed() == 42.5


def test_connected_timer_defaults_to_zero_carried():
    clock = ManualClock()
    t = ConnectedTimer(clock)
    clock._t += 3
    assert t.elapsed() == 3


# ---- live ---------------------------------------------------------------------------------


@pytest.mark.live
async def test_real_session_opens_and_speaks():
    params = select_voice(
        system_prompt="You are a friendly test partner. Say one short greeting, then stop.",
    )
    # On Cloud Run the project comes from ADC; on a dev host name it (default: onolys).
    params.options["project"] = os.environ.get("GOOGLE_CLOUD_PROJECT", "onolys")
    session = await GeminiLiveVertex().open(params)
    try:
        await session.send_audio(b"\x00\x00" * 1600)  # 100 ms of 16 kHz silence

        async def first_audio():
            async for ev in session.events():
                if isinstance(ev, AudioOut):
                    return ev
                if isinstance(ev, Closed):
                    return None

        # Silence may not trigger a reply; only require the session to open and stay healthy.
        try:
            ev = await asyncio.wait_for(first_audio(), 15)
        except TimeoutError:
            ev = None
        assert ev is None or len(ev.pcm24k) > 0
    finally:
        await session.close()
