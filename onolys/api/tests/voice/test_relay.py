"""Client disconnect handling within the voice relay."""

import asyncio

import pytest
from starlette.websockets import WebSocketDisconnect, WebSocketState

import onolys_api.voice.relay as relay

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "exc",
    [
        RuntimeError("Unexpected ASGI message 'websocket.send', after sending 'websocket.close'"),
        WebSocketDisconnect(1006),
    ],
)
@pytest.mark.parametrize("kind", ["json", "audio"])
async def test_send_on_a_dropped_client_is_a_client_drop_not_an_internal_error(exc, kind):
    class Dead:
        application_state = WebSocketState.CONNECTED

        async def send_text(self, _):
            raise exc

        async def send_bytes(self, _):
            raise exc

    r = relay.Relay.__new__(relay.Relay)
    r.ws, r._send_lock = Dead(), asyncio.Lock()
    with pytest.raises(relay._Fatal) as ei:
        await (r.send_json({"type": "x"}) if kind == "json" else r.send_audio(b"\x00\x00"))
    assert ei.value.outcome == "client_drop"
