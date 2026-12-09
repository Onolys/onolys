"""Interview lifecycle, sweep, scenario loading, and transactions."""

import copy
import json
import math
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from helpers import voice as voice_helpers
from helpers.privacy import find_leaks, secret_strings
from helpers.settings import settings_from_env
from helpers.voice import NOW, SCENARIO, alice_headers
from onolys_engine import ConfigError

from onolys_api.app import create_app
from onolys_api.external.cloud_tasks.queue import InProcessQueue
from onolys_api.external.firestore.store import ConflictError, NotFoundError
from onolys_api.external.voice.provider import build_system_prompt
from onolys_api.rating import docs as rating_docs
from onolys_api.rating.docs import RatingDraftDoc
from onolys_api.sessions import creation as sessions_creation
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.tasks.handlers import task_name
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.utils.config import Settings
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError
from onolys_api.utils.http import ClientInfo
from onolys_api.voice import docs as interview_docs
from onolys_api.voice import service as voice_service
from onolys_api.voice.docs import InterviewDoc
from onolys_api.voice.service import (
    create_interview,
    end_interview,
    hard_ceiling_s,
    load_scenarios,
    public_view,
    scenarios_dir,
    settle_interview,
    sweep_delay_s,
)

interview_calls = voice_helpers.interview_calls
repo = voice_helpers.repo
sample = voice_helpers.sample

pytestmark = pytest.mark.unit


# --- Interview state and usage.


@pytest.mark.parametrize(
    "start,to_end,expect",
    [
        ("created", "ended", "ended"), ("live", "ended", "ended"),
        ("created", "abandoned", "abandoned"), ("live", "abandoned", "abandoned"),
        ("ended", "abandoned", "ended"), ("abandoned", "ended", "abandoned"),
        ("uploaded", "ended", "uploaded"), ("uploaded", "abandoned", "uploaded"),
    ],
)  # fmt: skip
def test_state_table(repo, start, to_end, expect):
    s = Settings(env="test")
    interview_docs.create_interview(repo,
        "alice", "i1",
        InterviewDoc(uid="alice", scenario_id=SCENARIO, voice="Kore", state=start,
                     reservation_month="2026-11"),
    )  # fmt: skip
    got = settle_interview(repo, s, "alice", "i1", to_end, NOW)
    assert got.state == expect
    assert got.refunded == (start in ("created", "live"))


def test_refund_hits_the_reservation_month_after_rollover(repo):
    s = Settings(env="test", ai_cap_month=5)
    doc = InterviewDoc(uid="alice", scenario_id=SCENARIO, voice="Kore", reservation_month="2026-11")
    assert voice_service.create_interview_reserved(
        repo, "alice", "i1", doc, caps.LimitDefaults.from_settings(s)
    ) == "ok"
    assert usage_docs.get_usage_month(repo, "alice", "2026-11").interviews == 1
    settle_interview(repo, s, "alice", "i1", "abandoned", datetime(2026, 12, 1, 0, 5, tzinfo=UTC))
    assert usage_docs.get_usage_month(repo, "alice", "2026-11").interviews == 0
    assert usage_docs.get_usage_month(repo, "alice", "2026-12").interviews == 0


def _charged(repo, uid, seeded, **kw):
    """A user with `seeded` interview units already used this month plus one open interview
    (so any wrong or repeated refund shows as a count below `seeded`)."""
    repo.client.document(f"usage/{uid}_2026-11").set({"uid": uid, "month": "2026-11", "interviews": seeded})
    doc = _iv(uid, **kw)
    out = voice_service.create_interview_reserved(
        repo, uid, "i1", doc, caps.LimitDefaults(10, 99)
    )
    assert out == "ok"
    return usage_docs.get_usage_month(repo, uid, "2026-11").interviews


@pytest.mark.parametrize("to_state", ["ended", "abandoned"])
def test_settle_under_threshold_refunds_once_on_the_month(repo, to_state):
    uid = f"a-{uuid.uuid4().hex[:8]}"
    assert _charged(repo, uid, 3) == 4
    s = Settings(env="test")
    for _ in range(2):  # a second settle changes nothing
        settle_interview(repo, s, uid, "i1", to_state, NOW)
        assert usage_docs.get_usage_month(repo, uid, "2026-11").interviews == 3
    assert interview_docs.get_interview(repo, uid, "i1").refunded


