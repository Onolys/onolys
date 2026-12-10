"""Transcript reads and the detector’s first-run reservation.

Runs against the isolated local Firestore emulator.
"""

import threading
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from helpers.auth import emulator_token
from helpers.document_builders import store_transcript
from onolys_engine import Transcript, TranscriptTurn

from onolys_api.app import create_app
from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.pipeline.reservations import StartOutcome, start_run
from onolys_api.rating.cards import save_rating
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SttInfo
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.utils import paths
from onolys_api.utils.config import Settings

pytestmark = pytest.mark.unit
TID = "current"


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
    from onolys_api.sessions.models import SessionDoc, SessionStatusDoc

    sid = uuid.uuid4().hex
    now = datetime.now(UTC)
    sessions_docs.create_session(repo,
        uid, sid,
        SessionDoc(uid=uid, n_runs=1, preset="p1", stt=SttInfo(provider="x", model="m", language="en"),
                   created_at=now, updated_at=now),
        SessionStatusDoc(uid=uid, updated_at=now),
    )  # fmt: skip
    store_transcript(repo, uid, sid, TID, transcript(speakers))
    flags = {"transcript_ready": True} if ready else {}
    sessions_docs.update_session(repo,
        uid, sid, {"state": state, **flags, **fields}, status={"state": state, **flags}
    )
    return sid


def rate(repo, uid, sid) -> str:
    saved = save_rating(repo, uid, sid, {"change_goal": "g"}, final=True)
    return saved["rating_id"]


def set_flags(repo, uid, sid, **flags):
    sessions_docs.update_session(repo, uid, sid, dict(flags), status=dict(flags))


def units_used(repo, uid):
    """Upload units charged this month."""
    return usage_docs.get_usage_month(repo, uid, caps.utc_month()).runs


def charge_session(repo, uid, sid, units=1):
    """Give the session a held charge on the current month, as a submit would."""
    from onolys_api.external.firestore.store import in_transaction
    from onolys_api.usage.allowance import Usage
    from onolys_api.usage.limits import LimitDefaults

    ref = repo.client.document(paths.session(sid))
    defaults = LimitDefaults(eval_month=99, interview_month=99)

    def fn(txn):
        sess = ref.get(transaction=txn).to_dict() or {}
        return Usage.session(repo, txn, uid, ref, sess).charge(units, defaults=defaults)

    assert in_transaction(repo, fn) is True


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


def test_reservation_pins_detection_and_final_goal(repo):
    uid = "u1" + uuid.uuid4().hex[:6]
    sid = new_session(repo, uid, state="detecting", ready=True)
    rating_id = rate(repo, uid, sid)
    assert start_run(repo, uid, sid, "first", "sha-test", 45, clinician="S1") is StartOutcome.STARTED
    session = sessions_docs.get_session(repo, uid, sid)
    status = sessions_docs.get_status(repo, uid, sid)
    (run,) = run_docs.list_runs(repo, uid, sid)
    assert (session.state, session.first_run_id, session.clinician_speaker) == (
        "running", run.run_id, "S1",
    )
    assert (status.state, status.progress) == ("running", 45)
    assert (run.change_goal, run.clinician_speaker, run.rating_id) == ("g", "S1", rating_id)
    assert (run.n_runs, run.preset, run.code_version) == (1, "p1", "sha-test")
    assert run.stt == SttInfo(provider="x", model="m", language="en")
    assert units_used(repo, uid) == 0


@pytest.mark.parametrize("missing", ["transcript_ready", "rating_submitted", "change_goal"])
def test_reservation_cannot_start_without_required_inputs(repo, missing):
    uid = "u2" + uuid.uuid4().hex[:6]
    sid = new_session(repo, uid, state="detecting", ready=True)
    rate(repo, uid, sid)
    set_flags(repo, uid, sid, **{missing: None if missing == "change_goal" else False})
    assert start_run(repo, uid, sid, "run", "sha", 45, clinician="S1") is StartOutcome.NOT_READY
    assert run_docs.list_runs(repo, uid, sid) == []


# ---------------------------------------------------------------- transcript (HTTP)


async def test_transcript_read_owner_scoped_no_store_with_roles(env):
    c, h, repo, uid, _ = env
    sid = new_session(repo, uid, state="detecting", ready=True)
    r = await c.get(f"/v1/sessions/{sid}/transcript", headers=h)
    assert r.status_code == 200 and r.headers["cache-control"] == "private, no-store"
    j = r.json()
    assert j["language"] == "en" and j["duration_ms"] == 8000 and j["clinician_speaker"] is None
    assert len(j["turns"]) == 8 and all(t["role"] is None for t in j["turns"])
    assert set(j["turns"][0]) == {"id", "speaker", "role", "start_ms", "end_ms", "text"}
    set_flags(repo, uid, sid, clinician_speaker="S2")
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


def test_transcript_view_uses_portable_turn_model():
    from onolys_engine import Transcript, TranscriptTurn

    from onolys_api.routes.transcript import TranscriptView

    assert issubclass(TranscriptView, Transcript)
    assert TranscriptView.model_fields["turns"].annotation == list[TranscriptTurn]
