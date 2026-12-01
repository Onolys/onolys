"""Speakers, transcript read and the first-run gate.

Runs against the isolated local Firestore emulator.
"""

import itertools
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
import pytest
from helpers.auth import emulator_token
from helpers.cards import valid_card
from helpers.document_builders import create_running_run, publish_fixture_report
from onolys_engine import Transcript, TranscriptTurn
from starlette.testclient import TestClient

from onolys_api.app import create_app
from onolys_api.config import Settings
from onolys_api.data import docs as data_docs
from onolys_api.data.local_blobs import LocalBlobStore
from onolys_api.data.models import SttInfo
from onolys_api.pipeline import reservations as pipeline_reservations
from onolys_api.pipeline.reservations import StartPolicy
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.rating.cards import save_rating
from onolys_api.sessions.state import advance
from onolys_api.tasks.queue import TaskPayload
from onolys_api.usage import limits as caps

pytestmark = pytest.mark.unit
TID = "current"
CARD = valid_card()


@pytest.fixture
def repo(tmp_path, *, db_factory):
    blobs = LocalBlobStore(tmp_path / "blobs", bucket="test-bucket")
    return db_factory(blobs)


class RecordingQueue:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[TaskPayload] = []
        self.fail = fail
        self._lock = threading.Lock()

    def enqueue(self, payload: TaskPayload, delay_s: float = 0.0) -> None:
        if self.fail:
            raise RuntimeError("queue down")
        with self._lock:
            self.calls.append(payload)

    @property
    def runs(self) -> list[TaskPayload]:
        return [c for c in self.calls if c.kind == "run"]


def mk_settings(**kw) -> Settings:
    return Settings(env="test", git_sha="sha-test", **kw)


def transcript(speakers=("S1", "S2"), turns_each=4) -> Transcript:
    turns = []
    for _ in range(turns_each):
        for sp in speakers:
            turns.append(
                TranscriptTurn(id=f"t{len(turns)}", speaker=sp, text=f"line {len(turns)} by {sp}",
                     start_ms=len(turns) * 1000, end_ms=len(turns) * 1000 + 900)
            )  # fmt: skip
    return Transcript(turns=turns, language="en", duration_ms=len(turns) * 1000)


def new_session(repo, uid, *, state="transcribing", ready=False, speakers=("S1", "S2"), **fields):
    """A session created through the app's own repo calls, put into `state`."""
    from onolys_api.data.models import SessionDoc, SessionStatusDoc

    sid = uuid.uuid4().hex
    now = datetime.now(UTC)
    data_docs.create_session(repo,
        uid, sid,
        SessionDoc(uid=uid, n_runs=1, preset="p1", stt=SttInfo(provider="x", model="m", language="en"),
                   created_at=now, updated_at=now),
        SessionStatusDoc(uid=uid, updated_at=now),
    )  # fmt: skip
    data_docs.put_transcript(repo, uid, sid, TID, transcript(speakers))
    flags = {"transcript_ready": True} if ready else {}
    data_docs.update_session(repo,
        uid, sid, {"state": state, **flags, **fields}, status={"state": state, **flags}
    )
    return sid


def rate(repo, uid, sid) -> str:
    saved = save_rating(repo, None, mk_settings(), uid, sid, {"change_goal": "g"}, final=True)
    return saved["rating_id"]


def set_flags(repo, uid, sid, **flags):
    data_docs.update_session(repo, uid, sid, dict(flags), status=dict(flags))


def user_counters(repo, uid, date):
    u = data_docs.get_user(repo, uid)
    return (u.active_runs if u else 0), data_docs.get_usage(repo, uid, date).runs


def make_client(repo, settings=None, queue=None):
    app = create_app(settings or mk_settings(), db=repo, blobs=repo.blobs)
    app.state.queue = queue if queue is not None else RecordingQueue()
    return app


@pytest.fixture
async def env(repo):
    queue = RecordingQueue()
    app = make_client(repo, queue=queue)
    uid = f"u{uuid.uuid4().hex[:10]}"
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c, h, repo, uid, queue