@pytest.mark.parametrize("to_state", ["ended", "abandoned"])
def test_settle_at_or_over_threshold_keeps_the_unit(repo, to_state):
    uid = f"a-{uuid.uuid4().hex[:8]}"
    assert _charged(repo, uid, 3) == 4
    s = Settings(env="test", ai_abandon_count_seconds=30)
    interview_docs.update_interview(repo, uid, "i1", {"state": "live", "duration_s": 30})
    for _ in range(2):
        settle_interview(repo, s, uid, "i1", to_state, NOW)
    assert usage_docs.get_usage_month(repo, uid, "2026-11").interviews == 4
    assert not interview_docs.get_interview(repo, uid, "i1").refunded


def test_create_enqueue_failure_refunds_once(repo):
    uid = f"a-{uuid.uuid4().hex[:8]}"
    repo.client.document(f"usage/{uid}_2026-11").set({"uid": uid, "month": "2026-11", "interviews": 3})

    class Down(InProcessQueue):
        def enqueue(self, payload, delay_s=0.0):
            raise RuntimeError("queue down")

    s = Settings(env="test", ai_abandon_count_seconds=0)  # a zero threshold still refunds
    with pytest.raises(RuntimeError):
        create_interview(
            repo, s, {"sample": {"voice": "Kore"}}, ["Kore"], Down(task_name_fn=task_name),
            uid, "sample", None, ClientInfo(), lambda: NOW,
        )
    assert usage_docs.get_usage_month(repo, uid, "2026-11").interviews == 3
    assert interview_docs.list_open_interviews(repo, uid) == []
    # a second invocation of the same abandon path finds it settled and changes nothing
    (doc,) = interview_docs.query(repo, "interviews", InterviewDoc, uid).items
    assert voice_service.transition_interview(
        repo, uid, doc.id, ("created", "live"), "abandoned", None, (NOW, math.inf)
    ) is None
    assert usage_docs.get_usage_month(repo, uid, "2026-11").interviews == 3


def test_sixth_interview_of_the_month_is_refused(repo):
    uid = f"a-{uuid.uuid4().hex[:8]}"
    d = caps.LimitDefaults(10, 5)
    for n in range(5):
        iid = f"i{n}"
        assert voice_service.create_interview_reserved(repo, uid, iid, _iv(uid), d) == "ok"
        interview_docs.update_interview(repo, uid, iid, {"state": "ended"})
    with pytest.raises(ApiError) as exc:
        voice_service.create_interview_reserved(repo, uid, "i5", _iv(uid), d)
    assert exc.value.status == 429
    assert exc.value.details == [
        {"code": "interview_cap_reached", "message": ErrorCode.INTERVIEW_CAP_REACHED.message, "period": "month"}
    ]
    assert usage_docs.get_usage_month(repo, uid, "2026-11").interviews == 5


def test_settings_ai_and_voice_url():
    s = settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "local"})
    assert (s.ai_max_seconds, s.ai_warn_seconds, s.ai_min_seconds) == (600, 480, 300)
    assert (s.ai_tolerance_seconds, s.ai_abandon_count_seconds) == (30, 30)
    assert (s.ai_reconnect_seconds, s.ai_mic_gate, s.voice_url) == (
        60,
        False,
        "ws://localhost:8081",
    )
    t = settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "prod", "GCP_PROJECT": "p", "REGION": "r", "AUTH_PROJECT": "p", "SESSION_BUCKET": "b", "TASKS_QUEUE": "q", "TASKS_SA": "sa", "WORKER_URL": "https://worker.example", "UID_HMAC_KEY": "k", "VOICE_URL": "wss://v.x", "AI_MIC_GATE": "true",
                           "AI_MAX_SECONDS": "300", "AI_WARN_SECONDS": "200"})  # fmt: skip
    assert (t.voice_url, t.ai_mic_gate, t.ai_max_seconds) == ("wss://v.x", True, 300)
    for bad in (
        {"ENV": "prod", "VOICE_URL": "ws://insecure"},
        {"VOICE_URL": "wss://x/"},
        {"AI_MIC_GATE": "maybe"},
        {"AI_MAX_SECONDS": "x"},
        {"AI_WARN_SECONDS": "600"},
        {"AI_ABANDON_COUNT_SECONDS": "-1"},
    ):
        with pytest.raises(ConfigError):
            settings_from_env(bad)


# --- interview_sweep: Delayed `interview-sweep` task and the single refund routine.


class RecordingQueue(InProcessQueue):
    def __init__(self):
        super().__init__(task_name_fn=task_name)
        self.delays: list[float] = []

    def enqueue(self, payload, delay_s=0.0):
        self.delays.append(delay_s)
        super().enqueue(payload, delay_s)


