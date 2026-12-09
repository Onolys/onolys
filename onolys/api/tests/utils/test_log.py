"""Logging: PHI-free structured lines, request and task context ids, end-to-end stderr shape."""

import asyncio
import hashlib
import hmac
import io
import json
import logging
import subprocess
import sys
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Depends, FastAPI
from google.api_core.exceptions import ServiceUnavailable
from helpers.logging import Capture, render
from helpers.providers import RecordingEvaluation
from helpers.settings import settings_from_env
from helpers.transcription import run_stt_fixture
from onolys_engine import (
    LOG_FIELDS,
    AllRunsFailed,
    Engine,
    FixtureClient,
    LLMUnavailable,
    RunOptions,
    RunRequest,
    Transcript,
    log_event,
)
from pipeline import test_run
from pipeline.test_run import CARD
from tasks import test_worker
from tasks.test_worker import SID, UID, payload, runner_with

from onolys_api.app import create_app
from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.stt.providers import FixtureStt, uri_hash
from onolys_api.external.stt.types import AudioRef, SttParams, Word
from onolys_api.sessions import docs as sessions_docs
from onolys_api.tasks.errors import PermanentError, RetryableError
from onolys_api.utils import log
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import MAX_MESSAGE_CHARS, MAX_VALUE_CHARS
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.http import RequestIdMiddleware
from onolys_api.utils.log import ALLOWED_FIELDS, PhiFilter

# --- logging ---

env = test_run.env
repo = test_worker.repo
CLIENT_LOGGERS = {"httpx", "httpcore", "asyncio"}
REQUIRED_FAILED = {"session_id", "run_id", "step", "error_code", "exc_class", "request_id"}


def lines(caplog) -> list[dict]:
    out = []
    for r in caplog.records:
        if r.name.startswith("onolys_api"):
            try:
                out.append(json.loads(render(r)))
            except ValueError:
                out.append({"_unstructured": render(r)})
    return out


def server_text(caplog) -> str:
    """Server-side lines only: httpx/asyncio lines are the test client's own."""
    return "\n".join(
        render(r) for r in caplog.records if r.name.split(".")[0] not in CLIENT_LOGGERS
    )


def failed(caplog) -> list[dict]:
    return [d for d in lines(caplog) if d.get("status") == "failed"]


def test_api_fields_registered():
    want = {"uid_hash", "session_id", "run_id", "step", "status", "attempt", "duration_ms",
            "error_code", "exc_class", "request_id", "code_version"}  # fmt: skip
    assert want <= ALLOWED_FIELDS


def test_emit_drops_unknown_and_text_fields_and_adds_code_version(caplog):
    log.configure(Settings(git_sha="sha9", uid_hmac_key="k"))
    with caplog.at_level(logging.INFO):
        log.emit("probe", session_id="s1", transcript="SECRET", surprise="SECRET2", status="ok")
    (d,) = lines(caplog)
    assert d["event"] == "probe" and d["session_id"] == "s1" and d["code_version"] == "sha9"
    assert d["message"] == "probe" and d["severity"] == "INFO"
    assert "SECRET" not in caplog.text and "surprise" not in d


def test_uid_hash_is_keyed_hmac_sha256_prefix():
    log.configure(Settings(uid_hmac_key="key-1"))
    h1 = log.uid_hash("alice")
    assert h1 == hmac.new(b"key-1", b"alice", hashlib.sha256).hexdigest()[:16]
    log.configure(Settings(uid_hmac_key="key-2"))
    assert log.uid_hash("alice") != h1


def test_settings_reads_uid_hmac_key_env():
    assert settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "local", "UID_HMAC_KEY": "abc"}).uid_hmac_key == "abc"


# ---- request logging middleware ----


async def test_request_line_has_method_route_template_status_latency(env, caplog):
    sid = await env.new_session("t")
    caplog.clear()
    with caplog.at_level(logging.INFO):
        r = await env.c.get(f"/v1/sessions/{sid}", headers={**env.h, "X-Request-ID": "req-1"})
    assert r.status_code == 200
    (req,) = [d for d in lines(caplog) if d.get("event") == "request"]
    assert (req["method"], req["route"], req["status"]) == ("GET", "/v1/sessions/{id}", 200)
    assert isinstance(req["duration_ms"], int | float) and req["request_id"] == "req-1"
    assert req["session_id"] == sid  # bound by `bind_session`
    assert env.uid not in server_text(caplog)  # no uid; the path itself is never logged
    assert f"/v1/sessions/{sid}" not in server_text(caplog)


async def test_request_line_for_unmatched_route_has_no_path_or_query(env, caplog):
    with caplog.at_level(logging.INFO):
        r = await env.c.get("/v1/nope/SECRET-PATH?token=SECRET-Q", headers=env.h)
    assert r.status_code == 404
    (req,) = [d for d in lines(caplog) if d.get("event") == "request"]
    assert req["status"] == 404 and req["route"] == "unmatched"
    assert "SECRET" not in server_text(caplog)


