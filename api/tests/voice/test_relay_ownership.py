"""Relay ownership."""


import pytest
from helpers.auth import emulator_token
from helpers.voice import serve

from onolys_api.voice import interviews as voice_interviews
from voice.test_relay import Env as VoiceEnv
from voice.test_relay import connect, expect_close

pytestmark = pytest.mark.unit


async def test_oversized_first_frame_is_refused_before_auth(tmp_path, db_factory):
    env = VoiceEnv(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base, auth=False)
        # valid auth JSON, but padded far past any real token: refused unread, not authenticated
        await c.send({"type": "auth", "id_token": emulator_token('alice'), "pad": "x" * 70_000})
        await expect_close(c, 4401)
    assert env.voice.opened == []
    assert env.doc().state == "created"


async def test_binary_first_frame_is_unauthenticated(tmp_path, db_factory):
    env = VoiceEnv(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base, auth=False)
        await c.ws.send(b"\x00" * 10)
        await expect_close(c, 4401)


async def test_a_stale_connections_handle_checkpoint_cannot_overwrite_the_new_owner(tmp_path, db_factory):
    env = VoiceEnv(tmp_path, db_factory=db_factory)
    env.interview(
        state="live", conn_id="new-owner", resumption_handle="new-handle", duration_s=42.0
    )
    assert (
        voice_interviews.update_interview_if_conn(env.db,
            "alice", "i1", "stale-instance", {"resumption_handle": "old", "duration_s": 1.0}
        )
        is False
    )
    d = env.doc()
    assert d.resumption_handle == "new-handle" and d.duration_s == 42.0