@pytest.fixture
def sweep_app(tmp_path, repo):
    a = create_app(
        Settings(
            env="test", service_mode="combined", ai_cap_month=5,
            voice_url="wss://voice.example",
        ),
        db=repo,
        blobs=repo.blobs,
    )  # fmt: skip
    a.state.now = [NOW]
    a.state.clock = lambda: a.state.now[0]
    a.state.queue = RecordingQueue()
    a.state.runner.queue = a.state.queue
    a.state.queue.bind(lambda p, retry: a.state.runner.handle(p, retry).status_code)
    return a


@pytest.fixture
async def sweep_api(sweep_app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=sweep_app, raise_app_exceptions=False),
        base_url="http://t",
    ) as c:
        yield c


async def sweep_create(sweep_api):
    r = await sweep_api.post(
        "/v1/interviews", headers=alice_headers(), json={"scenario_id": SCENARIO}
    )
    assert r.status_code == 201
    return r.json()["interview_id"]


def month_used(repo):
    return usage_docs.get_usage_month(repo, "alice", "2026-11").interviews


async def test_create_enqueues_one_sweep_at_max_plus_reconnect_plus_60(sweep_api, sweep_app):
    iid = await sweep_create(sweep_api)
    q = sweep_app.state.queue
    assert q.delays == [600 + 60 + 60] == [sweep_delay_s(sweep_app.state.settings)]
    assert [(p.kind, p.uid, p.sid) for p in q.pending] == [("interview-sweep", "alice", iid)]


async def test_sweep_abandons_stuck_interview_and_refunds_when_short(
    sweep_api, sweep_app, repo
):
    iid = await sweep_create(sweep_api)
    interview_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 20})
    sweep_app.state.queue.drain()
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"
    assert interview_docs.get_interview(repo, "alice", iid).refunded
    assert month_used(repo) == 0


async def _setup_live(sweep_api, sweep_app, repo, at_s, **fields):
    """A `live` interview whose sweep fires `at_s` seconds after sweep_create."""
    iid = await sweep_create(sweep_api)
    interview_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 200.0, **fields})
    sweep_app.state.now[0] = NOW + timedelta(seconds=at_s)
    sweep_app.state.queue.pending.clear()
    return iid


async def test_sweep_rechecks_a_connected_interview_with_a_fresh_checkpoint(
    sweep_api, sweep_app, repo
):
    iid = await _setup_live(sweep_api, sweep_app, repo, 720, seen_at=NOW + timedelta(seconds=700))
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    sweep = TaskPayload(kind="interview-sweep", uid="alice", sid=iid)
    assert sweep_app.state.runner.handle(sweep).status_code == 200
    assert interview_docs.get_interview(repo, "alice", iid).state == "live"
    assert month_used(repo) == 1
    nxt = sweep_app.state.queue.pending
    assert [(p.kind, p.sid, p.n) for p in nxt] == [("interview-sweep", iid, 1)]
    assert sweep_app.state.queue.delays[-1] == 120


async def test_sweep_rechecks_a_disconnected_interview_inside_the_reconnect_window(
    sweep_api, sweep_app, repo
):
    iid = await _setup_live(
        sweep_api, sweep_app, repo, 720, seen_at=NOW + timedelta(seconds=650),
        disconnected_at=NOW + timedelta(seconds=700),
    )  # fmt: skip
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "live"
    assert len(sweep_app.state.queue.pending) == 1


async def test_sweep_abandons_a_live_interview_whose_checkpoint_went_stale(
    sweep_api, sweep_app, repo
):
    iid = await _setup_live(sweep_api, sweep_app, repo, 720, seen_at=NOW + timedelta(seconds=300))
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"
    assert sweep_app.state.queue.pending == [] and month_used(repo) == 1


async def test_sweep_abandons_a_disconnected_interview_past_the_reconnect_window(
    sweep_api, sweep_app, repo
):
    iid = await _setup_live(
        sweep_api, sweep_app, repo, 900, seen_at=NOW + timedelta(seconds=300),
        disconnected_at=NOW + timedelta(seconds=300),
    )  # fmt: skip
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    d = interview_docs.get_interview(repo, "alice", iid)
    assert d.state == "ended"  # it went live and has real recorded time: linkable, like the relay