# ---- failure lines ----


def test_failed_step_writes_exactly_one_line_with_required_keys(repo, caplog):

    def boom(ctx):
        raise PermanentError(ErrorCode.UNSUPPORTED_AUDIO)

    runner = runner_with(repo, boom)
    p = TaskPayload(kind="validate", uid=test_worker.UID, sid=SID, request_id="rid-step")
    with caplog.at_level(logging.INFO):
        runner.handle(p)
        runner.handle(p)  # duplicate delivery: no second line
    (f,) = failed(caplog)
    assert {"session_id", "step", "error_code", "exc_class", "request_id"} <= set(f)
    assert (f["session_id"], f["step"], f["error_code"], f["request_id"]) == (
        SID, "validate", "unsupported_audio", "rid-step",
    )  # fmt: skip
    assert f["exc_class"] == "PermanentError" and f["severity"] == "ERROR"


def test_retry_is_not_failed_until_last_attempt(repo, caplog):

    def flaky(ctx):
        raise RetryableError(ErrorCode.UPSTREAM_UNAVAILABLE)

    runner = runner_with(repo, flaky)
    p = payload()
    with caplog.at_level(logging.INFO):
        assert runner.handle(p, 0).status_code == 503
        assert failed(caplog) == []
        assert runner.handle(p, 1).status_code == 200
    assert len(failed(caplog)) == 1


def test_unexpected_exception_logs_class_name_only(repo, caplog):

    def boom(ctx):
        raise KeyError("SENTINEL-EXC-MESSAGE")

    runner = runner_with(repo, boom)
    with caplog.at_level(logging.DEBUG):
        runner.handle(payload())
    (f,) = failed(caplog)
    assert f["exc_class"] == "KeyError" and f["error_code"] == "internal_error"
    assert "SENTINEL-EXC-MESSAGE" not in caplog.text


class ExplodingEval(RecordingEvaluation):
    async def run(self, *a, **kw):
        raise ValueError("SENTINEL-EVAL-MESSAGE")


async def submit_rating(env, sid, request_id):
    """Confirm the speaker and submit the final rating: the rating PUT auto-starts the first run."""
    await env.c.post(
        f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"}, headers=env.h
    )
    return await env.c.put(
        f"/v1/sessions/{sid}/rating",
        json={"final": True, "card": CARD},
        headers={**env.h, "X-Request-ID": request_id},
    )


async def test_failed_run_writes_one_line_with_all_required_keys(env, caplog):
    test_run.swap_eval(env, ExplodingEval())
    sid = await env.new_session()
    caplog.clear()
    with caplog.at_level(logging.INFO):
        r = await submit_rating(env, sid, "rid-run")
        assert r.status_code in (200, 202)
        env.drain()
    run_id = sessions_docs.get_session(env.db, env.uid, sid).first_run_id
    (f,) = failed(caplog)
    assert REQUIRED_FAILED <= set(f)
    assert (f["session_id"], f["run_id"], f["step"]) == (sid, run_id, "run")
    assert (f["error_code"], f["exc_class"], f["request_id"]) == (
        "internal_error", "ValueError", "rid-run",
    )  # fmt: skip
    assert "SENTINEL-EVAL-MESSAGE" not in caplog.text


async def test_run_enqueue_failure_is_one_failed_line(env, caplog):
    sid = await env.new_session()

    class Down:
        def enqueue(self, payload, delay_s=0.0):
            raise ConnectionError("SENTINEL-QUEUE")

    env.app.state.queue = Down()
    caplog.clear()
    with caplog.at_level(logging.INFO):
        await submit_rating(env, sid, "rid-q")
    (f,) = failed(caplog)
    assert REQUIRED_FAILED <= set(f)
    assert (f["exc_class"], f["error_code"], f["request_id"]) == (
        "ConnectionError", "upstream_unavailable", "rid-q",
    )  # fmt: skip
    assert "SENTINEL-QUEUE" not in caplog.text


# ---- sentinel test over the full stub flow ----