# ---------------------------------------------------------------- the gate (repo level)


def test_starts_run_when_all_three_inputs_present(repo):
    uid, queue, s = "u1" + uuid.uuid4().hex[:6], RecordingQueue(), mk_settings()
    sid = new_session(repo, uid, state="awaiting_input", ready=True, clinician_speaker="S1")
    rid = rate(repo, uid, sid)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1")
    maybe_start_first_run(repo, queue, uid, sid, s)
    sess = data_docs.get_session(repo, uid, sid)
    assert sess.state == "running" and sess.first_run_id
    st = data_docs.get_status(repo, uid, sid)
    assert st.state == "running" and st.progress == 45 and st.error_code is None
    (run,) = data_docs.list_runs(repo, uid, sid)
    assert run.run_id == sess.first_run_id and run.status == "pending"
    assert (run.rating_id, run.n_runs, run.preset, run.code_version) == (rid, 1, "p1", "sha-test")
    assert run.stt == SttInfo(provider="x", model="m", language="en")
    assert [(c.kind, c.run_id, c.uid, c.sid) for c in queue.calls] == [
        ("run", run.run_id, uid, sid)
    ]
    assert user_counters(repo, uid, caps.utc_date()) == (1, 1)


@pytest.mark.parametrize("missing", ["transcript_ready", "speaker_confirmed", "rating_submitted"])
def test_nothing_starts_while_an_input_is_missing(repo, missing):
    uid, queue = "u2" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    if missing != "rating_submitted":
        rate(repo, uid, sid)
    flags = {"transcript_ready": True, "speaker_confirmed": True}
    flags[missing] = False
    set_flags(repo, uid, sid, **flags)
    maybe_start_first_run(repo, queue, uid, sid, mk_settings())
    assert data_docs.get_session(repo, uid, sid).state == "awaiting_input"
    assert data_docs.list_runs(repo, uid, sid) == [] and queue.calls == []
    assert user_counters(repo, uid, caps.utc_date()) == (0, 0)


def test_no_rating_revision_still_starts_with_null_rating_id(repo):
    uid, queue = "u3" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    maybe_start_first_run(repo, queue, uid, sid, mk_settings())
    (run,) = data_docs.list_runs(repo, uid, sid)
    assert run.rating_id is None


def test_second_call_is_a_noop(repo):
    uid, queue = "u4" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    for _ in range(3):
        maybe_start_first_run(repo, queue, uid, sid, mk_settings())
    assert len(data_docs.list_runs(repo, uid, sid)) == 1 and len(queue.runs) == 1
    assert user_counters(repo, uid, caps.utc_date()) == (1, 1)


@pytest.mark.parametrize(
    ("kw", "code"),
    [({"session_cap_day": 0}, "daily_cap_reached"), ({"max_active_runs": 0}, "concurrent_runs")],
)
def test_cap_hit_leaves_awaiting_input_with_error_code_and_leaks_nothing(repo, kw, code):
    uid, queue = "u5" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    maybe_start_first_run(repo, queue, uid, sid, mk_settings(**kw))
    sess = data_docs.get_session(repo, uid, sid)
    assert sess.state == "awaiting_input" and sess.first_run_id is None
    assert sess.error is not None and sess.error.code == code
    assert data_docs.get_status(repo, uid, sid).error_code == code
    assert data_docs.list_runs(repo, uid, sid) == [] and queue.calls == []
    assert user_counters(repo, uid, caps.utc_date()) == (0, 0)
    # the cap clears: the next trigger starts the run and clears the code
    maybe_start_first_run(repo, queue, uid, sid, mk_settings())
    sess = data_docs.get_session(repo, uid, sid)
    assert sess.state == "running" and sess.error is None
    assert data_docs.get_status(repo, uid, sid).error_code is None and len(queue.runs) == 1


def _ready(repo, uid, **fields):
    sid = new_session(repo, uid, state="awaiting_input", ready=True, **fields)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    return sid