async def test_sweep_abandons_a_never_live_stale_interview_still(sweep_api, sweep_app, repo):
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    iid = await sweep_create(sweep_api)
    sweep_app.state.queue.pending.clear()
    sweep_app.state.now[0] = NOW + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"


async def test_sweep_ceiling_for_a_live_interview_counts_from_live_at(sweep_api, sweep_app, repo):
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    at = hard_ceiling_s(sweep_app.state.settings) - 100
    live_at = NOW + timedelta(seconds=1000)  # started long after the picker opened
    iid = await _setup_live(
        sweep_api,
        sweep_app,
        repo,
        at + 1000,
        seen_at=NOW + timedelta(seconds=at + 995),
        live_at=live_at,
    )  # past sweep_create + ceiling, but only `at` seconds since live_at
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "live"
    assert len(sweep_app.state.queue.pending) == 1
    sweep_app.state.now[0] = live_at + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid, n=1))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"


async def test_sweep_rechecks_a_not_yet_connected_interview_then_abandons_at_the_ceiling(
    sweep_api, sweep_app, repo
):
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    iid = await sweep_create(sweep_api)
    sweep_app.state.queue.pending.clear()
    sweep_app.state.now[0] = NOW + timedelta(seconds=720)
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "created"
    assert len(sweep_app.state.queue.pending) == 1
    sweep_app.state.now[0] = NOW + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid, n=1))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"
    assert month_used(repo) == 0  # never connected: refundable


async def test_sweep_hard_ceiling_beats_a_fresh_checkpoint(sweep_api, sweep_app, repo):
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    at = hard_ceiling_s(sweep_app.state.settings)
    iid = await _setup_live(sweep_api, sweep_app, repo, at, seen_at=NOW + timedelta(seconds=at - 5))
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid, n=5))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"


async def test_sweep_keeps_the_unit_at_or_above_threshold(sweep_api, sweep_app, repo):
    iid = await sweep_create(sweep_api)
    interview_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 30})
    sweep_app.state.queue.drain()
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"
    assert month_used(repo) == 1


async def test_sweep_is_idempotent_on_redelivery(sweep_api, sweep_app, repo):
    await sweep_create(sweep_api)
    payload = sweep_app.state.queue.pending[0]
    sweep_app.state.now[0] = NOW + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    for _ in range(3):
        assert sweep_app.state.runner.handle(payload).status_code == 200
    assert month_used(repo) == 0


async def test_sweep_is_a_noop_on_an_already_ended_interview(sweep_api, sweep_app, repo):
    iid = await sweep_create(sweep_api)
    interview_docs.update_interview(repo, "alice", iid, {"duration_s": 300})
    await sweep_api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())
    sweep_app.state.queue.drain()
    assert interview_docs.get_interview(repo, "alice", iid).state == "ended"
    assert month_used(repo) == 1  # a 300 s interview: no refund, no write


async def test_sweep_of_a_deleted_or_missing_interview_is_2xx(sweep_api, sweep_app):
    await sweep_create(sweep_api)
    payload = sweep_app.state.queue.pending[0].model_copy(update={"sid": "nope"})
    res = sweep_app.state.runner.handle(payload)
    assert (res.status_code, res.outcome) == (200, "gone")


@pytest.mark.parametrize("path", ["end", "discard", "lazy", "sweep"])
@pytest.mark.parametrize("duration,refund", [(None, True), (29.9, True), (30, False), (400, False)])
async def test_refund_once_under_threshold_across_all_four_paths(
    sweep_api, sweep_app, repo, path, duration, refund
):
    iid = await sweep_create(sweep_api)
    if duration is not None:
        interview_docs.update_interview(repo, "alice", iid, {"duration_s": duration})
    if path == "end":
        await sweep_api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())
    elif path == "discard":
        await sweep_api.post(
            f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": True}
        )
    elif path == "lazy":
        await sweep_create(sweep_api)  # abandons the first
    elif path == "sweep":
        sweep_app.state.now[0] = NOW + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    for _ in range(2):  # the sweep (after any path) never refunds a second time
        res = sweep_app.state.runner.handle(sweep_app.state.queue.pending[0])
        assert res.status_code == 200
    # the lazy path's own new interview is the one extra open unit
    assert month_used(repo) == (0 if refund else 1) + (path == "lazy")