async def test_no_sentinel_in_logs_over_full_flow(env, caplog, capsys, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-SENTINEL-LLM-KEY")
    caplog.set_level(logging.DEBUG)
    sentinels = ["SENTINEL-TITLE", "SENTINEL-NOTES", "sk-ant-SENTINEL-LLM-KEY"]
    sid = await env.new_session("SENTINEL-TITLE")
    await env.c.post(
        f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"}, headers=env.h
    )
    card = {**CARD, "notes": "SENTINEL-NOTES"}
    await env.c.put(f"/v1/sessions/{sid}/rating", json={"final": True, "card": card}, headers=env.h)
    env.drain()
    tr = (await env.c.get(f"/v1/sessions/{sid}/transcript", headers=env.h)).json()
    texts = [t["text"] for t in tr["turns"] if len(t["text"]) > 12]
    assert texts
    r = await env.c.get("/v1/sessions", headers=env.h)
    assert r.status_code == 200
    await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)
    token = env.h["Authorization"].split(" ", 1)[1]
    await env.c.delete(f"/v1/sessions/{sid}", headers=env.h)
    env.drain()

    out = server_text(caplog) + capsys.readouterr().err
    assert lines(caplog), "the flow produced no structured lines"
    for s in [*sentinels, *texts, token, env.uid, "Bearer"]:
        assert s not in out, s
    assert not [d for d in lines(caplog) if "_unstructured" in d], "unstructured API log line"
    assert failed(caplog) == []


@pytest.mark.unit
def test_uvicorn_error_log_has_no_traceback_or_input(capsys):
    """uvicorn logs `Exception in ASGI application` with exc_info; a ResponseValidationError
    message embeds the offending `input` (PHI). Nothing but the exception class may reach the log."""
    import io

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from pydantic import BaseModel

    class Out(BaseModel):
        n: int

    app = FastAPI()

    @app.get("/x", response_model=Out)
    def x():
        return {"n": "PHI-SENTINEL-TRANSCRIPT"}

    with pytest.raises(Exception) as ei:
        TestClient(app).get("/x")
    assert "PHI-SENTINEL-TRANSCRIPT" in str(ei.value)  # the raw exception does carry it

    log.configure(Settings(git_sha="sha9", uid_hmac_key="k"))
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    lg = logging.getLogger("uvicorn.error")
    lg.addHandler(h)
    try:
        lg.error("Exception in ASGI application\n", exc_info=ei.value)
    finally:
        lg.removeHandler(h)
    out = buf.getvalue()
    assert "PHI-SENTINEL" not in out
    assert "Traceback" not in out
    assert "ResponseValidationError" in out


def test_auth_email_fields_are_logged_without_recipient_or_links(caplog):
    with caplog.at_level(logging.INFO):
        log.emit("auth_email", email_kind="verify", outcome="send_failed", provider_status=503,
                  email="person@example.com", link="https://example.com?oobCode=secret", oobCode="secret")
    (entry,) = lines(caplog)
    assert entry["email_kind"] == "verify"
    assert entry["outcome"] == "send_failed"
    assert entry["provider_status"] == 503
    assert "person@example.com" not in caplog.text
    assert "oobCode" not in caplog.text
    assert "secret" not in caplog.text


def test_images_running_litellm_use_local_cost_map():
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[3]
    for df in ("api/Dockerfile",):
        assert "LITELLM_LOCAL_MODEL_COST_MAP=True" in (root / df).read_text(), df


# --- logging context ---

@pytest.fixture
def cap():
    h = Capture()
    root = logging.getLogger()
    old = root.level
    root.addHandler(h)
    root.setLevel(logging.INFO)
    yield h
    root.removeHandler(h)
    root.setLevel(old)


def by_event(cap, event):
    return [d for d in cap.out if d.get("event") == event]


async def get(app, path, **headers):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        return await c.get(path, headers=headers)


def mini_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/v1/things/{id}", dependencies=[Depends(log.bind_session)])
    def sync_thing(id: str):  # sync on purpose: runs in a threadpool copy of the context
        log.emit("in_sync_handler")
        return {}

    @app.get("/v1/plain")
    def plain():
        log.emit("in_plain_handler")
        return {}

    return app


async def test_request_id_bound_for_lines_inside_the_request(cap):
    r = await get(mini_app(), "/v1/plain", **{"X-Request-ID": "req-9"})
    assert r.status_code == 200
    (line,) = by_event(cap, "in_plain_handler")
    assert line["request_id"] == "req-9"


async def test_generated_request_id_is_bound_and_matches_the_response(cap):
    r = await get(mini_app(), "/v1/plain")
    (line,) = by_event(cap, "in_plain_handler")
    assert line["request_id"] == r.headers["x-request-id"]


async def test_client_version_bound_from_header_and_sanitized(cap):
    await get(mini_app(), "/v1/plain", **{"X-Client-Version": "sha-1.2"})
    await get(mini_app(), "/v1/plain", **{"X-Client-Version": "bad value\x01<script>"})
    first, second = by_event(cap, "in_plain_handler")
    assert first["client_version"] == "sha-1.2"
    assert "client_version" not in second


async def test_context_is_clean_after_request(cap):
    await get(mini_app(), "/v1/things/" + "a" * 32, **{"X-Request-ID": "r1"})
    assert log.snapshot() == {}


async def test_sync_endpoint_on_id_route_logs_with_session_id(cap):
    sid = "a" * 32
    await get(mini_app(), f"/v1/things/{sid}", **{"X-Request-ID": "r2"})
    (line,) = by_event(cap, "in_sync_handler")
    assert line["session_id"] == sid and line["request_id"] == "r2"


