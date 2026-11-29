"""Password-reset requests retain independent durable delivery and privacy."""

import logging
from datetime import UTC, datetime

import pytest
from helpers.email import EMAIL, RESET, Env
from log_helpers import render

from onolys_api.adapters.base import AdapterError
from onolys_api.email.service import make_reset_email_handler, reset_payload
from onolys_api.sessions.state import advance
from onolys_api.tasks.handlers import HandlerSpec
from onolys_api.tasks.queue import InProcessQueue, TaskPayload, task_name
from onolys_api.tasks.runner import TaskRunner

pytestmark = pytest.mark.unit
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


class RecordingQueue:
    def __init__(self, fail=False):
        self.payloads: list[TaskPayload] = []
        self.fail = fail

    def enqueue(self, payload, delay_s=0.0):
        self.payloads.append(payload)
        if self.fail:
            raise RuntimeError("queue down")


# ---- the reset email is enqueued before the 202, then sent by a worker with a retry ----


async def test_reset_is_enqueued_durably_before_the_response(blobs, auth_emulator, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    env.app.state.queue = q = RecordingQueue()
    async with env.client() as c:
        r = await c.post(RESET, json={"email": env.email})
    assert r.status_code == 202 and r.json() == {}
    assert env.sender.messages == []  # nothing sent in the request; a worker does it
    (p,) = q.payloads
    assert p.kind == "reset-email" and p.email == env.email
    assert "@" not in task_name(p) and "phi" not in task_name(
        p
    )  # the name never carries the address


def test_independent_reset_requests_inside_the_same_window_get_distinct_tasks():
    first = reset_payload("a@x.org", "same-request-id")
    # Repeated headers, normalized recipients and requests made together remain independent.
    second = reset_payload("A@x.org ", "same-request-id")
    third = reset_payload("a@x.org", None)
    assert len({task_name(first), task_name(second), task_name(third)}) == 3
    assert task_name(first) == task_name(TaskPayload.model_validate_json(first.model_dump_json()))


def test_already_queued_reset_payload_keeps_its_delivery_key():
    payload = TaskPayload.model_validate({
        "kind": "reset-email", "uid": "-", "sid": "reset-email", "email": EMAIL,
        "key": "6da5cb2de60fb34fc7296836", "n": 2992536, "request_id": "old-request",
    })
    assert task_name(payload) == "reset-6da5cb2de60fb34fc7296836-2992536"


async def test_two_resets_inside_ten_minutes_send_once_each_with_queue_replay(blobs, auth_emulator, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    runner = _runner(env)
    env.app.state.queue = queue = InProcessQueue(
        dispatcher=lambda payload, retry: runner.handle(payload, retry).status_code
    )
    env.app.state.clock = lambda: NOW
    async with env.client() as client:
        for _ in range(2):
            response = await client.post(RESET, json={"email": env.email})
            assert (response.status_code, response.text) == (202, "{}")
    assert env.sender.messages == []
    assert len(queue.pending) == 2
    assert len({task_name(payload) for payload in queue.pending}) == 2
    # Ambiguous enqueue replay of either logical request retains its original delivery key.
    for payload in tuple(queue.pending):
        queue.enqueue(TaskPayload.model_validate_json(payload.model_dump_json()))
    queue.drain()
    assert [message["to"] for message in env.sender.messages] == [env.email, env.email]


async def test_queue_failure_falls_back_to_in_process_send_with_the_same_response(blobs, auth_emulator, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    env.app.state.queue = RecordingQueue(fail=True)
    async with env.client() as c:
        r = await c.post(RESET, json={"email": env.email})
    assert r.status_code == 202 and r.json() == {}
    assert [m["to"] for m in env.sender.messages] == [env.email]


async def test_fallback_send_uses_the_same_idempotency_key_as_the_task(blobs, auth_emulator, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    env.app.state.queue = queue = RecordingQueue(fail=True)
    env.app.state.clock = lambda: NOW
    async with env.client() as c:
        await c.post(RESET, json={"email": env.email})
    want = task_name(queue.payloads[0])
    assert [m["idempotency_key"] for m in env.sender.messages] == [want]


class FlakySender:
    def __init__(self, failures, code="email_send_failed"):
        self.failures, self.code, self.messages, self.keys = failures, code, [], []

    def send(self, to, subject, html, text, idempotency_key=None):
        self.keys.append(idempotency_key)
        if self.failures:
            self.failures -= 1
            raise AdapterError(self.code)
        self.messages.append(to)


def _runner(env):
    runner = TaskRunner(
        env.app.state.repo,
        RecordingQueue(),
        handlers={
            "reset-email": HandlerSpec(
                make_reset_email_handler(lambda: env.app.state.auth_email()), claim=False
            )
        },
        advance=advance,
    )
    return runner


def test_worker_retries_a_transient_failure_once_then_sends(blobs, auth_emulator, repo_factory):
    sender = FlakySender(1)
    env = Env(blobs, auth_emulator, sender=sender, repo_factory=repo_factory)
    runner = _runner(env)
    p = reset_payload(env.email, None)
    first = runner.handle(p, 0)
    assert (first.status_code, first.outcome) == (503, "retry") and sender.messages == []
    second = runner.handle(p, 1)  # Cloud Tasks' redelivery
    assert second.status_code == 200 and sender.messages == [env.email]


def test_retry_reuses_the_task_name_as_idempotency_key(blobs, auth_emulator, repo_factory):
    sender = FlakySender(1)
    env = Env(blobs, auth_emulator, sender=sender, repo_factory=repo_factory)
    runner = _runner(env)
    p = reset_payload(env.email, None)
    runner.handle(p, 0)
    runner.handle(p, 1)
    assert sender.keys == [task_name(p), task_name(p)]
    assert env.email not in sender.keys[0] and sender.keys[0].startswith("reset-")


def test_worker_gives_up_after_the_last_attempt_without_logging_the_address(blobs, caplog, auth_emulator, repo_factory):
    env = Env(blobs, auth_emulator, sender=FlakySender(5), repo_factory=repo_factory)
    runner = _runner(env)
    p = reset_payload(env.email, None)
    with caplog.at_level(logging.INFO):
        assert runner.handle(p, 1).status_code == 200  # last attempt: no further retry
    text = "\n".join(render(r) for r in caplog.records)
    assert "send_failed" in text and env.email not in text and "phi.person" not in text


def test_unconfigured_email_is_not_retried(blobs, auth_emulator, repo_factory):
    env = Env(blobs, auth_emulator, sender=FlakySender(0), repo_factory=repo_factory)

    class Svc:
        def send_password_reset(self, email, idempotency_key=None):
            raise AdapterError("email_unconfigured")

    runner = TaskRunner(
        env.app.state.repo,
        RecordingQueue(),
        handlers={"reset-email": HandlerSpec(make_reset_email_handler(lambda: Svc()), claim=False)},
        advance=advance,
    )
    p = reset_payload(env.email, None)
    assert runner.handle(p, 0).status_code == 200


def test_unknown_account_sends_nothing(blobs, auth_emulator, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    runner = _runner(env)
    p = reset_payload("nobody@example.org", None)
    assert runner.handle(p, 0).status_code == 200 and env.sender.messages == []