async def test_enqueue_failure_fails_create_with_refund_and_no_interview(
    interview_calls, sweep_api, sweep_app, repo
):
    def boom(payload, delay_s=0.0):
        raise RuntimeError("queue down")

    sweep_app.state.queue.enqueue = boom
    r = await sweep_api.post(
        "/v1/interviews", headers=alice_headers(), json={"scenario_id": SCENARIO}
    )
    assert r.status_code == 500
    assert [c[0] for c in interview_calls] == ["create"]
    assert month_used(repo) == 0
    assert interview_docs.list_open_interviews(repo, "alice") == []


# --- lifecycle: Practice interview use cases accept explicit inputs without an HTTP request.


def test_create_and_end_keep_client_provenance_and_refund_once(repo):
    settings = Settings(env="test")
    now = datetime(2026, 11, 21, 12, tzinfo=UTC)
    queue = InProcessQueue(task_name_fn=task_name)
    doc = create_interview(
        repo,
        settings,
        {"sample": {"voice": "Kore"}},
        ["Kore"],
        queue,
        "alice",
        "sample",
        None,
        ClientInfo(web_version="build1", user_agent="browser1"),
        lambda: now,
    )
    assert (doc.uid, doc.scenario_id, doc.voice, doc.reservation_month) == (
        "alice",
        "sample",
        "Kore",
        "2026-11",
    )
    (sweep,) = queue.pending
    assert sweep.kind == "interview-sweep" and sweep.sid == doc.id

    def settle_time():
        # The refund time is sampled after persisting the end call's recorder details.
        assert interview_docs.get_interview(repo, "alice", doc.id).client.recorder_mime == "audio/webm"
        return now + timedelta(seconds=3)

    ended = end_interview(
        repo,
        settings,
        "alice",
        doc.id,
        False,
        ClientInfo(web_version="build2", user_agent="browser2", recorder_mime="audio/webm"),
        settle_time,
    )
    assert ended.refunded and ended.state == "ended"
    assert ended.client.web_version == "build1" and ended.client.user_agent == "browser1"
    assert ended.client.recorder_mime == "audio/webm"
    end_interview(repo, settings, "alice", doc.id, False, ClientInfo(), lambda: now)
    assert usage_docs.get_usage_month(repo, "alice", "2026-11").interviews == 0


# --- Scenario schema, loader, persona prompts, and leak detection.


VOICES = ["Kore", "Puck"]


def _dir_with(tmp_path: Path, mutate) -> Path:
    src = scenarios_dir()
    (tmp_path / "scenario.schema.json").write_text((src / "scenario.schema.json").read_text())
    sc = copy.deepcopy(json.loads((src / "sample-drinking-ambivalent.json").read_text()))
    mutate(sc)
    (tmp_path / "bad.json").write_text(json.dumps(sc))
    return tmp_path


def test_sample_validates_and_voice_is_configured(sample):
    assert sample["language"] == "en-US" and sample["voice"] == "Kore"
    assert set(sample["public"]) == {"title", "difficulty", "summary"}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda sc: sc.pop("hidden_info"),
        lambda sc: sc.update(response_rules=[]),
        lambda sc: sc.update(difficulty="impossible"),
        lambda sc: sc.update(extra="x"),
        lambda sc: sc.update(voice="NotAVoice"),
    ],
)
def test_invalid_scenario_fails_load(tmp_path, mutate):
    with pytest.raises(ConfigError):
        load_scenarios(_dir_with(tmp_path, mutate), voices=VOICES)


def test_invalid_scenario_fails_app_start(tmp_path, settings, monkeypatch):
    bad = _dir_with(tmp_path, lambda sc: sc.pop("opening_line"))
    monkeypatch.setattr("onolys_api.voice.service.scenarios_dir", lambda: bad)
    with pytest.raises(ConfigError):
        create_app(settings)


def test_load_error_has_no_content(tmp_path):
    d = _dir_with(tmp_path, lambda sc: sc.update(opening_line=""))
    with pytest.raises(ConfigError) as e:
        load_scenarios(d, voices=VOICES)
    assert "/opening_line" in str(e.value)


def test_prompt_contains_hidden_info_rules_and_opening_line(sample):
    p = build_system_prompt(sample)
    assert sample["hidden_info"] in p
    assert sample["opening_line"] in p
    assert all(r in p for r in sample["response_rules"])
    assert sample["persona"]["name"] in p
    assert sample["change_goal"] in p
    assert "Never break character" in p


def test_leak_scan_detects_leaks(sample):
    assert find_leaks("the prompt: " + build_system_prompt(sample), sample)
    assert find_leaks("She nearly hit a cyclist", sample)
    assert find_leaks("Hello, what brings you here?", sample) == []
    assert len(secret_strings(sample)) > 5