async def test_real_session_route_logs_request_line_with_session_id(cap, settings, blobs, *, db_factory):
    app = create_app(settings, db=db_factory(blobs), blobs=blobs)
    sid = "b" * 32
    await get(app, f"/v1/sessions/{sid}", **{"X-Request-ID": "r3"})
    (req,) = by_event(cap, "request")
    assert req["session_id"] == sid and req["request_id"] == "r3"


async def test_real_interview_route_binds_interview_id_as_session_id(cap, settings, blobs, *, db_factory):
    app = create_app(settings, db=db_factory(blobs), blobs=blobs)
    iid = "c" * 32
    await get(app, f"/v1/interviews/{iid}")
    (req,) = by_event(cap, "request")
    assert req["session_id"] == iid


async def test_non_hex_path_id_is_not_bound(cap):
    await get(mini_app(), "/v1/things/not%20an%20id%0A")
    (line,) = by_event(cap, "in_sync_handler")
    assert "session_id" not in line


# ---- worker ----

IDS = {"session_id": SID, "run_id": "r1", "request_id": "req-1", "step": "validate"}


def test_handle_lines_carry_all_four_ids_and_context_is_clean_after(repo, cap):  # noqa: F811
    def fn(ctx):
        log.emit("inside_handler")

    runner = runner_with(repo, fn)
    runner.handle(payload(run_id="r1"))
    (line,) = by_event(cap, "inside_handler")
    assert {k: line[k] for k in IDS} == IDS
    assert log.snapshot() == {}


def test_error_path_lines_carry_ids_and_context_is_clean(repo, cap):  # noqa: F811
    def boom(ctx):
        raise PermanentError(ErrorCode.INTERNAL_ERROR)

    runner = runner_with(repo, boom)
    runner.handle(payload(run_id="r1"))
    (line,) = by_event(cap, "step_failed")
    assert {k: line[k] for k in IDS} == IDS
    assert log.snapshot() == {}


def test_bookkeeping_failed_and_unhandled_lines_gain_ids_through_context(repo, cap, monkeypatch):  # noqa: F811
    def boom(ctx):
        raise RuntimeError("x")

    runner = runner_with(repo, boom)
    def write_failed(*args, **kwargs):
        raise ServiceUnavailable("Private bookkeeping context")

    monkeypatch.setattr(runner, "advance", write_failed)
    runner.handle(payload(run_id="r1"))
    (line,) = by_event(cap, "bookkeeping_failed")
    assert (
        line["session_id"] == SID and line["request_id"] == "req-1" and line["step"] == "validate"
    )
    assert line["exc_class"] == "ServiceUnavailable"
    assert log.snapshot() == {}


def test_cancellation_check_logs_a_storage_failure(repo, cap, monkeypatch):  # noqa: F811
    runner = runner_with(repo, lambda _ctx: None)

    def read_failed(*args):
        raise ServiceUnavailable("Private cancellation context")

    monkeypatch.setattr(sessions_docs, "get_session", read_failed)
    assert not runner._is_cancelled(payload())
    (line,) = by_event(cap, "cancellation_check_failed")
    assert line["exc_class"] == "ServiceUnavailable"
    assert "Private cancellation context" not in str(line)


def test_context_clean_even_if_handler_raises_base_exception(repo, cap):  # noqa: F811
    def boom(ctx):
        raise KeyboardInterrupt

    runner = runner_with(repo, boom)
    with pytest.raises(KeyboardInterrupt):
        runner.handle(payload(run_id="r1"))
    assert log.snapshot() == {}


def test_no_handler_line_has_ids_and_context_is_clean(repo, cap):  # noqa: F811
    runner = runner_with(repo, lambda ctx: None)
    runner.handle(TaskPayload(kind="delete", uid=UID, sid=SID, request_id="req-1"))
    (line,) = by_event(cap, "no_handler")
    assert line["session_id"] == SID and line["request_id"] == "req-1"
    assert log.snapshot() == {}


def test_interview_task_binds_interview_id_as_session_id(repo, cap):  # noqa: F811
    iid = "d" * 32

    def fn(ctx):
        log.emit("in_sweep")

    runner = runner_with(repo, fn, kind="interview-sweep", claim=False, step=None)
    runner.handle(TaskPayload(kind="interview-sweep", uid=UID, sid=iid, request_id="rq"))
    (line,) = by_event(cap, "in_sweep")
    assert line["session_id"] == iid and line["step"] == "interview-sweep"
    assert log.snapshot() == {}


# ---- voice ----