def test_linked_first_run_is_free_and_works_at_a_full_cap(repo):
    uid, queue = "ux" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = _ready(repo, uid, interview_id="iv1")
    maybe_start_first_run(repo, queue, uid, sid, mk_settings(session_cap_day=0))
    sess = data_docs.get_session(repo, uid, sid)
    assert sess.state == "running" and sess.first_run_id and sess.error is None
    (run,) = data_docs.list_runs(repo, uid, sid)
    assert run.counted is False and len(queue.runs) == 1
    # usage unchanged, but it holds an active slot
    assert user_counters(repo, uid, caps.utc_date()) == (1, 0)


def test_linked_first_run_is_blocked_by_max_active_runs(repo):
    uid, queue = "uy" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = _ready(repo, uid, interview_id="iv1")
    maybe_start_first_run(repo, queue, uid, sid, mk_settings(max_active_runs=0))
    sess = data_docs.get_session(repo, uid, sid)
    assert sess.state == "awaiting_input" and sess.first_run_id is None
    assert sess.error is not None and sess.error.code == "concurrent_runs"
    assert data_docs.list_runs(repo, uid, sid) == [] and queue.calls == []
    assert user_counters(repo, uid, caps.utc_date()) == (0, 0)


def test_unlinked_first_run_counts_one_day(repo):
    uid, queue = "uz" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = _ready(repo, uid)
    maybe_start_first_run(repo, queue, uid, sid, mk_settings())
    (run,) = data_docs.list_runs(repo, uid, sid)
    assert run.counted is True
    assert user_counters(repo, uid, caps.utc_date()) == (1, 1)


@pytest.mark.parametrize(
    "kw,code",
    [
        ({"session_cap_day": 0}, "daily_cap_reached"),
    ],
)
def test_auto_start_at_cap_holds_with_the_matching_error_code(repo, kw, code):
    uid, queue = "uw" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = _ready(repo, uid)
    maybe_start_first_run(repo, queue, uid, sid, mk_settings(**kw))
    sess = data_docs.get_session(repo, uid, sid)
    assert sess.state == "awaiting_input" and sess.error.code == code
    assert data_docs.get_status(repo, uid, sid).error_code == code
    assert data_docs.list_runs(repo, uid, sid) == [] and queue.calls == []
    assert user_counters(repo, uid, caps.utc_date()) == (0, 0)


def test_exempt_release_frees_the_slot_but_never_refunds(repo):
    from onolys_api.pipeline.run import release_once

    uid, queue = "uv" + uuid.uuid4().hex[:6], RecordingQueue()
    reservation = caps.reserve(repo, mk_settings(), uid, "eval")
    date = reservation.date
    caps.release(repo, uid, reservation, refund=False)  # the completed run consumed one unit
    sid = _ready(repo, uid, interview_id="iv1")
    maybe_start_first_run(repo, queue, uid, sid, mk_settings())
    assert user_counters(repo, uid, date) == (1, 1)
    (run,) = data_docs.list_runs(repo, uid, sid)
    release_once(repo, uid, sid, run.run_id, True, date)  # asks for a refund; exempt: none
    assert user_counters(repo, uid, date) == (0, 1)
    release_once(repo, uid, sid, run.run_id, True, date)  # exactly once
    assert user_counters(repo, uid, date) == (0, 1)


def _counted_run(repo, uid, queue):
    sid = _ready(repo, uid)
    maybe_start_first_run(repo, queue, uid, sid, mk_settings(max_active_runs=2))
    (run,) = data_docs.list_runs(repo, uid, sid)
    assert run.counted and not run.released
    return sid, run


def test_release_persists_the_flag_and_releases_exactly_once(repo):
    from onolys_api.pipeline.run import release_once

    uid, queue = "ur" + uuid.uuid4().hex[:6], RecordingQueue()
    date = caps.utc_date()
    sid, run = _counted_run(repo, uid, queue)
    _counted_run(repo, uid, queue)  # a second run: a stray second release would eat its slot
    assert user_counters(repo, uid, date) == (2, 2)
    release_once(repo, uid, sid, run.run_id, True, date)
    assert data_docs.get_run(repo, uid, sid, run.run_id).released is True
    assert user_counters(repo, uid, date) == (1, 1)
    release_once(repo, uid, sid, run.run_id, True, date)
    assert user_counters(repo, uid, date) == (1, 1)


