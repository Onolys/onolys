"""Eval log output keeps operational metadata and drops private content."""

import io
import json
import logging

import pytest
from helpers.app import ENV

from onolys_eval_backend.app import create_app
from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.logs import configure_logging, emit

SENTINEL = "synthetic-private-content"


@pytest.fixture
def configure(monkeypatch):
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(root, "level", logging.WARNING)
    for name in (
        "onolys_engine",
        "onolys_api.events",
        "httpx",
        "httpcore",
        "litellm",
        "LiteLLM",
        "LiteLLM Router",
        "LiteLLM Proxy",
        "uvicorn",
        "uvicorn.error",
        "uvicorn.access",
        "uvicorn.asgi",
    ):
        logger = logging.getLogger(name)
        monkeypatch.setattr(logger, "handlers", list(logger.handlers))
        monkeypatch.setattr(logger, "propagate", logger.propagate)
        monkeypatch.setattr(logger, "level", logger.level)
    monkeypatch.setenv("K_REVISION", "eval-revision")
    monkeypatch.delenv("LITELLM_LOG", raising=False)
    return configure_logging


def test_eval_event_keeps_only_safe_fields(configure, capsys):
    configure("abc123")
    logging.getLogger("onolys_eval_backend.cell_worker").info(
        "cell_started",
        extra={
            "fields": {"run_id": "r-1", "attempt": 2, "transcript": SENTINEL},
            "json_fields": {"untrusted": SENTINEL},
            "ctx": {"context": SENTINEL},
            "http_request": {"requestUrl": SENTINEL},
            "labels": {"untrusted": SENTINEL},
        },
        stack_info=True,
    )
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    assert "Stack" not in captured.err
    line = json.loads(captured.err.splitlines()[-1])
    assert line["run_id"] == "r-1"
    assert line["attempt"] == 2
    assert line["event"] == line["message"] == "cell_started"
    assert line["code_version"] == "abc123"
    assert line["revision"] == "eval-revision"
    assert "transcript" not in line and "untrusted" not in line


def test_exception_and_plain_library_messages_are_sanitized(configure, capsys):
    bypass = io.StringIO()
    logging.getLogger("uvicorn").addHandler(logging.StreamHandler(bypass))
    logging.getLogger("uvicorn").propagate = False
    logging.getLogger("LiteLLM").addHandler(logging.StreamHandler(bypass))
    configure("abc123")

    for name in ("onolys_eval_backend.read_runs", "uvicorn.error", "LiteLLM"):
        try:
            raise ValueError(SENTINEL)
        except ValueError:
            logging.getLogger(name).exception("failed: %s", SENTINEL)
    logging.getLogger("onolys_eval_backend.read_runs").warning("unstructured %s", SENTINEL)
    logging.getLogger("somelib").warning("plain warning %s", SENTINEL)
    logging.getLogger("httpx").info("request URL contains %s", SENTINEL)
    logging.getLogger("uvicorn.access").info("request URL contains %s", SENTINEL)

    captured = capsys.readouterr()
    assert SENTINEL not in captured.err + captured.out + bypass.getvalue()
    assert "Traceback" not in captured.err
    lines = [json.loads(line) for line in captured.err.splitlines()]
    assert [(line["logger"], line.get("exc_class")) for line in lines if "logger" in line] == [
        ("onolys_eval_backend.read_runs", "ValueError"),
        ("uvicorn.error", "ValueError"),
        ("LiteLLM", "ValueError"),
        ("onolys_eval_backend.read_runs", None),
        ("somelib", None),
    ]


def test_event_with_exception_keeps_only_the_class_before_handlers(configure, capsys, monkeypatch):
    configure("abc123")
    logger = logging.getLogger("onolys_eval_backend.read_runs")
    unfiltered = io.StringIO()
    monkeypatch.setattr(logger, "handlers", [logging.StreamHandler(unfiltered)])
    try:
        raise KeyError(SENTINEL)
    except KeyError as exc:
        emit(logger, "api_error", logging.ERROR, exc=exc, error_code="not_found")
    assert unfiltered.getvalue() == "api_error\n"
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err
    line = json.loads(captured.err.splitlines()[-1])
    assert line["event"] == line["message"] == "api_error"
    assert line["error_code"] == "not_found" and line["exc_class"] == "KeyError"


def test_engine_provider_diagnostic_drops_provider_error(configure, capsys):
    configure()
    logging.getLogger("onolys_engine").warning(
        "%s",
        "llm_provider_error",
        extra={
            "fields": {"http_status": 503, "error_type": "ValueError", "provider_error": SENTINEL}
        },
    )
    captured = capsys.readouterr()
    line = json.loads(captured.err.splitlines()[-1])
    assert line["event"] == "llm_provider_error"
    assert line["http_status"] == 503
    assert line["error_type"] == "ValueError"
    assert SENTINEL not in captured.err


def test_app_logs_use_the_configured_revision(configure, capsys):
    revision = "b" * 40
    create_app(EvalConfig(**{**ENV, "GIT_SHA": revision}))
    logging.getLogger("onolys_eval_backend.cell_worker").info("cell_started")
    line = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert line["code_version"] == revision