def test_voice_entrypoint_configures_structured_logging(blobs, *, db_factory):
    root = logging.getLogger()
    db = db_factory(blobs)
    settings = Settings(env="test", service_mode="voice", cors_origins=())
    create_app(settings, db=db, blobs=blobs)
    (first,) = [h for h in root.handlers if getattr(h, "_onolys_json", False)]
    create_app(settings, db=db, blobs=blobs)
    (installed,) = [h for h in root.handlers if getattr(h, "_onolys_json", False)]
    assert installed is not first and first not in root.handlers


# --- logging e2e ---

E2E_SENTINEL = "E2E_SENTINEL-PHI-7731"
E2E_IDS = ("session_id", "run_id", "step", "request_id")


@pytest.fixture
def stderr_lines(capsys, monkeypatch):
    monkeypatch.delenv("K_REVISION", raising=False)
    root = logging.getLogger()
    saved_root = (list(root.handlers), root.level)
    names = ("onolys_engine", "onolys_api.events", "litellm", "LiteLLM", "LiteLLM Router", "LiteLLM Proxy")
    saved = {n: (list(logging.getLogger(n).handlers), logging.getLogger(n).level,
                 logging.getLogger(n).propagate) for n in names}  # fmt: skip
    log.configure(SimpleNamespace(git_sha="e2e", uid_hmac_key="k"))
    capsys.readouterr()

    def lines() -> list[dict]:
        return [json.loads(x) for x in capsys.readouterr().err.splitlines() if x]

    yield lines
    root.handlers[:], root.level = saved_root
    for n, (h, lvl, p) in saved.items():
        lg = logging.getLogger(n)
        lg.handlers[:], lg.level, lg.propagate = h, lvl, p


def test_worker_task_every_line_has_four_ids(repo, stderr_lines):  # noqa: F811
    def fn(ctx):
        log_event("from_miti", calls=1)
        logging.getLogger("litellm").warning("plain litellm warning")
        log.emit("from_api_emit")

    runner_with(repo, fn).handle(payload(run_id="r1"))
    out = stderr_lines()
    seen = {d.get("event") or d["message"] for d in out}
    assert {"from_miti", "plain litellm warning", "from_api_emit"} <= seen
    for d in out:
        assert {k: d.get(k) for k in E2E_IDS} == {
            "session_id": SID, "run_id": "r1", "step": "validate", "request_id": "req-1",
        }, d  # fmt: skip


async def test_sync_route_line_has_session_id(stderr_lines):
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/v1/things/{id}", dependencies=[Depends(log.bind_session)])
    def sync_thing(id: str):
        log.emit("in_sync_handler")
        return {}

    sid = "a" * 32
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        await c.get(f"/v1/things/{sid}", headers={"X-Request-ID": "rq-1"})
    (line,) = [d for d in stderr_lines() if d.get("event") == "in_sync_handler"]
    assert line["session_id"] == sid and line["request_id"] == "rq-1"


def test_sentinel_transcript_and_provider_exception_never_logged(repo, stderr_lines):  # noqa: F811
    transcript = f"Client: my name is {E2E_SENTINEL} and I take sertraline"

    def fn(ctx):
        err = LLMUnavailable(f'invalid request "{transcript}" rejected')
        request = RunRequest(
            transcript=Transcript.model_validate({"turns": [
                {"id": f"t{i}", "speaker": "AB"[i % 2], "text": transcript if i == 0 else "Go on."}
                for i in range(12)
            ]}),
            speaker_map={"subject": "B"}, change_goal="g",
        )
        try:
            asyncio.run(Engine.load("miti").run(
                request, RunOptions(llm=FixtureClient(error=err), request_id="rq")
            ))
        except AllRunsFailed:
            pass
        log_event("with_transcript", text=transcript, transcript=transcript, calls=1)
        raise RuntimeError(f'handler failed on "{transcript}"')  # unexpected exception path

    runner_with(repo, fn).handle(payload(run_id="r1"))
    raw = json.dumps(stderr_lines())
    assert "pipeline.run" in raw
    assert E2E_SENTINEL not in raw and "sertraline" not in raw


def test_second_task_does_not_carry_first_tasks_ids(repo, stderr_lines):  # noqa: F811
    first = runner_with(repo, lambda ctx: log.emit("first_task"))
    first.handle(payload(run_id="r1"))
    assert [d for d in stderr_lines() if d.get("event") == "first_task"]

    iid = "d" * 32
    second = runner_with(
        repo, lambda ctx: log_event("second_task"), kind="interview-sweep", claim=False, step=None
    )
    second.handle(TaskPayload(kind="interview-sweep", uid=UID, sid=iid, request_id="rq-2"))
    logging.getLogger("somelib").warning("outside any task")
    out = stderr_lines()
    (line,) = [d for d in out if d.get("event") == "second_task"]
    assert line["session_id"] == iid and line["request_id"] == "rq-2" and "run_id" not in line
    outside = [d for d in out if d.get("logger") == "somelib"]
    assert outside and not any(k in outside[0] for k in E2E_IDS)
    assert SID not in json.dumps(out) and "req-1" not in json.dumps(out)