def test_concurrent_release_hands_the_slot_back_once(repo):
    from onolys_api.pipeline.run import release_once

    uid, queue = "uc" + uuid.uuid4().hex[:6], RecordingQueue()
    date = caps.utc_date()
    sid, run = _counted_run(repo, uid, queue)
    _counted_run(repo, uid, queue)
    barrier = threading.Barrier(2)

    def release(_):
        barrier.wait(timeout=30)
        return release_once(repo, uid, sid, run.run_id, True, date)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(release, range(2)))
    assert user_counters(repo, uid, date) == (1, 1)


def test_later_post_runs_style_start_counts_one_after_a_free_first_run(repo):
    from onolys_api.usage.limits import LimitDefaults

    uid, queue = "ut" + uuid.uuid4().hex[:6], RecordingQueue()
    s = mk_settings(session_cap_day=1)
    sid = _ready(repo, uid, interview_id="iv1")
    maybe_start_first_run(repo, queue, uid, sid, s)
    (first,) = data_docs.list_runs(repo, uid, sid)
    data_docs.update_session(repo, uid, sid, {"state": "report_ready", "clinician_speaker": "S1"})
    from onolys_api.pipeline.run import release_once

    release_once(repo, uid, sid, first.run_id, False, caps.utc_date())
    d = LimitDefaults.from_settings(s)
    out = pipeline_reservations.start_run(repo,
        uid, sid, "r2", caps.utc_date(), d, 5, "sha", 45, StartPolicy(allowed_states=("report_ready",))
    )
    assert out == "started"
    assert data_docs.get_run(repo, uid, sid, "r2").counted is True
    assert user_counters(repo, uid, caps.utc_date()) == (1, 1)
    # now the day cap (1) is spent for real
    out = pipeline_reservations.start_run(repo, uid, sid, "r3", caps.utc_date(), d, 5, "sha", 45, StartPolicy(allowed_states=("running",)))
    assert out == "daily_cap"


def test_cap_race_two_sessions_same_user_exactly_one_starts_no_leak(repo):
    uid, queue = "u6" + uuid.uuid4().hex[:6], RecordingQueue()
    s = mk_settings(session_cap_day=1)
    sids = []
    for _ in range(2):
        sid = new_session(repo, uid, state="awaiting_input", ready=True)
        set_flags(
            repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True
        )
        sids.append(sid)
    barrier = threading.Barrier(2)

    def go(sid):
        barrier.wait()
        maybe_start_first_run(repo, queue, uid, sid, s)

    with ThreadPoolExecutor(2) as ex:
        list(ex.map(go, sids))
    states = sorted(data_docs.get_session(repo, uid, sid).state for sid in sids)
    assert states == ["awaiting_input", "running"] and len(queue.runs) == 1
    assert user_counters(repo, uid, caps.utc_date()) == (1, 1)


def test_enqueue_failure_after_commit_fails_the_run_and_refunds(repo):
    uid = "u7" + uuid.uuid4().hex[:6]
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    maybe_start_first_run(repo, RecordingQueue(fail=True), uid, sid, mk_settings())
    sess = data_docs.get_session(repo, uid, sid)
    assert sess.state == "failed" and sess.error is not None
    assert sess.error.code == "upstream_unavailable"
    (run,) = data_docs.list_runs(repo, uid, sid)
    assert run.status == "failed"
    assert user_counters(repo, uid, caps.utc_date()) == (0, 0)


def test_no_queue_does_not_start(repo):
    uid = "u8" + uuid.uuid4().hex[:6]
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    maybe_start_first_run(repo, None, uid, sid, mk_settings())
    assert data_docs.get_session(repo, uid, sid).state == "awaiting_input" and data_docs.list_runs(repo, uid, sid) == []


# ---------------------------------------------------------------- the race

