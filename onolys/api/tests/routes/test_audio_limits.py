"""GET /v1/upload-limits: server-published pre-check limits."""

from unittest.mock import Mock

import httpx
import pytest
from helpers.auth import emulator_token
from onolys_engine import MITI_MAX_CODED_MINUTES, MITI_MAX_CODED_WORDS

from onolys_api.app import create_app
from onolys_api.audio import rules as audio
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.utils import constants
from onolys_api.utils.audio_formats import sniff
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import MAX_UPLOAD_BYTES, SHORT_RECORDING_S


def test_unavailable_preset_config_is_not_papered_over_with_a_default_duration():
    presets = Mock()
    presets.resolve.side_effect = RuntimeError("private preset configuration")
    with pytest.raises(RuntimeError):
        audio.upload_limits(Settings(env="test"), presets)


def alice_headers():
    return {"Authorization": "Bearer " + emulator_token('alice')}


@pytest.fixture
async def ctx(tmp_path, *, db_factory):
    settings = Settings(env="test", service_mode="combined")
    app = create_app(
        settings, db=db_factory(LocalBlobStore(tmp_path / "b")), blobs=LocalBlobStore(tmp_path / "b2")
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        yield c, app, settings


async def test_values_match_constants(ctx):
    c, app, settings = ctx
    r = await c.get("/v1/upload-limits", headers=alice_headers())
    assert r.status_code == 200
    body = r.json()
    stt = app.state.presets.resolve(None, "en")[1]
    assert body["max_bytes"] == MAX_UPLOAD_BYTES
    assert body["max_duration_s"] == app.state.presets.max_audio_s(stt.provider, stt.model)
    assert (
        body["interview_max_duration_s"] == settings.ai_max_seconds + settings.ai_tolerance_seconds
    )
    assert body["short_warning_s"] == SHORT_RECORDING_S
    assert set(body) == {
        "max_bytes", "max_duration_s", "interview_max_duration_s", "short_warning_s",
        "extensions", "mime_types", "transcript_max_bytes", "transcript_min_words",
        "session_title_max_chars", "coded_max_duration_s", "coded_max_words",
    }  # fmt: skip
    assert body["coded_max_duration_s"] == MITI_MAX_CODED_MINUTES * 60
    assert body["coded_max_words"] == MITI_MAX_CODED_WORDS
    assert body["transcript_max_bytes"] == constants.MAX_TRANSCRIPT_BYTES
    assert body["transcript_min_words"] == constants.TRANSCRIPT_MIN_WORDS
    assert body["session_title_max_chars"] == constants.SESSION_TITLE_MAX_CHARS


async def test_requires_auth(ctx):
    c, _, _ = ctx
    assert (await c.get("/v1/upload-limits")).status_code == 401


async def test_served_types_equal_what_sniff_accepts(ctx):
    """Drift guard: every served extension/MIME resolves to a format sniff can return,
    and every format sniff can return is served."""
    c, _, _ = ctx
    body = (await c.get("/v1/upload-limits", headers=alice_headers())).json()
    sniffable = {
        sniff(h)
        for h in (
            b"RIFF\0\0\0\0WAVE", b"OggS", b"\x1a\x45\xdf\xa3", b"\0\0\0\0ftyp", b"ID3", b"\xff\xfb",
        )
    }  # fmt: skip
    assert None not in sniffable
    exts = {audio.resolve_format(None, e) for e in body["extensions"]}
    mimes = {audio.resolve_format(m, None) for m in body["mime_types"]}
    assert None not in exts | mimes
    assert exts == mimes == sniffable
    assert set(body["extensions"]) == set(audio.ACCEPTED_EXTENSIONS)
    assert set(body["mime_types"]) == set(audio.ACCEPTED_MIME_TYPES)