# --- structured logging ---

NAMES = ("onolys_engine", "onolys_api.events", "litellm", "LiteLLM", "LiteLLM Router", "LiteLLM Proxy",
         "httpx", "somelib")  # fmt: skip
SENTINEL = "SENTINEL-PHI-4417"


@pytest.fixture
def cfg(capsys, monkeypatch):
    monkeypatch.delenv("K_REVISION", raising=False)
    root = logging.getLogger()
    saved_root = (list(root.handlers), root.level)
    saved = {n: (list(logging.getLogger(n).handlers), logging.getLogger(n).level,
                 logging.getLogger(n).propagate) for n in NAMES}  # fmt: skip
    log.configure(SimpleNamespace(git_sha="abc123", uid_hmac_key="k"))
    capsys.readouterr()

    def lines():
        err = capsys.readouterr().err
        return [json.loads(x) for x in err.splitlines() if x]

    yield lines
    root.handlers[:], root.level = saved_root
    for n, (h, lvl, p) in saved.items():
        lg = logging.getLogger(n)
        lg.handlers[:], lg.level, lg.propagate = h, lvl, p


# ---- the alert fields ----


def test_failed_line_has_top_level_status_failed_and_request_id(cfg):
    log.failed(
        "run_failed", session_id="s1", run_id="r1", step="run", error_code="llm_failed",
        exc="LLMError", request_id="rq-7",
    )
    (d,) = cfg()
    # Cloud Logging exposes these as jsonPayload.status / jsonPayload.request_id
    assert d["status"] == "failed" and d["request_id"] == "rq-7"
    assert d["exc_class"] == "LLMError"
    assert d["severity"] == "ERROR" and d["message"] == d["event"] == "run_failed"
    assert d["session_id"] == "s1" and d["run_id"] == "r1" and d["code_version"] == "abc123"


def test_request_id_comes_from_the_bound_context_when_not_explicit(cfg):
    with log.log_context(request_id="rq-ctx", session_id="s1"):
        log.emit("probe", status="failed")
    (d,) = cfg()
    assert d["status"] == "failed" and d["request_id"] == "rq-ctx" and d["session_id"] == "s1"


def test_engine_log_event_status_and_request_id_pass_through_unchanged(cfg):
    log_event("miti.done", logging.ERROR, request_id="rq-8", status="failed", runs_ok=0)
    (d,) = cfg()
    assert d["status"] == "failed" and d["request_id"] == "rq-8" and d["runs_ok"] == 0
    assert d["severity"] == "ERROR" and d["event"] == "miti.done"


def test_allowlist_is_the_engine_fields_plus_the_api_ones():
    assert LOG_FIELDS <= log.ALLOWED_FIELDS and log.API_FIELDS <= log.ALLOWED_FIELDS
    assert {"status", "request_id"} <= LOG_FIELDS and {"status", "request_id"} <= log.API_FIELDS


# ---- the PHI filter ----


def test_phi_filter_drops_text_like_and_unknown_fields_and_caps_values(cfg):
    log_event(
        "ev", request_id="r" * 500, transcript=SENTINEL, text=SENTINEL, surprise=SENTINEL,
        audio_uri=SENTINEL, calls=2, provider_error="e" * 500,
    )
    (d,) = cfg()
    assert SENTINEL not in json.dumps(d)
    assert len(d["request_id"]) == MAX_VALUE_CHARS and len(d["provider_error"]) == 300
    assert d["calls"] == 2


def test_phi_filter_still_redacts_with_the_handler_installed(cfg):
    log.emit("probe", session_id="s1", transcript=SENTINEL, surprise=SENTINEL, status="ok")
    out = cfg()
    assert SENTINEL not in json.dumps(out) and out[0]["session_id"] == "s1"


def test_dict_messages_and_json_looking_messages_cannot_inject_keys(cfg):
    logging.getLogger("onolys_engine").info({"status": "failed", "transcript": SENTINEL})
    logging.getLogger("onolys_engine").info('{"status": "failed", "request_id": "forged"}')
    out = cfg()
    assert SENTINEL not in json.dumps(out)
    assert all(d.get("status") != "failed" and d.get("request_id") != "forged" for d in out)


def test_every_line_is_single_line_json_and_hostile_text_cannot_forge(cfg):
    logging.getLogger("somelib").warning('a\r\n{"severity": "FORGED"}\nline2 x')
    log_event("ev", request_id="r\r\nforged")
    out = cfg()
    assert len(out) == 2
    assert out[0]["severity"] == "WARNING" and out[0]["logger"] == "somelib"
    assert "\n" not in out[0]["message"] and "\r" not in out[0]["message"]
    assert out[1]["request_id"] == "r\r\nforged"[:200] and out[1]["event"] == "ev"