INPUTS = ("transcript", "speaker", "rating")
ORDERS = list(itertools.permutations(INPUTS))


def _land(repo, queue, settings, uid, sid, which):
    """One input landing, exactly as its caller does it: set its flag, then call the hook."""
    if which == "transcript":
        advance(repo, uid, sid, to="awaiting_input", step=None, flags={"transcript_ready": True})
    elif which == "speaker":
        set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1")
    else:
        save_rating(repo, queue, settings, uid, sid, {"change_goal": "g"}, final=True)
        return
    maybe_start_first_run(repo, queue, uid, sid, settings)


def _assert_one_run(repo, queue, uid, sid):
    sess = data_docs.get_session(repo, uid, sid)
    runs = data_docs.list_runs(repo, uid, sid)
    assert len(runs) == 1 and len(queue.runs) == 1
    assert sess.first_run_id == runs[0].run_id == queue.runs[0].run_id
    assert sess.state == "running"
    assert user_counters(repo, uid, caps.utc_date()) == (1, 1)


@pytest.mark.parametrize("order", ORDERS, ids=["-".join(o) for o in ORDERS])
def test_race_all_orders_sequential(repo, order):
    uid, queue = "r" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = new_session(repo, uid)
    for which in order:
        _land(repo, queue, mk_settings(), uid, sid, which)
    _assert_one_run(repo, queue, uid, sid)


def test_race_inputs_concurrent(repo):
    uid, queue = "c" + uuid.uuid4().hex[:6], RecordingQueue()
    sid = new_session(repo, uid)
    barrier = threading.Barrier(3)

    def go(which):
        barrier.wait(timeout=30)
        _land(repo, queue, mk_settings(), uid, sid, which)

    with ThreadPoolExecutor(3) as ex:
        list(ex.map(go, INPUTS))
    _assert_one_run(repo, queue, uid, sid)


def test_race_over_http(repo):
    """Race final rating, speaker confirmation and transcription; retry an early confirm
    once transcription has completed and its committed writes are visible."""
    s, queue = mk_settings(), RecordingQueue()
    app = make_client(repo, s, queue)
    uid = f"h{uuid.uuid4().hex[:8]}"
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    sid = new_session(repo, uid)
    barrier = threading.Barrier(3)

    def request(which):
        with TestClient(app) as c:
            if which == "rating":
                return c.put(f"/v1/sessions/{sid}/rating", headers=h,
                             json={"final": True, "card": CARD})  # fmt: skip
            return c.post(f"/v1/sessions/{sid}/speakers/confirm", headers=h,
                          json={"clinician_speaker": "S1"})  # fmt: skip

    def act(which):
        barrier.wait(timeout=30)
        if which == "transcript":
            advance(repo, uid, sid, to="awaiting_input", step=None,
                    flags={"transcript_ready": True})  # fmt: skip
            maybe_start_first_run(repo, queue, uid, sid, s)
            return None
        return request(which)

    with ThreadPoolExecutor(3) as ex:
        responses = dict(zip(INPUTS, ex.map(act, INPUTS), strict=True))
    for which in ("rating", "speaker"):
        response = responses[which]
        if which == "speaker" and response.status_code == 409:
            assert response.json()["details"][0]["code"] == "invalid_state"
            response = request(which)
        assert response.status_code == 202, response.text
    _assert_one_run(repo, queue, uid, sid)
    # An identical confirmation after the response boundary is idempotent too.
    assert request("speaker").status_code == 202
    _assert_one_run(repo, queue, uid, sid)


# ---------------------------------------------------------------- speakers + transcript (HTTP)


async def test_speakers_lists_three_samples_each_and_all_speakers(env):
    c, h, repo, uid, _ = env
    sid = new_session(repo, uid, state="awaiting_input", ready=True, speakers=("A", "B", "C"))
    r = await c.get(f"/v1/sessions/{sid}/speakers", headers=h)
    assert r.status_code == 200
    j = r.json()
    assert [s["speaker"] for s in j["speakers"]] == ["A", "B", "C"]
    for s in j["speakers"]:
        assert len(s["samples"]) == 3 and all(s["speaker"] in t for t in s["samples"])
        assert s["turn_count"] == 4
    assert j["clinician_speaker"] is None