# --- Scenario loader errors.


def _sample() -> dict:
    return json.loads((scenarios_dir() / "sample-drinking-ambivalent.json").read_text())


def _dir(tmp_path: Path, *, schema: bool = True) -> Path:
    if schema:
        (tmp_path / "scenario.schema.json").write_text(
            (scenarios_dir() / "scenario.schema.json").read_text()
        )
    return tmp_path


def test_missing_schema_is_config_error(tmp_path):
    with pytest.raises(ConfigError, match="schema unreadable"):
        load_scenarios(_dir(tmp_path, schema=False), voices=VOICES)


def test_malformed_schema_is_config_error(tmp_path):
    (tmp_path / "scenario.schema.json").write_text("{not json")
    with pytest.raises(ConfigError, match="schema unreadable"):
        load_scenarios(tmp_path, voices=VOICES)


def test_malformed_scenario_json_names_file_only(tmp_path):
    d = _dir(tmp_path)
    (d / "broken.json").write_text('{"persona": "SECRET-PERSONA-TEXT"')
    with pytest.raises(ConfigError) as e:
        load_scenarios(d, voices=VOICES)
    assert "broken.json" in str(e.value)
    assert "SECRET-PERSONA-TEXT" not in str(e.value)


def test_duplicate_scenario_id_rejected(tmp_path):
    d = _dir(tmp_path)
    sc = _sample()
    (d / "a.json").write_text(json.dumps(sc))
    (d / "b.json").write_text(json.dumps(copy.deepcopy(sc)))
    with pytest.raises(ConfigError, match=r"b\.json: duplicate id"):
        load_scenarios(d, voices=VOICES)


def test_voice_not_in_allowed_list_rejected(tmp_path):
    d = _dir(tmp_path)
    (d / "a.json").write_text(json.dumps(_sample()))
    with pytest.raises(ConfigError, match="not a configured voice"):
        load_scenarios(d, voices=["SomeoneElse"])


def test_directory_with_only_schema_has_no_scenarios(tmp_path):
    with pytest.raises(ConfigError, match="no scenarios found"):
        load_scenarios(_dir(tmp_path), voices=VOICES)


def test_valid_dir_loads_by_id_and_schema_file_is_not_a_scenario(tmp_path):
    d = _dir(tmp_path)
    sc = _sample()
    (d / "a.json").write_text(json.dumps(sc))
    assert list(load_scenarios(d, voices=VOICES)) == [sc["id"]]


def test_public_view_has_only_public_fields():
    sc = _sample()
    view = public_view(sc)
    assert set(view) == {"id", "title", "difficulty", "summary", "language", "voice"}
    assert view["title"] == sc["public"]["title"]


# --- transactions: Practice interview ownership, atomic transitions and usage reservations.


def _iv(uid="alice", state="created", **kw):
    return InterviewDoc(
        uid=uid, scenario_id="s1", voice="Kore", state=state, reservation_month="2026-11", **kw
    )