def test_exception_reduced_to_class_name_for_all_loggers(cfg):
    for name in ("somelib", "onolys_engine", "google_genai.x"):
        try:
            raise ValueError("SENTINEL-EXC-TEXT")
        except ValueError:
            logging.getLogger(name).exception("boom %s", "SECRET-ARG")
    out = cfg()
    assert [d["exc_class"] for d in out] == ["ValueError"] * 3
    raw = json.dumps(out)
    assert "SENTINEL" not in raw and "SECRET-ARG" not in raw and "Traceback" not in raw


def test_event_with_exception_keeps_only_the_class_before_handlers(cfg, monkeypatch):
    unfiltered = io.StringIO()
    monkeypatch.setattr(log.log, "handlers", [logging.StreamHandler(unfiltered)])
    try:
        raise KeyError(SENTINEL)
    except KeyError as exc:
        log.emit("api_error", logging.ERROR, error_code="not_found", exc=exc)
    assert unfiltered.getvalue() == "api_error\n"
    (d,) = cfg()
    assert d["event"] == d["message"] == "api_error"
    assert d["error_code"] == "not_found" and d["exc_class"] == "KeyError"
    assert SENTINEL not in json.dumps(d)


def test_message_is_one_line_and_capped(cfg):
    logging.getLogger("onolys_engine").info("y" * 1000)
    (d,) = cfg()
    assert d["logger"] == "onolys_engine" and len(d["message"]) == MAX_MESSAGE_CHARS


def test_filter_is_safe_to_run_twice_on_one_record():
    rec = logging.LogRecord("onolys_engine", logging.INFO, "f", 1, "ev", None, None)
    rec.fields = {"request_id": "r", "calls": 1}
    f = PhiFilter("v", allowed_fields=ALLOWED_FIELDS)
    assert f.filter(rec) and f.filter(rec)
    assert rec.json_fields == {"event": "ev", "request_id": "r", "calls": 1, "code_version": "v"}


def test_an_error_code_member_logs_as_its_wire_string():
    assert log.clean_value("error_code", ErrorCode.DEADLINE_EXCEEDED) == "deadline_exceeded"
    rec = logging.LogRecord("onolys_api.events", logging.INFO, "f", 1, "ev", None, None)
    rec.fields = {"error_code": ErrorCode.NO_SPEECH, "outcome": ErrorCode.RATE_LIMITED}
    assert PhiFilter("v", allowed_fields=ALLOWED_FIELDS).filter(rec)
    assert rec.json_fields["error_code"] == "no_speech"
    assert rec.json_fields["outcome"] == "rate_limited"


def test_session_stale_line_carries_the_wire_code(cfg, monkeypatch):
    from datetime import UTC, datetime

    from onolys_api.sessions import sweep
    from onolys_api.utils.constants import FAILURES, SESSION_RUNNING

    assert SESSION_RUNNING in FAILURES
    old = datetime(2020, 1, 1, tzinfo=UTC)
    stale = SimpleNamespace(
        id="s1", uid="u1", state=SESSION_RUNNING, stage_started_at=old, updated_at=old
    )
    monkeypatch.setattr(sweep, "fail_stale_session", lambda *a, **kw: True)
    monkeypatch.setattr(sweep.sessions_docs, "get_session", lambda *a, **kw: stale)
    sweep.settle_if_stale(None, stale, datetime.now(UTC), Settings())
    (line,) = [d for d in cfg() if d.get("event") == "session_stale"]
    assert line["error_code"] == "deadline_exceeded"
    assert line["status"] == "failed" and line["exc_class"] == "StaleSession"


# ---- shape, levels, configure ----


def test_info_line_has_event_context_and_code_version(cfg):
    with log.log_context(session_id="s1", run_id="r1", step="rate"):
        log_event("hello", calls=2)
    (d,) = cfg()
    assert d["severity"] == "INFO" and d["message"] == d["event"] == "hello"
    assert d["session_id"] == "s1" and d["run_id"] == "r1" and d["step"] == "rate"
    assert d["calls"] == 2 and d["code_version"] == "abc123"


def test_explicit_field_beats_context(cfg):
    with log.log_context(session_id="from-ctx", step="a"):
        log_event("ev", session_id="explicit")
    (d,) = cfg()
    assert d["session_id"] == "explicit" and d["step"] == "a"


def test_litellm_warning_kept_debug_dropped_no_duplicates(cfg):
    import litellm

    # `import litellm` (re)adds its own handlers; configuring again removes them
    log.configure(SimpleNamespace(git_sha="abc123", uid_hmac_key="k"))
    for name in ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy", "litellm"):
        lg = logging.getLogger(name)
        lg.debug("dbg %s", name)
        lg.info("inf %s", name)
        lg.warning("warn %s", name)
    out = cfg()
    assert litellm is not None
    assert [d["message"] for d in out] == [
        "warn LiteLLM", "warn LiteLLM Router", "warn LiteLLM Proxy", "warn litellm",
    ]