async def test_speakers_409_before_transcript_ready_and_404_foreign(env):
    c, h, repo, uid, _ = env
    sid = new_session(repo, uid, state="transcribing")
    r = await c.get(f"/v1/sessions/{sid}/speakers", headers=h)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    ok = new_session(repo, uid, state="awaiting_input", ready=True)
    other = {"Authorization": "Bearer " + emulator_token('someone-else')}
    assert (await c.get(f"/v1/sessions/{ok}/speakers", headers=other)).status_code == 404
    body = {"clinician_speaker": "S1"}
    assert (await c.post(f"/v1/sessions/{ok}/speakers/confirm", json=body, headers=other)
            ).status_code == 404  # fmt: skip


async def test_confirm_sets_flag_speaker_and_status(env):
    c, h, repo, uid, queue = env
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    r = await c.post(f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S2"},
                     headers=h)  # fmt: skip
    assert r.status_code == 202 and r.json()["clinician_speaker"] == "S2"
    s = data_docs.get_session(repo, uid, sid)
    assert (s.clinician_speaker, s.speaker_confirmed, s.state) == ("S2", True, "awaiting_input")
    assert data_docs.get_status(repo, uid, sid).speaker_confirmed is True
    assert queue.calls == []  # rating still missing
    g = (await c.get(f"/v1/sessions/{sid}/speakers", headers=h)).json()
    assert g["clinician_speaker"] == "S2"


async def test_confirm_unknown_speaker_422_and_wrong_state_409(env):
    c, h, repo, uid, _ = env
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    r = await c.post(f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "ZZ"},
                     headers=h)  # fmt: skip
    assert r.status_code == 422 and r.json()["details"][0]["code"] == "invalid_parameters"
    assert data_docs.get_session(repo, uid, sid).speaker_confirmed is False
    for state, ready in (("transcribing", False), ("running", True)):
        sid = new_session(repo, uid, state=state, ready=ready)
        r = await c.post(f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"},
                         headers=h)  # fmt: skip
        assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"


async def test_confirm_in_report_ready_is_refused_and_changes_nothing(env):
    """No rerun is possible in `report_ready`, so relabelling is refused."""
    c, h, repo, uid, queue = env
    sid = new_session(repo, uid, ready=True, clinician_speaker="S1", speaker_confirmed=True)
    rate(repo, uid, sid)
    create_running_run(repo, uid, sid, "run0")
    set_flags(repo, uid, sid, first_run_id="run0")
    assert publish_fixture_report(repo, uid, sid, "run0", {"k": "v"}) is not None
    before = data_docs.get_report(repo, uid, sid, "run0")
    runs_before = data_docs.list_runs(repo, uid, sid)
    r = await c.post(f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S2"},
                     headers=h)  # fmt: skip
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    s = data_docs.get_session(repo, uid, sid)
    assert (s.clinician_speaker, s.state, s.first_run_id) == ("S1", "report_ready", "run0")
    assert data_docs.get_report(repo, uid, sid, "run0") == before
    assert data_docs.list_runs(repo, uid, sid) == runs_before and queue.calls == []


@pytest.mark.parametrize("state", ["failed", "cancelled", "deleting"])
@pytest.mark.parametrize("speaker", ["S1", "S2"])
async def test_confirm_terminal_state_refused_even_same_speaker(env, state, speaker):
    c, h, repo, uid, queue = env
    sid = new_session(repo, uid, state=state, ready=True, clinician_speaker="S1",
                      speaker_confirmed=True, first_run_id="run0")
    before = data_docs.get_session(repo, uid, sid)
    r = await c.post(f"/v1/sessions/{sid}/speakers/confirm",
                     json={"clinician_speaker": speaker}, headers=h)
    assert r.status_code == (404 if state == "deleting" else 409)
    assert data_docs.get_session(repo, uid, sid) == before
    assert queue.calls == []