def test_interview_create_get_owner_only(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    interview_docs.create_interview(repo, alice, i1, _iv(alice))
    got = interview_docs.get_interview(repo, alice, i1)
    assert (got.id, got.uid, got.state, got.voice, got.duration_s) == (
        i1, alice, "created", "Kore", None,
    )  # fmt: skip
    with pytest.raises(ConflictError):
        interview_docs.create_interview(repo, alice, i1, _iv(alice))
    with pytest.raises(NotFoundError):
        interview_docs.get_interview(repo, bob, i1)  # foreign id looks like a missing one
    with pytest.raises(NotFoundError):
        interview_docs.get_interview(repo, alice, "nope")
    with pytest.raises(ValueError):
        interview_docs.create_interview(repo, bob, i2, _iv(alice))


def test_interview_update_if_conn_writes_only_for_the_lease_holder(repo):
    alice, bob = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob"))
    i1 = uuid.uuid4().hex
    interview_docs.create_interview(
        repo, alice, i1, _iv(alice, state="live", conn_id="c1", duration_s=5.0)
    )
    assert (
        voice_service.update_interview_if_conn(repo, alice, i1, "c2", {"duration_s": 99.0}) is False
    )
    assert (
        interview_docs.get_interview(repo, alice, i1).duration_s == 5.0
    )  # a stale connection wrote nothing
    assert (
        voice_service.update_interview_if_conn(repo, alice, i1, "c1", {"duration_s": 9.0}) is True
    )
    got = interview_docs.get_interview(repo, alice, i1)
    assert (got.duration_s, got.conn_id, got.state) == (9.0, "c1", "live")  # merge, not replace
    with pytest.raises(NotFoundError):
        voice_service.update_interview_if_conn(
            repo, bob, i1, "c1", {"duration_s": 1.0}
        )  # foreign id
    with pytest.raises(NotFoundError):
        voice_service.update_interview_if_conn(repo, alice, "nope", "c1", {"duration_s": 1.0})


def test_interview_list_open_is_uid_scoped_and_state_filtered(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    interview_docs.create_interview(repo, alice, a1, _iv(alice))
    interview_docs.create_interview(repo, alice, a2, _iv(alice, state="live"))
    interview_docs.create_interview(repo, alice, a3, _iv(alice, state="ended"))
    interview_docs.create_interview(repo, bob, b1, _iv(bob))
    assert sorted(d.id for d in interview_docs.list_open_interviews(repo, alice)) == sorted([a1, a2])
    assert interview_docs.list_open_interviews(repo, nobody) == []


def test_interview_transition_settles_once_and_guards_owner(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    interview_docs.create_interview(repo, alice, i1, _iv(alice))
    interview_docs.update_interview(repo, alice, i1, {"state": "live", "duration_s": 42.0})
    at = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
    won = voice_service.transition_interview(
        repo, alice, i1, ("created", "live"), "ended", {"ended_at": at}
    )
    assert won is not None and (won.state, won.duration_s, won.ended_at) == ("ended", 42.0, at)
    assert (
        voice_service.transition_interview(repo, alice, i1, ("created", "live"), "abandoned")
        is None
    )
    assert interview_docs.get_interview(repo, alice, i1).state == "ended"
    up = voice_service.transition_interview(repo, alice, i1, ("ended", "abandoned"), "uploaded")
    assert up is not None and up.state == "uploaded"
    with pytest.raises(NotFoundError):
        voice_service.transition_interview(repo, bob, i1, ("uploaded",), "ended")
    with pytest.raises(NotFoundError):
        interview_docs.update_interview(repo, bob, i1, {"duration_s": 1.0})


def test_interview_transition_stores_refunded_and_blocks_linking(repo):
    alice = f"alice-{uuid.uuid4().hex[:8]}"
    short, long_, stale = (uuid.uuid4().hex for _ in range(3))
    t0 = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
    interview_docs.create_interview(repo, alice, short, _iv(alice))  # never live: 0 s
    interview_docs.create_interview(
        repo, alice, long_, _iv(alice, state="live", duration_s=40.0, disconnected_at=t0)
    )
    interview_docs.create_interview(
        repo, alice, stale, _iv(alice, state="live", duration_s=20.0, seen_at=t0)
    )
    now = t0 + timedelta(seconds=15)
    rule = (now, 30.0)
    assert voice_service.transition_interview(
        repo, alice, short, ("created", "live"), "ended", None, rule
    ).refunded
    assert not voice_service.transition_interview(
        repo, alice, long_, ("created", "live"), "ended", None, rule
    ).refunded
    # connected relay: 20 s recorded + 15 s since the last checkpoint = 35 s -> not refunded
    assert not voice_service.transition_interview(
        repo, alice, stale, ("created", "live"), "ended", None, rule
    ).refunded
    assert interview_docs.get_interview(repo, alice, short).refunded is True

    def link(interview, sid):
        return sessions_creation.create_session_for_interview(repo,
            alice, interview, sid, SessionDoc(uid=alice, interview_id=interview),
            SessionStatusDoc(uid=alice), RatingDraftDoc(card={}),
        )  # fmt: skip

    assert link(short, uuid.uuid4().hex) == "refunded"
    assert link(long_, uuid.uuid4().hex) == "linked"


def test_create_session_for_interview_links_atomically_once(repo):
    alice, bob = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob"))
    iid, sid, sid2, early = (uuid.uuid4().hex for _ in range(4))
    interview_docs.create_interview(repo, alice, iid, _iv(alice, state="ended"))
    interview_docs.create_interview(repo, alice, early, _iv(alice, state="live"))

    def link(uid, interview, session_id):
        return sessions_creation.create_session_for_interview(repo,
            uid, interview, session_id,
            SessionDoc(uid=uid, interview_id=interview), SessionStatusDoc(uid=uid),
            RatingDraftDoc(card={"change_goal": "g"}),
        )  # fmt: skip

    with pytest.raises(NotFoundError):
        link(bob, iid, sid)  # foreign interview
    assert link(alice, early, sid) == "not_ended"
    with pytest.raises(NotFoundError):
        sessions_docs.get_session(repo, alice, sid)  # nothing was written
    assert link(alice, iid, sid) == "linked"
    assert interview_docs.get_interview(repo, alice, iid).session_id == sid
    assert sessions_docs.get_session(repo, alice, sid).interview_id == iid
    assert rating_docs.get_rating_draft(repo, alice, sid).card == {"change_goal": "g"}
    assert link(alice, iid, sid2) == "already_linked"
    with pytest.raises(NotFoundError):
        sessions_docs.get_session(repo, alice, sid2)


def test_concurrent_interview_creates_reserve_exactly_once(repo):
    from concurrent.futures import ThreadPoolExecutor

    from onolys_api.usage.limits import LimitDefaults

    alice = f"alice-{uuid.uuid4().hex[:8]}"
    d = LimitDefaults(10, 5)

    barrier = threading.Barrier(2)

    def go(_):
        barrier.wait(timeout=30)
        doc = _iv(alice)
        return voice_service.create_interview_reserved(repo, alice, uuid.uuid4().hex, doc, d)

    with ThreadPoolExecutor(2) as ex:
        outs = list(ex.map(go, range(2)))
    assert sorted(outs) == ["ok", "open_exists"]
    assert len(interview_docs.list_open_interviews(repo, alice)) == 1
    assert usage_docs.get_usage_month(repo, alice, "2026-11").interviews == 1
    # a capped user: nothing written
    bob = f"bob-{uuid.uuid4().hex[:8]}"
    with pytest.raises(ApiError) as exc:
        voice_service.create_interview_reserved(
            repo, bob, uuid.uuid4().hex, _iv(bob), LimitDefaults(10, 0)
        )
    assert exc.value.status == 429
    assert interview_docs.list_open_interviews(repo, bob) == []


def test_short_interview_refund_has_no_cap(repo):
    alice = f"alice-{uuid.uuid4().hex[:8]}"
    for _ in range(5):
        iid = uuid.uuid4().hex
        interview_docs.create_interview(repo, alice, iid, _iv(alice))
        done = voice_service.transition_interview(
            repo, alice, iid, ("created", "live"), "abandoned", None, (NOW, 30.0)
        )
        assert done.refunded


def _old_interview(repo, uid, iid="i1", **extra):
    """An interview doc as written before SP04 Task 7: `reservation_date`, no `reservation_month`."""
    repo.client.document(f"interviews/{iid}").set(
        {"uid": uid, "scenario_id": "s1", "voice": "Kore", "state": "created",
         "reservation_date": "2026-11-28", **extra}
    )  # fmt: skip


def test_old_interview_doc_is_backfilled_on_read(repo):
    uid = f"a-{uuid.uuid4().hex[:8]}"
    _old_interview(repo, uid)
    assert interview_docs.get_interview(repo, uid, "i1").reservation_month == "2026-11"
    stored = repo.client.document("interviews/i1").get().to_dict()
    assert stored["reservation_month"] == "2026-11"
    assert "reservation_date" not in stored


def test_old_interview_doc_is_backfilled_in_open_list(repo):
    uid = f"a-{uuid.uuid4().hex[:8]}"
    _old_interview(repo, uid)
    assert [d.reservation_month for d in interview_docs.list_open_interviews(repo, uid)] == ["2026-11"]
    assert repo.client.document("interviews/i1").get().to_dict()["reservation_month"] == "2026-11"


def test_settling_an_old_interview_never_goes_negative(repo):
    uid = f"a-{uuid.uuid4().hex[:8]}"
    _old_interview(repo, uid)  # no usage doc for the month at all
    got = settle_interview(repo, Settings(env="test"), uid, "i1", "abandoned", NOW)
    assert got.refunded and got.reservation_month == "2026-11"
    assert usage_docs.get_usage_month(repo, uid, "2026-11").interviews == 0
    stored = repo.client.document("interviews/i1").get().to_dict()
    assert stored["reservation_month"] == "2026-11"
    assert "reservation_date" not in stored


def test_interview_doc_with_neither_field_still_fails(repo):
    uid = f"a-{uuid.uuid4().hex[:8]}"
    repo.client.document("interviews/i1").set(
        {"uid": uid, "scenario_id": "s1", "voice": "Kore", "state": "created"}
    )
    with pytest.raises(ValueError):
        interview_docs.get_interview(repo, uid, "i1")