def test_third_party_info_dropped_warning_kept_first_party_info_kept(cfg):
    for name in ("google_genai.models", "httpx", "httpcore", "somelib"):
        logging.getLogger(name).info("i-%s", name)
        logging.getLogger(name).warning("w-%s", name)
    for name in (
        "onolys_api.routes.x",
        "onolys_engine.implementation.llm",
        "onolys_engine.implementation.core.runner",
    ):
        logging.getLogger(name).info("first-%s", name)
    msgs = [d["message"] for d in cfg()]
    assert not [m for m in msgs if m.startswith("i-")]
    assert {f"w-{n}" for n in ("google_genai.models", "httpx", "httpcore", "somelib")} <= set(msgs)
    assert len([m for m in msgs if m.startswith("first-")]) == 3


def test_configure_twice_does_not_duplicate(cfg):
    log.configure(SimpleNamespace(git_sha="abc123", uid_hmac_key="k"))
    log_event("once")
    assert len(cfg()) == 1


def test_revision_present_when_k_revision_set_absent_otherwise(cfg, monkeypatch):
    log_event("a")
    assert "revision" not in cfg()[0]
    monkeypatch.setenv("K_REVISION", "api-00042-abc")
    log_event("b")
    assert cfg()[0]["revision"] == "api-00042-abc"


def test_litellm_log_env_not_left_set(monkeypatch):
    monkeypatch.setenv("LITELLM_LOG", "DEBUG")
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        log.configure(SimpleNamespace(git_sha="x", uid_hmac_key="k"))
        import os

        assert "LITELLM_LOG" not in os.environ
    finally:
        root.handlers[:] = before


def test_configure_does_not_import_litellm():
    code = (
        "import sys\nfrom types import SimpleNamespace\nfrom onolys_api.utils import log\n"
        "log.configure(SimpleNamespace(git_sha='x', uid_hmac_key='k'))\n"
        "print('litellm' in sys.modules)"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "False"


# ---- bound log ids ----


def test_bind_reset_restores_prior():
    t1 = log.bind(session_id="s1", step="a")
    t2 = log.bind(session_id="s2")
    assert log.snapshot() == {"session_id": "s2", "step": "a"}
    log.reset(t2)
    assert log.snapshot() == {"session_id": "s1", "step": "a"}
    log.reset(t1)
    assert log.snapshot() == {}


def test_nested_overrides_only_given_keys_and_no_leak_after_exception():
    with log.log_context(session_id="s", run_id="r", step="x"):
        with log.log_context(step="y"):
            assert log.snapshot() == {"session_id": "s", "run_id": "r", "step": "y"}
        assert log.snapshot() == {"session_id": "s", "run_id": "r", "step": "x"}
    assert log.snapshot() == {}
    with pytest.raises(RuntimeError), log.log_context(request_id="q"):
        raise RuntimeError
    assert log.snapshot() == {}


def test_snapshot_omits_none_and_unknown_keys_are_rejected():
    with log.log_context(session_id="s", run_id=None):
        assert log.snapshot() == {"session_id": "s"}
    with pytest.raises(ValueError):
        log.bind(bogus="x")


def test_ids_survive_asyncio_run_and_to_thread():
    async def inner():
        return log.snapshot(), await asyncio.to_thread(log.snapshot)

    with log.log_context(session_id="s", step="z"):
        a, b = asyncio.run(inner())
    assert a == b == {"session_id": "s", "step": "z"}


# --- safe log ---

STT_SENTINEL = "ZZ-STT_SENTINEL-PHI-ZZ"
URI = "gs://secret-bucket/patient-0042.flac"


async def test_full_fixture_stt_call_logs_no_text_or_uri(caplog):
    words = [
        Word(text=STT_SENTINEL, start_ms=0, end_ms=400, speaker="a"),
        Word(text="other", start_ms=500, end_ms=900, speaker="b"),
    ]
    audio = AudioRef(uri=URI, mime="audio/flac", duration_ms=900)
    stt = FixtureStt({uri_hash(URI): words}, polls_before_ready=1)
    with caplog.at_level(logging.DEBUG, logger="onolys_engine"):
        await run_stt_fixture(
            stt, audio, SttParams(provider="fixture", model="fx", language="en")
        )
    all_fields = [getattr(r, "fields", {}) for r in caplog.records]
    merged: dict = {}
    for f in all_fields:
        merged.update(f)
    blob = caplog.text + "\n".join(render(r) for r in caplog.records)
    assert "stt_provider" in merged and any(f.get("stt_model") == "fx" for f in all_fields)
    assert merged["audio_ms"] == 900 and merged["speakers"] == 2
    assert "job_id" in merged
    for banned in (STT_SENTINEL, "other", URI, "secret-bucket", "patient-0042"):
        assert banned not in blob
