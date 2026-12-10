"""Voice relay: `wss://<voice-host>/v1/voice/{interview_id}`.

The relay owns the persona prompt, the upstream session and the clock. Nothing from the scenario
(prompt, hidden_info, rules) is ever sent to the client or logged. Protocol:
Authorize the Origin and the Firebase ID token offered in the WebSocket handshake.
C->S binary PCM16 16 kHz, `{type:end}`;
S->C `ready`, binary PCM16 24 kHz, `ai_speaking`, `interrupted`, `warn`, `time_up`, `error`.
"""

import asyncio
import contextlib
import json
import logging
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import anyio
from fastapi import WebSocket
from google.api_core.exceptions import GoogleAPIError
from starlette.websockets import WebSocketDisconnect, WebSocketState

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.external.voice.provider import (
    AudioOut,
    Clock,
    Closed,
    ConnectedTimer,
    GoAway,
    Interrupted,
    ResumptionHandle,
    TurnComplete,
    VoiceProviderError,
    VoiceSession,
    build_system_prompt,
    select_voice,
)
from onolys_api.utils import log
from onolys_api.utils.constants import (
    INTERVIEW_ABANDONED,
    INTERVIEW_ENDED,
    INTERVIEW_LIVE,
    INTERVIEW_OPEN_STATES,
    RELAY_AUTH_TIMEOUT_S,
    RELAY_FIREBASE_PROTOCOL_PREFIX,
    RELAY_MAX_AUTH_TOKEN_BYTES,
    RELAY_MAX_REOPENS,
    RELAY_MAX_TEXT_FRAME_BYTES,
    RELAY_POLL_INTERVAL_S,
    RELAY_REOPEN_BACKOFF_S,
    RELAY_SUBPROTOCOL,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError
from onolys_api.voice import docs as interview_docs
from onolys_api.voice import service
from onolys_api.voice.docs import InterviewDoc
from onolys_api.voice.service import settle_interview

CLOSE_POLICY, CLOSE_TOO_BIG = 1008, 1009
CLOSE_FORBIDDEN, CLOSE_NOT_FOUND, CLOSE_NOT_LIVE = 4403, 4404, 4409

class Outcome(StrEnum):
    """The relay task or condition that ended an interview connection."""

    UP = "up"
    DOWN = "down"
    TIMER = "timer"
    POLL = "poll"
    STOP = "stop"
    END = "end"
    CLIENT_DROP = "client_drop"
    TIME_UP = "time_up"
    NOT_LIVE = "not_live"


@dataclass
class Connection:
    """One live client connection of an interview on this instance (for takeover)."""

    stop: asyncio.Event = field(default_factory=asyncio.Event)
    done: asyncio.Event = field(default_factory=asyncio.Event)
    superseded: bool = False


async def _io(fn, *args):
    """Run a blocking call in a worker thread so the WebSocket loop can continue."""
    return await anyio.to_thread.run_sync(fn, *args)


class Relay:
    """Bridge a practice interview to the voice provider and track its connection lease."""
    def __init__(self, ws: WebSocket, iid: str) -> None:
        self.ws = ws
        self.iid = iid
        st = ws.app.state
        self.settings = st.settings
        self.db = st.db
        self.clock: Clock = st.voice_clock
        self._send_lock = asyncio.Lock()
        self.session: VoiceSession | None = None
        self.handle: str | None = None
        self.ai_speaking = False
        self.uid = ""
        self.conn_id = ""

    # ---- client frames ----

    async def _send(self, fn, payload) -> None:
        """Serialize socket writes and translate a disconnect noticed during a send."""
        async with self._send_lock:
            if self.ws.application_state == WebSocketState.CONNECTED:
                try:
                    await fn(payload)
                except (RuntimeError, WebSocketDisconnect):
                    # the client went away and this send noticed first: same as a receive-side drop
                    raise _Fatal(Outcome.CLIENT_DROP) from None

    async def send_json(self, obj: dict[str, Any]) -> None:
        """Encode a control event as a WebSocket text frame."""
        await self._send(self.ws.send_text, json.dumps(obj))

    async def send_audio(self, pcm: bytes) -> None:
        """Forward raw PCM in a binary WebSocket frame."""
        await self._send(self.ws.send_bytes, pcm)

    async def fail(self, code: ErrorCode, close: int) -> None:
        """Try to send a public error event before closing with the given WebSocket status."""
        with contextlib.suppress(Exception):
            await self.send_json({"type": "error", "code": code.code})
        await self.close(close)

    async def close(self, code: int = 1000) -> None:
        """End the socket if still connected, tolerating errors during teardown."""
        with contextlib.suppress(Exception):
            if self.ws.application_state == WebSocketState.CONNECTED:
                await self.ws.close(code)

    # ---- connection ----

    async def authenticate(self) -> str | None:
        """Verify the Firebase token offered as a WebSocket subprotocol before the timeout."""
        protocols = self.ws.scope.get("subprotocols", [])
        if len(protocols) != 2 or RELAY_SUBPROTOCOL not in protocols:
            return None
        offer = protocols[1] if protocols[0] == RELAY_SUBPROTOCOL else protocols[0]
        if not offer.startswith(RELAY_FIREBASE_PROTOCOL_PREFIX):
            return None
        token = offer.removeprefix(RELAY_FIREBASE_PROTOCOL_PREFIX)
        if not token or len(token) > RELAY_MAX_AUTH_TOKEN_BYTES:
            return None
        try:
            # Close the handshake on timeout while the synchronous verifier winds down.
            user = await asyncio.wait_for(
                asyncio.to_thread(self.ws.app.state.auth.authenticate, token),
                RELAY_AUTH_TIMEOUT_S,
            )
        except (ApiError, GoogleAPIError, ConnectionError, TimeoutError) as exc:
            if not isinstance(exc, ApiError) or exc.status >= 500:
                log.emit("relay_auth_failed", logging.WARNING, exc=log.unwrap_exception(exc))
            return None
        return user.uid

    def _params(self, doc: InterviewDoc):
        """Build provider settings from the scenario, selected voice and saved resume handle."""
        sc = self.ws.app.state.scenarios[doc.scenario_id]
        return select_voice(
            voice=doc.voice,
            language=sc["language"],
            system_prompt=build_system_prompt(sc),
            resumption_handle=self.handle,
            config=self.ws.app.state.voice_config,
        )

    async def run(self) -> None:
        """Authorize the socket and check trial ownership before replacing a local connection."""
        st = self.ws.app.state
        origin = self.ws.headers.get("origin")
        if origin not in self.settings.cors_origins:
            await self.ws.close(CLOSE_FORBIDDEN)  # before accept: the handshake is refused (403)
            return
        uid = await self.authenticate()
        if uid is None:
            await self.ws.close(CLOSE_FORBIDDEN)
            return
        # Select only the application protocol so the credential stays in the request.
        await self.ws.accept(subprotocol=RELAY_SUBPROTOCOL)
        self.uid = uid
        try:  # ownership first: a non-owner must not even cut the owner's socket
            await _io(interview_docs.get_interview, self.db, uid, self.iid)
        except NotFoundError:
            # same for foreign and missing
            await self.fail(ErrorCode.NOT_FOUND, CLOSE_NOT_FOUND)
            return

        registry: dict[str, Connection] = st.voice_connections
        old = registry.get(self.iid)
        if old is not None:  # same interview already connected here (half-open socket): take over
            old.superseded = True
            old.stop.set()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(old.done.wait(), 5)
        conn = Connection()
        registry[self.iid] = conn
        try:
            await self._serve(conn)
        except Exception as e:  # noqa: BLE001
            log.emit("voice_error", logging.ERROR, exc=e)
            await self.fail(ErrorCode.INTERNAL_ERROR, 1011)
        finally:
            if registry.get(self.iid) is conn:
                del registry[self.iid]
            conn.done.set()

    async def _serve(self, conn: Connection) -> None:
        """Claim an eligible trial and run the audio relay until it ends or needs a reconnect."""
        settings = self.settings
        try:
            doc = await _io(interview_docs.get_interview, self.db, self.uid, self.iid)
        except NotFoundError:
            # same for foreign and missing
            await self.fail(ErrorCode.NOT_FOUND, CLOSE_NOT_FOUND)
            return
        if doc.state not in INTERVIEW_OPEN_STATES:
            await self.fail(ErrorCode.INVALID_STATE, CLOSE_NOT_LIVE)
            return
        sc_ok = doc.scenario_id in self.ws.app.state.scenarios
        if not sc_ok:
            await self.fail(ErrorCode.INVALID_STATE, CLOSE_NOT_LIVE)
            return

        resumed = doc.state == INTERVIEW_LIVE
        start_window = settings.ai_max_seconds + settings.ai_reconnect_seconds
        if not resumed and (self.clock.wall() - doc.created_at).total_seconds() > start_window:
            # never went live and the picker has been open too long: refundable, not a live
            # interview (the sweep's ceiling would cut it off mid-call)
            await _io(
                settle_interview, self.db, settings, self.uid, self.iid, INTERVIEW_ABANDONED,
                self.clock.wall(),
            )  # fmt: skip
            await self.fail(ErrorCode.INVALID_STATE, CLOSE_NOT_LIVE)
            return
        if resumed and doc.disconnected_at is not None:
            gap = (self.clock.wall() - doc.disconnected_at).total_seconds()
            if gap > settings.ai_reconnect_seconds:  # too late: the interview ends as it was
                await _io(
                    settle_interview, self.db, settings, self.uid, self.iid, INTERVIEW_ENDED,
                    self.clock.wall(),
                )  # fmt: skip
                await self.fail(ErrorCode.INVALID_STATE, CLOSE_NOT_LIVE)
                return
        if doc.connects >= settings.ai_max_connects:  # a reconnect loop: end it as it stands
            await _io(
                settle_interview, self.db, settings, self.uid, self.iid, INTERVIEW_ENDED,
                self.clock.wall(),
            )  # fmt: skip
            await self.fail(ErrorCode.INVALID_STATE, CLOSE_NOT_LIVE)
            return
        carried = doc.duration_s or 0.0
        if carried >= settings.ai_max_seconds:
            await self._finish(carried)
            await self.fail(ErrorCode.INVALID_STATE, CLOSE_NOT_LIVE)
            return
        self.handle = doc.resumption_handle if resumed else None
        self.conn_id = uuid.uuid4().hex

        live_fields: dict[str, Any] = {
            "disconnected_at": None,
            "conn_id": self.conn_id,
            "duration_s": carried,
            "seen_at": self.clock.wall(),
            "connects": doc.connects + 1,
            "relay": {
                "relay_version": settings.git_sha or None,
                "relay_revision": settings.revision or None,
            },
        }
        if not resumed:
            live_fields["live_at"] = self.clock.wall()  # the sweep's ceiling counts from here
        won = await _io(
            service.transition_interview, self.db, self.uid, self.iid,
            INTERVIEW_OPEN_STATES, INTERVIEW_LIVE,
            live_fields,
        )  # fmt: skip
        if won is None:
            await self.fail(ErrorCode.INVALID_STATE, CLOSE_NOT_LIVE)
            return

        timer = ConnectedTimer(self.clock, carried)
        try:
            await self._open_upstream(doc)
        except VoiceProviderError:
            await self._checkpoint(timer, disconnected=True)
            await self.fail(ErrorCode.UPSTREAM_UNAVAILABLE, 1011)
            return
        log.emit("voice_open", outcome="resumed" if resumed else "new")
        try:
            await self.send_json({
                "type": "ready", "resumed": resumed, "elapsed_s": round(timer.elapsed(), 3),
                "max_s": settings.ai_max_seconds, "warn_s": settings.ai_warn_seconds,
            })  # fmt: skip
        except _Fatal:  # the client vanished before `ready`
            await self._close_upstream()
            await self._checkpoint(timer, disconnected=True)
            return

        tasks = {
            Outcome.UP: asyncio.create_task(self._pump_up(), name="up"),
            Outcome.DOWN: asyncio.create_task(self._pump_down(doc, timer), name="down"),
            Outcome.TIMER: asyncio.create_task(self._run_timer(timer), name="timer"),
            Outcome.POLL: asyncio.create_task(self._run_poll(timer), name="poll"),
            Outcome.STOP: asyncio.create_task(conn.stop.wait(), name="stop"),
        }
        outcome: Outcome | ErrorCode = Outcome.CLIENT_DROP
        try:
            done, _ = await asyncio.wait(tasks.values(), return_when=asyncio.FIRST_COMPLETED)
            for name, t in tasks.items():
                if t in done:
                    outcome = name
                    if name is not Outcome.STOP and t.exception() is not None:
                        exc = t.exception()
                        if isinstance(exc, _Fatal):
                            outcome = exc.outcome
                        else:
                            raise exc
                    elif name is not Outcome.STOP:
                        outcome = t.result() or name
        finally:
            for t in tasks.values():
                t.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)
            await self._close_upstream()

        elapsed = min(timer.elapsed(), float(settings.ai_max_seconds))
        if outcome is Outcome.NOT_LIVE:
            # A different connection or settlement owns it. Skip the checkpoint.
            await self.fail(ErrorCode.INVALID_STATE, CLOSE_NOT_LIVE)
        elif outcome is Outcome.TIME_UP:
            await self._finish(float(settings.ai_max_seconds))
            await self.close(1000)
        elif outcome is Outcome.END:
            await self._finish(elapsed)
            await self.close(1000)
        elif outcome is ErrorCode.UPSTREAM_UNAVAILABLE:
            await self._checkpoint(timer, disconnected=True)
            await self.fail(ErrorCode.UPSTREAM_UNAVAILABLE, 1011)
        elif conn.superseded:
            await self._checkpoint(timer, disconnected=False)
            await self.close(1000)
        else:  # client dropped: keep the interview live for a re-attach
            await self._checkpoint(timer, disconnected=True)
        log.emit("voice_close", outcome=outcome, elapsed_s=round(elapsed, 1))

    # ---- state ----

    async def _checkpoint(self, timer: ConnectedTimer, *, disconnected: bool) -> bool:
        """Persist progress. One lease-guarded write: only the connection that holds the
        interview's `conn_id` may write, so a stale or superseded connection (here or on another
        instance) can never overwrite the new owner's duration, handle or `disconnected_at`.
        False when the lease is gone (or the interview is) and nothing was written."""
        fields: dict[str, Any] = {
            "duration_s": min(timer.elapsed(), float(self.settings.ai_max_seconds)),
            "resumption_handle": self.handle,
            "seen_at": self.clock.wall(),
            # a final checkpoint marks the drop; a live one clears any earlier mark
            "disconnected_at": self.clock.wall() if disconnected else None,
        }
        try:
            return await _io(
                service.update_interview_if_conn, self.db, self.uid, self.iid, self.conn_id, fields
            )
        except NotFoundError:
            return False

    async def _finish(self, duration_s: float) -> None:
        """Settle the trial with its final connected time and check the lease if held."""
        await _io(
            settle_interview, self.db, self.settings, self.uid, self.iid, INTERVIEW_ENDED,
            self.clock.wall(), duration_s, self.conn_id or None,
        )  # fmt: skip

    # ---- upstream ----

    async def _open_upstream(self, doc: InterviewDoc) -> None:
        """Start a provider session with the current scenario settings and resume handle."""
        voice = self.ws.app.state.voice_adapter
        self.session = await voice.open(self._params(doc))

    async def _close_upstream(self) -> None:
        """Detach the provider session before attempting to close it."""
        s, self.session = self.session, None
        if s is not None:
            with contextlib.suppress(Exception):
                await s.close()

    async def _pump_up(self) -> Outcome | ErrorCode | None:
        """Limit microphone traffic, mute it during AI speech if enabled and watch for end."""
        gate = self.settings.ai_mic_gate
        max_frame = self.settings.ai_max_frame_bytes
        max_rate = self.settings.ai_max_audio_bytes_per_s
        window_start, window_bytes = self.clock.monotonic(), 0
        while True:
            msg = await self.ws.receive()
            if msg["type"] == "websocket.disconnect":
                return Outcome.CLIENT_DROP
            data = msg.get("bytes")
            if data is not None:
                if len(data) > max_frame:
                    await self.fail(ErrorCode.BODY_TOO_LARGE, CLOSE_TOO_BIG)
                    return ErrorCode.BODY_TOO_LARGE
                now = self.clock.monotonic()
                if now - window_start >= 1.0:
                    window_start, window_bytes = now, 0
                window_bytes += len(data)
                if window_bytes > max_rate:
                    await self.fail(ErrorCode.RATE_LIMITED, CLOSE_POLICY)
                    return ErrorCode.RATE_LIMITED
                if gate and self.ai_speaking:
                    continue
                s = self.session
                if s is not None:
                    with contextlib.suppress(VoiceProviderError):
                        await s.send_audio(data)  # a dying upstream is the down pump's concern
                continue
            text = msg.get("text")
            if text is None:
                continue
            if len(text) > RELAY_MAX_TEXT_FRAME_BYTES:
                await self.fail(ErrorCode.BODY_TOO_LARGE, CLOSE_TOO_BIG)
                return ErrorCode.BODY_TOO_LARGE
            try:
                obj = json.loads(text)
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("type") == "end":
                return Outcome.END

    async def _set_speaking(self, on: bool) -> None:
        """Tell the client when AI speech starts or stops and update the microphone gate."""
        if on != self.ai_speaking:
            self.ai_speaking = on
            await self.send_json({"type": "ai_speaking", "on": on})

    async def _pump_down(self, doc: InterviewDoc, timer: ConnectedTimer) -> str | None:
        """Forward provider events and resume the voice session after transient drops.
        Stop reopening if repeated sessions produce no usable output."""
        fruitless = 0
        while True:
            session = self.session
            reopen = False
            if session is None:
                raise _Fatal(ErrorCode.UPSTREAM_UNAVAILABLE)
            try:
                async for ev in session.events():
                    if isinstance(ev, (AudioOut, TurnComplete, Interrupted, ResumptionHandle)):
                        fruitless = 0  # only real content proves the upstream works
                    if isinstance(ev, AudioOut):
                        await self._set_speaking(True)
                        await self.send_audio(ev.pcm24k)
                    elif isinstance(ev, Interrupted):
                        await self._set_speaking(False)
                        await self.send_json({"type": "interrupted"})
                    elif isinstance(ev, TurnComplete):
                        await self._set_speaking(False)
                    elif isinstance(ev, ResumptionHandle):
                        self.handle = ev.h
                        if not await self._checkpoint(timer, disconnected=False):
                            raise _Fatal(Outcome.NOT_LIVE)  # another connection owns it now
                    elif isinstance(ev, GoAway):
                        reopen = True
                        break
                    elif isinstance(ev, Closed):
                        reopen = True
                        break
                else:
                    reopen = True
            except VoiceProviderError:
                reopen = True
            if not reopen:
                return None
            fruitless += 1
            if fruitless > RELAY_MAX_REOPENS:
                raise _Fatal(ErrorCode.UPSTREAM_UNAVAILABLE)
            await self._close_upstream()
            await self._set_speaking(False)
            if fruitless > 1:  # a session that dies right after open: do not hot-loop
                await asyncio.sleep(RELAY_REOPEN_BACKOFF_S * (fruitless - 1))
            try:
                await self._open_upstream(doc)
            except VoiceProviderError:
                raise _Fatal(ErrorCode.UPSTREAM_UNAVAILABLE) from None

    # ---- clock ----

    async def _run_poll(self, timer: ConnectedTimer) -> None:
        """Every poll interval: stop if the interview left `live` (End, abandon, sweep) or another
        connection took the lease; else checkpoint, so the stored duration is never far stale."""
        while True:
            await self.clock.sleep(RELAY_POLL_INTERVAL_S)
            try:
                doc = await _io(interview_docs.get_interview, self.db, self.uid, self.iid)
            except NotFoundError:
                raise _Fatal(Outcome.NOT_LIVE) from None
            if doc.state != INTERVIEW_LIVE or doc.conn_id != self.conn_id:
                raise _Fatal(Outcome.NOT_LIVE)
            checkpoint = asyncio.create_task(self._checkpoint(timer, disconnected=False))
            try:
                current = await asyncio.shield(checkpoint)
            except asyncio.CancelledError:
                # The database thread keeps running after its awaiter is cancelled. Drain it
                # before the caller writes its final disconnect checkpoint or settlement.
                await asyncio.gather(checkpoint, return_exceptions=True)
                raise
            if not current:
                raise _Fatal(Outcome.NOT_LIVE)

    async def _run_timer(self, timer: ConnectedTimer) -> Outcome:
        """Warn the client at the configured threshold and signal when connected time runs out."""
        s = self.settings
        if timer.elapsed() < s.ai_warn_seconds:
            await self.clock.sleep(s.ai_warn_seconds - timer.elapsed())
            await self.send_json({"type": "warn", "at_s": s.ai_warn_seconds})
        await self.clock.sleep(max(0.0, s.ai_max_seconds - timer.elapsed()))
        await self.send_json({"type": "time_up"})
        return Outcome.TIME_UP


class _Fatal(Exception):
    """Carries the outcome that stops the current connection's work: an internal `Outcome`, or
    the `ErrorCode` the client is told."""
    def __init__(self, outcome: Outcome | ErrorCode) -> None:
        super().__init__(outcome.code if isinstance(outcome, ErrorCode) else outcome)
        self.outcome = outcome


__all__ = ["Relay"]