@pytest.mark.parametrize("state", ["awaiting_input", "running", "report_ready"])
async def test_confirm_same_speaker_no_write_and_attempts_start(env, monkeypatch, state):
    from onolys_api.sessions import inputs

    c, h, repo, uid, _ = env
    sid = new_session(repo, uid, state=state, ready=True, clinician_speaker="S1",
                      speaker_confirmed=True)
    before, status = data_docs.get_session(repo, uid, sid), data_docs.get_status(repo, uid, sid)
    calls = []
    monkeypatch.setattr(inputs, "maybe_start_first_run", lambda *args: calls.append(args))
    r = await c.post(f"/v1/sessions/{sid}/speakers/confirm",
                     json={"clinician_speaker": "S1"}, headers=h)
    assert r.status_code == 202
    assert r.json()["session"]["status"] == state
    assert data_docs.get_session(repo, uid, sid) == before
    assert data_docs.get_status(repo, uid, sid) == status
    assert len(calls) == 1 and calls[0][2:4] == (uid, sid)
    for different in ("S2", "ZZ"):
        r = await c.post(f"/v1/sessions/{sid}/speakers/confirm",
                         json={"clinician_speaker": different}, headers=h)
        assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    assert len(calls) == 1
    assert data_docs.get_session(repo, uid, sid) == before


async def test_confirm_same_speaker_recovers_missed_first_start(env):
    c, h, repo, uid, queue = env
    sid = new_session(repo, uid, state="awaiting_input", ready=True,
                      clinician_speaker="S1", speaker_confirmed=True, rating_submitted=True)
    r = await c.post(f"/v1/sessions/{sid}/speakers/confirm",
                     json={"clinician_speaker": "S1"}, headers=h)
    assert r.status_code == 202
    _assert_one_run(repo, queue, uid, sid)


async def test_transcript_read_owner_scoped_no_store_with_roles(env):
    c, h, repo, uid, _ = env
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    r = await c.get(f"/v1/sessions/{sid}/transcript", headers=h)
    assert r.status_code == 200 and r.headers["cache-control"] == "private, no-store"
    j = r.json()
    assert j["language"] == "en" and j["duration_ms"] == 8000 and j["clinician_speaker"] is None
    assert len(j["turns"]) == 8 and all(t["role"] is None for t in j["turns"])
    assert set(j["turns"][0]) == {"id", "speaker", "role", "start_ms", "end_ms", "text"}
    await c.post(f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S2"},
                 headers=h)  # fmt: skip
    j = (await c.get(f"/v1/sessions/{sid}/transcript", headers=h)).json()
    assert j["clinician_speaker"] == "S2"
    assert {(t["speaker"], t["role"]) for t in j["turns"]} == {
        ("S1", "client"),
        ("S2", "clinician"),
    }
    other = {"Authorization": "Bearer " + emulator_token('someone-else')}
    assert (await c.get(f"/v1/sessions/{sid}/transcript", headers=other)).status_code == 404


async def test_transcript_409_before_ready(env):
    c, h, repo, uid, _ = env
    sid = new_session(repo, uid, state="transcribing")
    r = await c.get(f"/v1/sessions/{sid}/transcript", headers=h)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"


async def test_confirm_then_rating_over_http_starts_exactly_one_run(env):
    c, h, repo, uid, queue = env
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    await c.post(f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"},
                 headers=h)  # fmt: skip
    assert queue.calls == []
    r = await c.put(f"/v1/sessions/{sid}/rating", headers=h,
                    json={"final": True, "card": {"change_goal": "g", "notes": "n"}})  # fmt: skip
    assert r.status_code == 202
    _assert_one_run(repo, queue, uid, sid)
    assert (await c.get(f"/v1/sessions/{sid}", headers=h)).json()["status"] == "running"


def test_transcript_view_uses_portable_turn_model():
    from onolys_engine import Transcript, TranscriptTurn

    from onolys_api.sessions.input_routes import TranscriptView

    assert issubclass(TranscriptView, Transcript)
    assert TranscriptView.model_fields["turns"].annotation == list[TranscriptTurn]
