"""Queue, handler wrapper (retry, idempotency), worker route + OIDC."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import httpx
import pytest
from google.api_core.exceptions import AlreadyExists
from onolys_engine import ConfigError

from onolys_api.app import create_app
from onolys_api.external.cloud_tasks.queue import CloudTasksQueue, InProcessQueue, TaskPayload
from onolys_api.external.firebase_auth.verify import GoogleInvokerVerifier
from onolys_api.pipeline.run import fail_run_attempt
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.sessions.state import advance
from onolys_api.tasks import runner as tasks_runner
from onolys_api.tasks.errors import PermanentError, RetryableError
from onolys_api.tasks.handlers import HANDLER_SPECS, HandlerSpec, task_handlers, task_name
from onolys_api.tasks.runner import TaskRunner
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import LEASE_GRACE_S

UID, SID, RUN = "u1", "s1", "r1"
WORKER_URL = "https://onolys-worker-staging-1.us-central1.run.app"
SA = "tasks-invoker-staging@onolys.iam.gserviceaccount.com"


@pytest.fixture
def repo(blobs, *, db_factory):
    r = db_factory(blobs)
    now = datetime.now(UTC)
    sessions_docs.create_session(r,
        UID, SID, SessionDoc(uid=UID, state="validating", created_at=now, updated_at=now),
        SessionStatusDoc(uid=UID, state="validating", updated_at=now),
    )  # fmt: skip
    run_docs.create_run(r,
        UID,
        SID,
        RUN,
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=UID,
            session_id=SID,
            run_id=RUN,
        ),
    )
    return r


def payload(kind="validate", **kw):
    return TaskPayload(kind=kind, uid=UID, sid=SID, request_id="req-1", **kw)


def runner_with(repo, fn, kind="validate", **spec_kw):
    spec_kw.setdefault("step", kind if kind != "run" else "run")
    spec_kw.setdefault("scope", "run" if kind == "run" else "step")
    spec_kw.setdefault("failure_stage", HANDLER_SPECS[kind].failure_stage)
    runner = TaskRunner(
        repo, InProcessQueue(task_name_fn=task_name), handlers={kind: HandlerSpec(**spec_kw).bind(fn)},
        advance=advance, fail_run=fail_run_attempt,
    )
    return runner


# ---- names ----


def test_task_names():
    tasks = [
        (payload("validate"), "s1-validate"),
        (payload("validate", retry=2), "s1-validate-r2"),
        (payload("transcribe"), "s1-transcribe"),
        (payload("transcribe", n=3, key="poll-3"), "s1-poll-3"),
        (payload("transcribe", n=0, key="recover-x", retry=1), "s1-recover-x-r1"),
        (payload("run", run_id="r1"), "r1-run"),
        (payload("delete"), "s1-delete"),
        (payload("delete", n=123, retry=2), "s1-delete-123"),
        (payload("interview-sweep"), "s1-interview-sweep"),
        (payload("interview-sweep", n=2), "s1-interview-sweep-2"),
        (payload("reset-email", key="opaque"), "reset-opaque"),
    ]
    assert [task_name(task) for task, _ in tasks] == [expected for _, expected in tasks]


@pytest.mark.parametrize(("kind", "missing"), [("run", "run_id"), ("reset-email", "key")])
def test_invalid_task_name_requires_the_task_identifier(kind, missing):
    with pytest.raises(ValueError, match=missing):
        task_name(payload(kind))


# ---- retry semantics ----


def test_transient_failure_succeeds_on_attempt_2(repo):
    calls = []

    def fn(ctx):
        calls.append(ctx.attempt)
        if ctx.attempt == 1:
            raise RetryableError("upstream_unavailable")

    runner = runner_with(repo, fn)
    r1 = runner.handle(payload(), retry_count=0)
    assert r1.status_code == 503  # Cloud Tasks retries
    assert sessions_docs.get_session(repo, UID, SID).state == "validating"  # not failed yet
    r2 = runner.handle(payload(), retry_count=1)
    assert r2.status_code == 200 and calls == [1, 2]
    rec = sessions_docs.get_session(repo, UID, SID).steps["validate"]
    assert rec.status == "done" and rec.attempts == 2


def test_two_failures_end_failed_no_third_attempt(repo):
    runner = runner_with(
        repo, lambda ctx: (_ for _ in ()).throw(RetryableError("upstream_unavailable"))
    )
    assert runner.handle(payload(), retry_count=0).status_code == 503
    last = runner.handle(payload(), retry_count=1)
    assert last.status_code == 200  # no 5xx on the last attempt: Cloud Tasks stops
    s = sessions_docs.get_session(repo, UID, SID)
    assert (
        s.state == "failed"
        and s.error.code == "upstream_unavailable"
        and s.error.step == "validate"
    )
    assert s.steps["validate"].status == "failed"
    st = sessions_docs.get_status(repo, UID, SID)
    assert st.state == "failed" and st.error_code == "upstream_unavailable"


def test_permanent_error_not_retried(repo):
    calls = []

    def fn(ctx):
        calls.append(1)
        raise PermanentError("invalid_audio")

    runner = runner_with(repo, fn)
    r = runner.handle(payload(), retry_count=0)
    assert r.status_code == 200 and calls == [1]
    assert sessions_docs.get_status(repo, UID, SID).error_code == "invalid_audio"
    assert sessions_docs.get_session(repo, UID, SID).state == "failed"


def test_unexpected_exception_is_permanent_internal_error(repo):
    def fn(ctx):
        raise ValueError("secret transcript text")

    r = runner_with(repo, fn).handle(payload(), retry_count=0)
    assert r.status_code == 200
    s = sessions_docs.get_session(repo, UID, SID)
    assert s.error.code == "internal_error" and "secret" not in s.model_dump_json()


def test_timeout_is_retryable(repo):
    def fn(ctx):
        raise TimeoutError

    r = runner_with(repo, fn).handle(payload(), retry_count=0)
    assert r.status_code == 503


def test_duplicate_delivery_one_result(repo):
    calls = []
    runner = runner_with(repo, lambda ctx: calls.append(1))
    assert runner.handle(payload(), retry_count=0).status_code == 200
    again = runner.handle(payload(), retry_count=0)
    assert again.status_code == 200 and again.outcome == "duplicate" and calls == [1]


def test_concurrent_delivery_busy_then_lease_expiry_reclaims(repo):
    calls = []
    runner = runner_with(repo, lambda ctx: calls.append(1))
    assert tasks_runner.claim_step(repo, UID, SID, "validate", datetime.now(UTC), 540).outcome == "claimed"
    busy = runner.handle(payload(), retry_count=0)
    assert busy.status_code == 503 and busy.outcome == "busy" and calls == []
    assert runner.handle(payload(), retry_count=1).status_code == 503  # last attempt: still not 2xx
    later = datetime.now(UTC) + timedelta(seconds=541)

    runner2 = TaskRunner(
        repo,
        InProcessQueue(task_name_fn=task_name),
        clock=lambda: later,
        handlers={"validate": HANDLER_SPECS["validate"].bind(lambda ctx: calls.append(2))},
        advance=advance,
    )
    assert runner2.handle(payload(), retry_count=0).status_code == 200 and calls == [2]


def test_last_attempt_follows_the_claim_counter_after_a_lease_reclaim(repo):
    # an earlier delivery crashed holding the lease: this claim is attempt 2 of 2
    long_ago = datetime.now(UTC) - timedelta(hours=1)
    assert tasks_runner.claim_step(repo, UID, SID, "validate", long_ago, 540).outcome == "claimed"
    seen = []

    def fn(ctx):
        seen.append(ctx.attempt)
        raise RetryableError("upstream_unavailable")

    r = runner_with(repo, fn).handle(payload(), retry_count=0)
    assert seen == [2]
    assert r.status_code == 200 and sessions_docs.get_session(repo, UID, SID).steps["validate"].status == "failed"


def test_lease_busy_deliveries_do_not_burn_the_apps_attempt_budget(repo):
    seen = []

    def fn(ctx):
        seen.append(ctx.attempt)
        raise RetryableError("upstream_unavailable")

    assert tasks_runner.claim_step(repo, UID, SID, "validate", datetime.now(UTC), 540).outcome == "claimed"
    runner = runner_with(repo, fn)
    assert runner.handle(payload(), retry_count=0).outcome == "busy"
    assert runner.handle(payload(), retry_count=1).outcome == "busy"
    # the holder fails retryably and releases its claim (its own attempt was number 1)
    sessions_docs.update_session(repo, UID, SID, {"steps.validate.status": "pending"})
    r = runner.handle(payload(), retry_count=2)  # Cloud Tasks counted the two busy answers
    assert seen == [2]  # the app's budget counts claims only: this is attempt 2 of 2, not 3
    assert r.status_code == 200 and sessions_docs.get_session(repo, UID, SID).steps["validate"].status == "failed"


def test_run_scope_claims_run_record_and_fails_session(repo):
    sessions_docs.update_session(repo, UID, SID, {"state": "running"}, status={"state": "running"})
    calls = []

    def fn(ctx):
        calls.append(ctx.attempt)
        raise PermanentError("evaluation_failed")

    runner = runner_with(repo, fn, kind="run")
    assert runner.handle(payload("run", run_id=RUN), retry_count=0).status_code == 200
    assert run_docs.get_run(repo, UID, SID, RUN).status == "failed"
    assert run_docs.get_run(repo, UID, SID, RUN).error == "evaluation_failed"
    assert sessions_docs.get_status(repo, UID, SID).error_code == "evaluation_failed"
    assert runner.handle(payload("run", run_id=RUN), retry_count=0).outcome == "duplicate"
    assert calls == [1]


def test_run_success_marks_done(repo):
    sessions_docs.update_session(repo, UID, SID, {"state": "running"}, status={"state": "running"})
    runner = runner_with(repo, lambda ctx: None, kind="run")
    runner.handle(payload("run", run_id=RUN), retry_count=0)
    r = run_docs.get_run(repo, UID, SID, RUN)
    assert r.status == "done" and r.ended is not None



@pytest.mark.parametrize("error", [None, RetryableError, PermanentError])
def test_late_run_delivery_cannot_change_the_new_claim(repo, caplog, error):
    sessions_docs.update_session(repo, UID, SID, {"state": "running"}, status={"state": "running"})

    def fn(ctx):
        lease = runner._deadline_s + LEASE_GRACE_S
        newer = tasks_runner.claim_run(
            repo, UID, SID, RUN, ctx.clock() + timedelta(seconds=lease + 1), lease
        )
        assert newer.outcome == "claimed" and newer.attempts == 2
        if error is not None:
            raise error("upstream_unavailable")

    runner = runner_with(repo, fn, kind="run")
    result = runner.handle(payload("run", run_id=RUN))
    assert (result.status_code, result.outcome) == (200, "superseded")
    run = run_docs.get_run(repo, UID, SID, RUN)
    assert (run.status, run.attempts, run.error, run.ended, run.released) == (
        "running", 2, None, None, False,
    )
    assert sessions_docs.get_session(repo, UID, SID).state == "running"
    assert sessions_docs.get_status(repo, UID, SID).state == "running"
    assert "run_failed" not in caplog.text and "task_retry" not in caplog.text


def test_handler_gets_deadline_request_id_and_can_enqueue(repo):
    seen = {}

    def fn(ctx):
        seen.update(rid=ctx.request_id, left=ctx.remaining_s())
        ctx.enqueue(TaskPayload(kind="transcribe", uid=UID, sid=SID))

    runner = runner_with(repo, fn)
    runner.handle(payload(), retry_count=0)
    assert seen["rid"] == "req-1" and 470 < seen["left"] <= 480
    queued = runner.queue.pending[0]
    assert queued.request_id == "req-1"  # propagated into follow-up tasks


def test_expired_deadline_is_retryable(repo):
    def fn(ctx):
        ctx.check_deadline()

    runner = runner_with(repo, fn)
    runner._deadline_s = -1
    assert runner.handle(payload(), retry_count=0).status_code == 503


def test_no_claim_handler_failure_still_fails_step(repo):
    def fn(ctx):
        raise PermanentError("transcription_failed")

    runner = runner_with(repo, fn, kind="transcribe", step="transcribe", claim=False)
    r = runner.handle(payload("transcribe", n=1, key="poll-1"), retry_count=0)
    assert r.status_code == 200
    assert sessions_docs.get_status(repo, UID, SID).error_code == "transcription_failed"


def test_deleted_session_is_acked(repo):
    sessions_docs.delete_session(repo, UID, SID)
    r = runner_with(repo, lambda ctx: None).handle(payload(), retry_count=0)
    assert r.status_code == 200 and r.outcome == "gone"


# ---- queues ----


def test_in_process_queue_dedups_names_and_retries(repo):
    calls = []

    def fn(ctx):
        calls.append(ctx.attempt)
        if ctx.attempt == 1:
            raise RetryableError("upstream_unavailable")

    runner = runner_with(repo, fn)
    q = runner.queue
    q.enqueue(payload())
    q.enqueue(payload())  # same name: dropped like Cloud Tasks does
    assert len(q.pending) == 1
    q.drain()
    assert calls == [1, 2] and sessions_docs.get_session(repo, UID, SID).steps["validate"].status == "done"


def test_cloud_queue_builds_task_with_oidc_delay_and_request_id():
    client = MagicMock()
    client.queue_path.return_value = "projects/p/locations/l/queues/steps-staging"
    s = Settings(env="staging", gcp_project="p", region="l", tasks_queue="steps-staging",
                 tasks_sa=SA, worker_url=WORKER_URL, service_mode="worker")  # fmt: skip
    q = CloudTasksQueue(s, task_name_fn=task_name, client=client)
    q.enqueue(payload("transcribe", n=2, key="poll-2"), delay_s=15)
    client.queue_path.assert_called_with("p", "l", "steps-staging")
    req = client.create_task.call_args.kwargs["request"]
    task = req["task"]
    assert req["parent"] == "projects/p/locations/l/queues/steps-staging"
    assert task["name"] == "projects/p/locations/l/queues/steps-staging/tasks/s1-poll-2"
    http = task["http_request"]
    assert http["url"] == f"{WORKER_URL}/tasks/transcribe"
    assert http["oidc_token"] == {"service_account_email": SA, "audience": WORKER_URL}
    assert b'"request_id":"req-1"' in http["body"].replace(b" ", b"")
    assert task["schedule_time"] is not None
    assert task["dispatch_deadline"].seconds == 600


def test_cloud_queue_already_exists_is_dedup_success():
    client = MagicMock()
    client.create_task.side_effect = AlreadyExists("dup")
    s = Settings(env="staging", tasks_queue="q", tasks_sa=SA, worker_url=WORKER_URL,
                 service_mode="worker")  # fmt: skip
    CloudTasksQueue(s, task_name_fn=task_name, client=client).enqueue(payload())  # no raise


def test_cloud_queue_no_delay_has_no_schedule_time():
    client = MagicMock()
    s = Settings(env="staging", tasks_queue="q", tasks_sa=SA, worker_url=WORKER_URL,
                 service_mode="worker")  # fmt: skip
    CloudTasksQueue(s, task_name_fn=task_name, client=client).enqueue(payload())
    assert "schedule_time" not in client.create_task.call_args.kwargs["request"]["task"]


# ---- OIDC + route ----

def mint(**kwargs):
    return "valid-worker-token" if not kwargs else "invalid-worker-token"


def verifier():
    return GoogleInvokerVerifier(WORKER_URL, SA)


@pytest.fixture(autouse=True)
def google_verification(monkeypatch):
    def verify(token, request, **kwargs):
        if token != "valid-worker-token":
            raise ValueError("invalid token")
        return {"aud": WORKER_URL, "email": SA, "email_verified": True}
    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", verify)


@pytest.fixture
def worker_settings():
    return Settings(env="staging", service_mode="worker", adapters="stub",
                    tasks_queue="steps-staging", tasks_sa=SA, worker_url=WORKER_URL,
                    gcp_project="onolys", region="us-central1")  # fmt: skip


async def _post(app, kind="validate", body=None, headers=None):
    body = body or {"kind": kind, "uid": UID, "sid": SID, "request_id": "req-9"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        return await c.post(f"/tasks/{kind}", json=body, headers=headers or {})


@pytest.fixture
def worker_app(worker_settings, repo, blobs):
    app = create_app(worker_settings, db=repo, blobs=blobs, oidc_verifier=verifier())
    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(lambda ctx: None)
    return app


async def test_worker_rejects_missing_or_bad_oidc(worker_app):
    assert (await _post(worker_app)).status_code == 401
    bad = {"Authorization": f"Bearer {mint(aud='https://x.run.app')}"}
    assert (await _post(worker_app, headers=bad)).status_code == 401
    assert (await _post(worker_app, headers={"Authorization": "Bearer junk"})).status_code == 401
    assert repo_untouched(worker_app)


def repo_untouched(app):
    return "validate" not in sessions_docs.get_session(app.state.db, UID, SID).steps


async def test_worker_accepts_valid_oidc_and_maps_retry_header(worker_app):
    good = {"Authorization": f"Bearer {mint()}"}
    r = await _post(worker_app, headers=good)
    assert r.status_code == 200
    assert sessions_docs.get_session(worker_app.state.db, UID, SID).steps["validate"].status == "done"


async def test_worker_route_returns_503_then_200_on_retry_header(worker_settings, repo, blobs):
    app = create_app(worker_settings, db=repo, blobs=blobs, oidc_verifier=verifier())

    def fn(ctx):
        if ctx.attempt == 1:
            raise RetryableError("upstream_unavailable")

    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(fn)
    h = {"Authorization": f"Bearer {mint()}"}
    assert (await _post(app, headers=h)).status_code == 503
    assert (await _post(app, headers={**h, "X-CloudTasks-TaskRetryCount": "1"})).status_code == 200


async def test_worker_route_unknown_kind_404_and_hidden_from_schema(worker_app):
    h = {"Authorization": f"Bearer {mint()}"}
    assert (
        await _post(
            worker_app,
            kind="nope",
            body={"kind": "validate", "uid": UID, "sid": SID},
            headers=h,
        )
    ).status_code == 404
    assert not any(p.startswith("/tasks") for p in worker_app.openapi()["paths"])


@pytest.mark.parametrize("env", ["local", "test"])
async def test_oidc_bypassed_only_in_local_test(env, repo, blobs):
    s = Settings(env=env, service_mode="combined")
    app = create_app(s, db=repo, blobs=blobs)
    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(lambda ctx: None)
    assert (await _post(app)).status_code == 200


def test_worker_non_local_requires_worker_url_and_sa(worker_settings, repo, blobs):
    with pytest.raises(ConfigError):
        create_app(worker_settings.model_copy(update={'worker_url': ""}), db=repo, blobs=blobs)


@pytest.mark.parametrize("mode", ["api", "worker", "combined"])
def test_in_process_queue_calls_runner_directly(repo, blobs, mode):
    s = Settings(env="test", service_mode=mode)
    app = create_app(s, db=repo, blobs=blobs)
    calls = []
    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(lambda ctx: calls.append(1))
    app.state.queue.enqueue(payload())
    app.state.queue.drain()
    assert calls == [1]


def test_combined_queue_delivers_automatically_in_local_dev():
    from onolys_api.external.cloud_tasks.queue import build_queue

    for env, auto in (("local", True), ("test", False)):
        q = build_queue(
            Settings(
                env=env,
                service_mode="combined",
            ),
            task_name_fn=task_name,
        )
        assert q.auto is auto, env


def test_combined_queue_auto_delivers_in_background_with_runner_mapping(repo, blobs):
    import threading

    s = Settings(env="local", service_mode="combined", auth_project="p")
    app = create_app(s, db=repo, blobs=blobs)
    done = threading.Event()
    gate = threading.Event()

    def handler(ctx):
        gate.wait(5)
        done.set()

    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(handler)
    app.state.queue.enqueue(payload())  # returns at once: the handler is still blocked
    assert not done.is_set()
    gate.set()
    assert done.wait(5)


def test_handler_table_preserves_claim_and_completion_policy():
    from onolys_api.utils.constants import KINDS

    functions = {kind: lambda ctx: None for kind in KINDS}
    handlers = task_handlers(
        validate=functions["validate"], transcribe=functions["transcribe"],
        run=functions["run"], delete=functions["delete"],
        interview_sweep=functions["interview-sweep"], reset_email=functions["reset-email"],
    )
    assert tuple(handlers) == KINDS
    assert all(handler.fn is functions[kind] for kind, handler in handlers.items())
    assert all(handler.spec is HANDLER_SPECS[kind] for kind, handler in handlers.items())
    assert [
        (spec.step, spec.scope, spec.claim, spec.complete_claim, spec.failure_stage)
        for spec in HANDLER_SPECS.values()
    ] == [
        ("validate", "step", True, True, "run"),
        ("transcribe", "step", False, True, "stt"),
        (None, "run", True, False, "run"),
        (None, "step", False, True, "run"),
        (None, "step", False, True, "run"),
        (None, "step", False, True, "run"),
    ]
