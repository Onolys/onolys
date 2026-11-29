"""Repository behavior against the isolated local Firestore emulator."""

import hashlib
import json
import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from google.api_core.exceptions import Aborted
from helpers.firestore import session_paths
from onolys_engine import Transcript, TranscriptTurn

from onolys_api.constants import MAX_INLINE_BYTES
from onolys_api.data import docs as data_docs
from onolys_api.data.local_blobs import LocalBlobStore
from onolys_api.data.models import (
    IdempotencyDoc,
    RatingDoc,
    RatingDraftDoc,
    RecordingDoc,
    ReportDoc,
    RunDoc,
    SessionDoc,
    SessionError,
    SessionStatusDoc,
    StepRecord,
    TranscriptDoc,
    transcript_sha256,
)
from onolys_api.data.store import ConflictError, NotFoundError, in_transaction
from onolys_api.sessions import deletion as sessions_deletion
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions import sweep as sessions_sweep
from onolys_api.usage import charge as usage_charge
from onolys_api.usage.limits import LimitDefaults


@pytest.fixture
def blobs(tmp_path):
    return LocalBlobStore(tmp_path / "blobs", bucket="test-bucket")


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


def new_ids():
    return f"u-{uuid.uuid4().hex[:10]}", f"s-{uuid.uuid4().hex[:10]}"


def mk_session(uid, title="t", created_at=None):
    now = created_at or datetime.now(UTC)
    return (
        SessionDoc(uid=uid, title=title, created_at=now, updated_at=now),
        SessionStatusDoc(uid=uid, updated_at=now),
    )


def seed(repo, uid=None, sid=None, **kw):
    uid, sid = uid or new_ids()[0], sid or new_ids()[1]
    s, st = mk_session(uid, **kw)
    data_docs.create_session(repo, uid, sid, s, st)
    return uid, sid


def transcript(n=3, text="hello"):
    return Transcript(
        turns=[TranscriptTurn(id=f"t{i}", speaker="A" if i % 2 else "B", text=text) for i in range(n)],
        language="en",
        duration_ms=1000,
    )


# ---- sessions + status ----


def test_session_roundtrip_and_status_created_with_session(repo):
    uid, sid = seed(repo, title="mine")
    s = data_docs.get_session(repo, uid, sid)
    assert s.id == sid and s.uid == uid and s.title == "mine" and s.state == "created"
    st = data_docs.get_status(repo, uid, sid)
    assert st.uid == uid and st.state == "created" and st.progress == 0


def test_create_session_twice_conflicts(repo):
    uid, sid = seed(repo)
    s, st = mk_session(uid)
    with pytest.raises(ConflictError):
        data_docs.create_session(repo, uid, sid, s, st)


def test_create_session_rejects_foreign_uid_in_doc(repo):
    uid, sid = new_ids()
    s, st = mk_session("someone-else")
    with pytest.raises(ValueError):
        data_docs.create_session(repo, uid, sid, s, st)


def test_update_session_mirrors_status_and_dotted_fields(repo):
    uid, sid = seed(repo)
    step = StepRecord(status="running", attempts=1).model_dump(mode="python")
    data_docs.update_session(repo,
        uid,
        sid,
        {"state": "validating", "steps.validate": step, "transcript_ready": True},
        status={"state": "validating", "progress": 10, "transcript_ready": True},
    )
    s = data_docs.get_session(repo, uid, sid)
    assert s.state == "validating" and s.transcript_ready is True
    assert s.steps["validate"].status == "running" and s.steps["validate"].attempts == 1
    assert s.updated_at is not None
    st = data_docs.get_status(repo, uid, sid)
    assert st.state == "validating" and st.progress == 10 and st.transcript_ready is True


def test_status_doc_holds_no_phi_fields(repo):
    uid, sid = seed(repo, title="secret title")
    keys = set(data_docs.get_status(repo, uid, sid).model_dump())
    assert keys == {
        "id",
        "uid",
        "state",
        "step",
        "progress",
        "error_code",
        "error_kind",
        "retries_left",
        "counted",
        "latest_report_version",
        "updated_at",
        "expire_at",
        "transcript_ready",
        "speaker_confirmed",
        "rating_submitted",
        "has_rating",
        "started_at",
        "stage_started_at",
        "waited_ms",
        "audio_s",
        "progress_next",
        "stage_expected_s",
    }


def test_list_sessions_newest_first_paged_and_uid_scoped(repo):
    uid, _ = new_ids()
    other_uid, _ = new_ids()
    base = datetime.now(UTC)
    sids = []
    for i in range(5):
        sid = f"s-{i}-{uuid.uuid4().hex[:6]}"
        seed(repo, uid=uid, sid=sid, title=f"t{i}", created_at=base + timedelta(seconds=i))
        sids.append(sid)
    seed(repo, uid=other_uid, title="other")
    p1 = data_docs.list_sessions(repo, uid, limit=2)
    assert [s.id for s in p1.items] == [sids[4], sids[3]]
    assert p1.next_cursor
    p2 = data_docs.list_sessions(repo, uid, limit=2, cursor=p1.next_cursor)
    assert [s.id for s in p2.items] == [sids[2], sids[1]]
    p3 = data_docs.list_sessions(repo, uid, limit=2, cursor=p2.next_cursor)
    assert [s.id for s in p3.items] == [sids[0]]
    assert p3.next_cursor is None
    assert all(s.uid == uid for s in p1.items + p2.items + p3.items)


def test_list_sessions_pages_stay_full_around_deleting_sessions(repo):
    """`deleting` sessions never shorten a page, and a cursor whose session was since
    deleted still resumes (the cursor carries created_at + id, not a lookup)."""
    uid, _ = new_ids()
    base = datetime.now(UTC)
    sids = []
    for i in range(6):
        sid = f"s-{i}-{uuid.uuid4().hex[:6]}"
        seed(repo, uid=uid, sid=sid, created_at=base + timedelta(seconds=i))
        sids.append(sid)
    for i in (5, 4, 2):
        data_docs.update_session(repo, uid, sids[i], {"state": "deleting"})
    p1 = data_docs.list_sessions(repo, uid, limit=2)
    assert [s.id for s in p1.items] == [sids[3], sids[1]] and p1.next_cursor
    data_docs.delete_session(repo, uid, sids[1])  # the cursor's own session disappears
    p2 = data_docs.list_sessions(repo, uid, limit=2, cursor=p1.next_cursor)
    assert [s.id for s in p2.items] == [sids[0]] and p2.next_cursor is None


def test_list_sessions_bad_cursor_is_not_found(repo):
    uid, _ = new_ids()
    with pytest.raises(NotFoundError):
        data_docs.list_sessions(repo, uid, limit=2, cursor="bm9wZQ")  # "nope"


# ---- children ----


def test_recordings_roundtrip(repo):
    uid, sid = seed(repo)
    data_docs.add_recording(repo,
        uid,
        sid,
        "r1",
        RecordingDoc(gcs_uri="gs://b/x", size=10, duration_ms=5, format="wav", sha256="ab"),
    )
    recs = data_docs.list_recordings(repo, uid, sid)
    assert [r.id for r in recs] == ["r1"] and recs[0].format == "wav"


def test_transcript_small_stays_inline(repo, blobs):
    uid, sid = seed(repo)
    data_docs.put_transcript(repo, uid, sid, "tr1", transcript())
    raw = data_docs.get_transcript(repo, uid, sid, "tr1", resolve=False)
    assert raw.pointer is None and raw.transcript is not None
    assert data_docs.get_transcript(repo, uid, sid, "tr1").transcript == transcript()
    assert blobs.list_keys("") == []


def test_transcript_over_500kb_goes_to_blob_with_pointer_roundtrip(repo, blobs):
    uid, sid = seed(repo)
    big = transcript(n=60, text="x" * 10_000)
    assert len(big.model_dump_json()) > MAX_INLINE_BYTES
    data_docs.put_transcript(repo, uid, sid, "tr1", big)
    raw = data_docs.get_transcript(repo, uid, sid, "tr1", resolve=False)
    assert raw.transcript is None and raw.pointer is not None
    assert raw.pointer.key == f"{uid}/{sid}/transcript.json"
    assert raw.pointer.uri == f"gs://test-bucket/{uid}/{sid}/transcript.json"
    assert raw.pointer.size_bytes > MAX_INLINE_BYTES
    assert blobs.exists(raw.pointer.key)
    assert data_docs.get_transcript(repo, uid, sid, "tr1").transcript == big


@pytest.mark.parametrize("large_body", [False, True])
@pytest.mark.parametrize(
    "transcript_language,session_language,effective",
    [("fr", "auto", "fr"), (None, "auto", "auto"), (None, "de", "de"), ("", "de", "de")],
)
def test_transcript_stored_inputs(
    repo, large_body, transcript_language, session_language, effective
):
    uid, sid = seed(repo)
    data_docs.update_session(repo, uid, sid, {"language": session_language})
    original = transcript(n=60, text="é" * 10_000) if large_body else transcript(text="échange")
    original.language = transcript_language
    data_docs.put_transcript(repo, uid, sid, "tr1", original)
    raw = data_docs.get_transcript(repo, uid, sid, "tr1", resolve=False)
    assert (raw.pointer is not None) == large_body
    canonical = json.dumps(
        original.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    assert raw.sha256 == hashlib.sha256(canonical).hexdigest()
    assert raw.language == effective
    resolved = data_docs.get_transcript(repo, uid, sid, "tr1")
    assert transcript_sha256(resolved.transcript) == raw.sha256
    data_docs.put_transcript(repo, uid, sid, "tr2", original.model_copy(deep=True))
    assert data_docs.get_transcript(repo, uid, sid, "tr2", resolve=False).sha256 == raw.sha256


def test_transcript_factory_hashes_content_and_resolves_language():
    original = transcript(text="échange")
    a = TranscriptDoc.build(original, None, "auto")
    b = TranscriptDoc.build(original.model_copy(deep=True), None, "de")
    assert a.sha256 == b.sha256 == transcript_sha256(original)
    assert a.language == b.language == "en"
    changed = original.model_copy(deep=True)
    changed.turns[0].text = "changed"
    assert transcript_sha256(changed) != a.sha256


def test_ratings_revisions_draft_and_latest(repo):
    uid, sid = seed(repo)
    assert data_docs.latest_rating(repo, uid, sid) is None
    assert data_docs.get_rating_draft(repo, uid, sid) is None
    t0 = datetime.now(UTC)
    data_docs.put_rating_revision(repo,
        uid, sid, "rt1", RatingDoc(card={"a": 1}, no_rating=False, created_at=t0)
    )
    data_docs.put_rating_revision(repo,
        uid,
        sid,
        "rt2",
        RatingDoc(card={"a": 2}, no_rating=False, created_at=t0 + timedelta(seconds=1)),
    )
    data_docs.put_rating_draft(repo, uid, sid, RatingDraftDoc(card={"d": 1}, updated_at=t0))
    data_docs.put_rating_draft(repo, uid, sid, RatingDraftDoc(card={"d": 2}, updated_at=t0))
    latest = data_docs.latest_rating(repo, uid, sid)
    assert latest.id == "rt2" and latest.card == {"a": 2}
    assert data_docs.get_rating(repo, uid, sid, "rt1").card == {"a": 1}
    assert data_docs.get_rating_draft(repo, uid, sid).card == {"d": 2}
    with pytest.raises(NotFoundError):
        data_docs.get_rating(repo, uid, sid, "draft")  # the draft doc is not a revision


def test_runs_create_update_list_and_lookup_by_id(repo):
    uid, sid = seed(repo)
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC)
    data_docs.create_run(repo,
        uid,
        sid,
        run_id,
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=uid,
            session_id=sid,
            run_id=run_id,
            n_runs=1,
            preset="p",
            started=now,
        ),
    )
    with pytest.raises(ConflictError):
        data_docs.create_run(repo,
            uid,
            sid,
            run_id,
            RunDoc(
                change_goal="",
                clinician_speaker="S1",
                language="en",
                transcript_sha256="test-hash",
                uid=uid,
                session_id=sid,
                run_id=run_id,
                started=now,
            ),
        )
    data_docs.update_run(repo, uid, sid, run_id, {"status": "done", "stage": "assemble"})
    r = data_docs.get_run(repo, uid, sid, run_id)
    assert r.status == "done" and r.stage == "assemble"
    assert [x.run_id for x in data_docs.list_runs(repo, uid, sid)] == [run_id]
    by_id = data_docs.get_run_by_id(repo, uid, run_id)
    assert by_id.session_id == sid
    with pytest.raises(NotFoundError):
        data_docs.get_run_by_id(repo, new_ids()[0], run_id)


def test_reports_small_inline_big_pointer_and_by_version(repo, blobs):
    uid, sid = seed(repo)
    now = datetime.now(UTC)
    small = ReportDoc(version=1, run_id="r1", report={"k": "v"}, created_at=now)
    data_docs.put_report(repo, uid, sid, "rp1", small)
    big_payload = {"blob": "y" * (MAX_INLINE_BYTES + 10)}
    data_docs.put_report(repo,
        uid,
        sid,
        "rp2",
        ReportDoc(
            version=2,
            run_id="r2",
            report=big_payload,
            created_at=now + timedelta(seconds=1),
        ),
    )
    raw2 = data_docs.get_report(repo, uid, sid, "rp2", resolve=False)
    assert raw2.report is None and raw2.pointer.key == f"{uid}/{sid}/reports/rp2.json"
    assert data_docs.get_report(repo, uid, sid, "rp2").report == big_payload
    assert data_docs.get_report(repo, uid, sid, "rp1", resolve=False).pointer is None
    assert [r.version for r in data_docs.list_reports(repo, uid, sid)] == [1, 2]
    assert data_docs.get_report_by_version(repo, uid, sid, 2).id == "rp2"
    with pytest.raises(NotFoundError):
        data_docs.get_report_by_version(repo, uid, sid, 3)


def test_delete_session_removes_doc_status_and_every_subcollection(repo):
    uid, sid = seed(repo)
    now = datetime.now(UTC)
    data_docs.add_recording(repo, uid, sid, "r1", RecordingDoc(gcs_uri="gs://b/x"))
    data_docs.put_transcript(repo, uid, sid, "tr1", transcript())
    data_docs.put_rating_revision(repo, uid, sid, "rt1", RatingDoc(card={}, created_at=now))
    data_docs.put_rating_draft(repo, uid, sid, RatingDraftDoc(card={}, updated_at=now))
    data_docs.create_run(repo,
        uid,
        sid,
        "run1",
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=uid,
            session_id=sid,
            run_id="run1",
            started=now,
        ),
    )
    data_docs.put_report(repo, uid, sid, "rp1", ReportDoc(version=1, run_id="run1", report={}, created_at=now))
    assert data_docs.delete_session(repo, uid, sid) is True
    with pytest.raises(NotFoundError):
        data_docs.get_session(repo, uid, sid)
    with pytest.raises(NotFoundError):
        data_docs.get_status(repo, uid, sid)
    assert session_paths(repo, sid) == []
    assert data_docs.delete_session(repo, uid, sid) is False  # idempotent for retried cleanup


# ---- no orphan docs after a delete (privacy: a late write must not resurrect a session) ----


def _child_writes(repo, uid, sid):
    """Every create-style child write, as (name, callable)."""
    now = datetime.now(UTC)
    return {
        "recording": lambda: data_docs.add_recording(repo, uid, sid, "r1", RecordingDoc(gcs_uri="gs://b/x")),
        "transcript": lambda: data_docs.put_transcript(repo, uid, sid, "tr1", transcript()),
        "rating": lambda: data_docs.put_rating_revision(repo, uid, sid, "rt1", RatingDoc(card={}, created_at=now)),
        "draft": lambda: data_docs.put_rating_draft(repo, uid, sid, RatingDraftDoc(card={}, updated_at=now)),
        "run": lambda: data_docs.create_run(repo, uid, sid, "run1", RunDoc(change_goal="", clinician_speaker="S1", language="en", transcript_sha256="test-hash", uid=uid, session_id=sid, run_id="run1")),
        "report": lambda: data_docs.put_report(repo, uid, sid, "rp1", ReportDoc(version=1, run_id="run1", report={}, created_at=now)),
    }  # fmt: skip


CHILD_WRITES = ["recording", "transcript", "rating", "draft", "run", "report"]


@pytest.mark.parametrize("name", CHILD_WRITES)
def test_child_write_on_deleted_session_leaves_no_orphan(repo, name):
    uid, sid = seed(repo)
    writes = _child_writes(repo, uid, sid)
    data_docs.delete_session(repo, uid, sid)
    with pytest.raises(NotFoundError):
        writes[name]()
    assert session_paths(repo, sid) == []


@pytest.mark.parametrize("name", CHILD_WRITES)
def test_child_write_on_deleting_session_is_refused(repo, name):
    uid, sid = seed(repo)
    data_docs.update_session(repo, uid, sid, {"state": "deleting"}, status={"state": "deleting"})
    with pytest.raises(NotFoundError):
        _child_writes(repo, uid, sid)[name]()
    assert sorted(session_paths(repo, sid)) == sorted([f"sessions/{sid}", f"session_status/{sid}"])


class DeleteOnPut(LocalBlobStore):
    """Runs `hook` on the next blob write: the DELETE lands between a repo call's start and
    its Firestore write (the big-payload path writes the blob first)."""

    hook = None

    def put_bytes(self, key, data, content_type="application/octet-stream"):
        hook, self.hook = self.hook, None
        super().put_bytes(key, data, content_type)
        if hook:
            hook()


@pytest.mark.parametrize("kind", ["report", "transcript"])
def test_delete_racing_a_big_write_leaves_no_doc_and_no_blob(db_factory, tmp_path, kind):
    blobs = DeleteOnPut(tmp_path / "race", bucket="test-bucket")
    repo = db_factory(blobs)
    uid, sid = seed(repo)
    big = {"x": "y" * (MAX_INLINE_BYTES + 10)}
    from onolys_api.sessions.deletion import delete_session_data

    blobs.hook = lambda: delete_session_data(repo, blobs, uid, sid)
    with pytest.raises(NotFoundError):
        if kind == "report":
            data_docs.put_report(repo, uid, sid, "rp1", ReportDoc(version=1, run_id="r", report=big))
        else:
            data_docs.put_transcript(repo, uid, sid, "tr1", transcript(text="z" * (MAX_INLINE_BYTES + 10)))
    assert session_paths(repo, sid) == []
    assert [k for k in blobs.list_keys("") if f"{sid}/" in k] == []


def test_update_run_on_deleted_session_is_not_found_and_creates_nothing(repo):
    uid, sid = seed(repo)
    data_docs.create_run(repo,
        uid,
        sid,
        "run1",
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=uid,
            session_id=sid,
            run_id="run1",
        ),
    )
    data_docs.delete_session(repo, uid, sid)
    with pytest.raises(NotFoundError):
        data_docs.update_run(repo, uid, sid, "run1", {"released": True})
    assert session_paths(repo, sid) == []


# ---- users / api keys / usage / idempotency ----


def test_users_ensure_is_idempotent(repo):
    uid, _ = new_ids()
    assert data_docs.get_user(repo, uid) is None
    u1 = data_docs.ensure_user(repo, uid)
    u2 = data_docs.ensure_user(repo, uid)
    assert u1.created_at == u2.created_at and u1.expiry_days is None


def test_usage_increments_atomically_per_uid_date(repo):
    uid, _ = new_ids()
    assert data_docs.get_usage(repo, uid, "2026-11-20").runs == 0
    data_docs.add_usage(repo, uid, "2026-11-20", runs=1)
    u = data_docs.add_usage(repo, uid, "2026-11-20", runs=2, tokens=50)
    assert u.runs == 3 and u.tokens == 50
    assert data_docs.get_usage(repo, uid, "2026-11-21").runs == 0


def test_idempotency_set_if_absent(repo):
    uid, _ = new_ids()
    now = datetime.now(UTC)
    doc = IdempotencyDoc(body_hash="b", response={"id": "s1"}, created_at=now)
    assert data_docs.get_idempotency(repo, uid, "k1") is None
    assert data_docs.put_idempotency(repo, uid, "k1", doc) is True
    assert data_docs.put_idempotency(repo, uid, "k1", doc.model_copy(update={"body_hash": "z"})) is False
    got = data_docs.get_idempotency(repo, uid, "k1")
    assert got.body_hash == "b" and got.response == {"id": "s1"}
    assert data_docs.get_idempotency(repo, new_ids()[0], "k1") is None


# ---- two-user isolation: every id-addressed call returns not-found for another uid ----


def test_two_user_cross_uid_reads_and_writes_are_not_found(repo):
    a, sid = seed(repo, title="A's")
    b, _ = new_ids()
    now = datetime.now(UTC)
    data_docs.add_recording(repo, a, sid, "r1", RecordingDoc(gcs_uri="gs://b/x"))
    data_docs.put_transcript(repo, a, sid, "tr1", transcript())
    data_docs.put_rating_revision(repo, a, sid, "rt1", RatingDoc(card={}, created_at=now))
    data_docs.put_rating_draft(repo, a, sid, RatingDraftDoc(card={}, updated_at=now))
    data_docs.create_run(repo,
        a,
        sid,
        "run1",
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=a,
            session_id=sid,
            run_id="run1",
            started=now,
        ),
    )
    data_docs.put_report(repo, a, sid, "rp1", ReportDoc(version=1, run_id="run1", report={}, created_at=now))

    calls = {
        "get_session": lambda: data_docs.get_session(repo, b, sid),
        "get_status": lambda: data_docs.get_status(repo, b, sid),
        "update_session": lambda: data_docs.update_session(repo, b, sid, {"title": "pwn"}, status={}),
        "list_recordings": lambda: data_docs.list_recordings(repo, b, sid),
        "add_recording": lambda: data_docs.add_recording(repo, b, sid, "r9", RecordingDoc(gcs_uri="g")),
        "get_transcript": lambda: data_docs.get_transcript(repo, b, sid, "tr1"),
        "put_transcript": lambda: data_docs.put_transcript(repo, b, sid, "tr9", transcript()),
        "get_rating": lambda: data_docs.get_rating(repo, b, sid, "rt1"),
        "latest_rating": lambda: data_docs.latest_rating(repo, b, sid),
        "get_rating_draft": lambda: data_docs.get_rating_draft(repo, b, sid),
        "put_rating_draft": lambda: data_docs.put_rating_draft(repo,
            b, sid, RatingDraftDoc(card={}, updated_at=now)
        ),
        "put_rating_revision": lambda: data_docs.put_rating_revision(repo,
            b, sid, "rt9", RatingDoc(card={}, created_at=now)
        ),
        "get_run": lambda: data_docs.get_run(repo, b, sid, "run1"),
        "update_run": lambda: data_docs.update_run(repo, b, sid, "run1", {"status": "failed"}),
        "list_runs": lambda: data_docs.list_runs(repo, b, sid),
        "get_run_by_id": lambda: data_docs.get_run_by_id(repo, b, "run1"),
        "get_report": lambda: data_docs.get_report(repo, b, sid, "rp1"),
        "get_report_by_version": lambda: data_docs.get_report_by_version(repo, b, sid, 1),
        "list_reports": lambda: data_docs.list_reports(repo, b, sid),
        "delete_session": lambda: data_docs.delete_session(repo, b, sid),
    }
    for call in calls.values():
        with pytest.raises(NotFoundError):
            call()
        # and NotFoundError is a 404 ApiError (never 403)
    try:
        data_docs.get_session(repo, b, sid)
    except NotFoundError as e:
        assert e.status == 404 and e.details[0]["code"] == "not_found"

    assert data_docs.list_sessions(repo, b).items == []
    # owner still intact after the failed attacks
    assert data_docs.get_session(repo, a, sid).title == "A's"
    assert data_docs.get_rating_draft(repo, a, sid) is not None
    assert data_docs.get_run(repo, a, sid, "run1").status == "pending"


def test_missing_session_and_foreign_session_look_identical(repo):
    a, sid = seed(repo)
    b, missing = new_ids()
    with pytest.raises(NotFoundError) as e1:
        data_docs.get_session(repo, b, sid)
    with pytest.raises(NotFoundError) as e2:
        data_docs.get_session(repo, b, missing)
    assert (e1.value.status, e1.value.message, e1.value.details) == (
        e2.value.status,
        e2.value.message,
        e2.value.details,
    )


def test_session_update_without_status_keeps_status_unchanged(tmp_path, *, db_factory):
    repo = db_factory(LocalBlobStore(tmp_path))
    uid, sid = seed(repo)
    data_docs.update_session(repo,
        uid, sid, {"state": "uploading"}, status={"state": "uploading", "progress": 5}
    )
    before = repo.client.document(f"session_status/{sid}").get()
    data_docs.update_session(repo, uid, sid, {"title": "x"})
    after = repo.client.document(f"session_status/{sid}").get()
    assert after.update_time == before.update_time
    assert (after.to_dict()["state"], after.to_dict()["progress"]) == ("uploading", 5)
    assert data_docs.get_session(repo, uid, sid).title == "x"


def test_idempotency_delete_is_scoped_and_repeatable(repo):
    uid, _ = new_ids()
    other, _ = new_ids()
    doc = IdempotencyDoc(body_hash="b", response={"id": "s1"}, created_at=datetime.now(UTC))
    data_docs.put_idempotency(repo, uid, "k1", doc)
    data_docs.delete_idempotency(repo, other, "k1")  # another uid's key: untouched
    assert data_docs.get_idempotency(repo, uid, "k1") is not None
    data_docs.delete_idempotency(repo, uid, "k1")
    data_docs.delete_idempotency(repo, uid, "k1")  # repeatable
    assert data_docs.get_idempotency(repo, uid, "k1") is None
    assert data_docs.put_idempotency(repo, uid, "k1", doc) is True


# ---- stale-session failing (lazy check on read) ----

T_OLD = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def seed_state(repo, state, updated_at, step="transcribe"):
    uid, sid = new_ids()
    s = SessionDoc(
        uid=uid, state=state, step=step, created_at=updated_at, updated_at=updated_at,
        steps={step: StepRecord(status="pending")},
    )  # fmt: skip
    st = SessionStatusDoc(uid=uid, state=state, step=step, progress=20, updated_at=updated_at)
    data_docs.create_session(repo, uid, sid, s, st)
    return uid, sid


def test_fail_stale_session_marks_failed_and_mirrors_status(repo):
    cutoff = T_OLD + timedelta(minutes=30)
    uid, sid = seed_state(repo, "transcribing", T_OLD)
    err = SessionError(code="transcription_failed", step="transcribe")
    assert sessions_sweep.fail_stale_session(repo, uid, sid, "transcribing", cutoff, err) is True
    s, st = data_docs.get_session(repo, uid, sid), data_docs.get_status(repo, uid, sid)
    assert (s.state, s.error.code, s.error.step) == ("failed", "transcription_failed", "transcribe")
    assert s.steps["transcribe"].status == "failed"
    assert s.steps["transcribe"].error == "transcription_failed"
    assert s.steps["transcribe"].ended is not None
    assert (st.state, st.error_code, st.progress) == ("failed", "transcription_failed", 20)
    # idempotent: the second call finds it failed
    assert sessions_sweep.fail_stale_session(repo, uid, sid, "transcribing", cutoff, err) is False


def test_fail_stale_session_to_upload_incomplete_has_no_error(repo):
    uid, sid = seed_state(repo, "uploading", T_OLD, step="upload")
    cutoff = T_OLD + timedelta(minutes=30)
    assert sessions_sweep.fail_stale_session(repo, uid, sid, "uploading", cutoff, None, to="upload_incomplete")
    s, st = data_docs.get_session(repo, uid, sid), data_docs.get_status(repo, uid, sid)
    assert (s.state, s.error, st.state, st.error_code) == ("upload_incomplete", None,
                                                          "upload_incomplete", None)  # fmt: skip


def test_fail_stale_session_skips_fresh_moved_on_and_foreign(repo):
    cutoff = T_OLD + timedelta(minutes=30)
    err = SessionError(code="transcription_failed", step="transcribe")
    fresh = seed_state(repo, "transcribing", cutoff + timedelta(seconds=1))
    assert sessions_sweep.fail_stale_session(repo, *fresh, "transcribing", cutoff, err) is False
    assert data_docs.get_session(repo, *fresh).state == "transcribing"
    done = seed_state(repo, "awaiting_input", T_OLD)  # a poll finished it meanwhile
    assert sessions_sweep.fail_stale_session(repo, *done, "transcribing", cutoff, err) is False
    assert data_docs.get_session(repo, *done).state == "awaiting_input"
    uid, sid = seed_state(repo, "transcribing", T_OLD)
    with pytest.raises(NotFoundError):
        sessions_sweep.fail_stale_session(repo, "someone-else", sid, "transcribing", cutoff, err)
    assert data_docs.get_session(repo, uid, sid).state == "transcribing"


@pytest.mark.parametrize(
    "exc",
    [
        Aborted("409 Transaction lock timeout."),
    ],
)
def test_cap_txns_survive_contention(repo, monkeypatch, exc):
    """reserve_usage/release_usage use the shared retry for a raw Aborted."""
    u, day = f"u-{uuid.uuid4().hex[:8]}", "2026-11-20"
    real, calls = repo.client.transaction, []

    def flaky(*a, **kw):
        calls.append(1)
        if len(calls) <= 2:
            raise exc
        return real(*a, **kw)

    monkeypatch.setattr(repo.client, "transaction", flaky)
    assert usage_charge.reserve_usage(repo, u, "eval", day, LimitDefaults(5, 5), 2) == "ok"
    assert len(calls) == 3
    calls.clear()
    usage_charge.release_usage(repo, u, "eval", day, refund=True)
    assert len(calls) == 3


# ---- reserve_usage / release_usage / get_usage_doc ----


def _reserve_in_parallel(repo, u, kinds, defaults, max_active=1000):
    from concurrent.futures import ThreadPoolExecutor

    barrier = threading.Barrier(len(kinds))

    def reserve(kind):
        barrier.wait(timeout=30)
        return usage_charge.reserve_usage(repo, u, kind, "2026-11-20", defaults, max_active)

    with ThreadPoolExecutor(len(kinds)) as ex:
        return list(ex.map(reserve, kinds))


@pytest.mark.parametrize("kind", ["eval", "interview"])
def test_parallel_reserve_day_cap_3_per_kind(repo, kind):
    u = f"u-{uuid.uuid4().hex[:8]}"
    defaults = LimitDefaults(3, 3)
    for _ in range(2):
        assert usage_charge.reserve_usage(repo, u, kind, "2026-11-20", defaults, 1000) == "ok"
    outs = _reserve_in_parallel(repo, u, [kind] * 2, defaults)
    assert outs.count("ok") == 1 and outs.count("day_cap") == 1
    day = data_docs.get_usage_doc(repo, u, "2026-11-20")
    assert day.runs + day.interviews == 3


def test_parallel_reserve_mixed_kinds(repo):
    u = f"u-{uuid.uuid4().hex[:8]}"
    outs = _reserve_in_parallel(repo, u, ["eval", "interview"] * 2, LimitDefaults(1, 1))
    assert outs.count("ok") == 2 and outs.count("day_cap") == 2
    day = data_docs.get_usage_doc(repo, u, "2026-11-20")
    assert (day.runs, day.interviews) == (1, 1)
    assert data_docs.get_user(repo, u).active_runs == 1


def test_reserve_usage_refusal_writes_nothing_and_release_floors_at_zero(repo):
    u, day = f"u-{uuid.uuid4().hex[:8]}", "2026-11-20"
    d = LimitDefaults(1, 1)
    assert usage_charge.reserve_usage(repo, u, "eval", day, d, 5) == "ok"
    assert usage_charge.reserve_usage(repo, u, "eval", day, d, 5) == "day_cap"
    assert data_docs.get_usage_doc(repo, u, day).runs == 1
    usage_charge.release_usage(repo, u, "eval", day, refund=True)
    usage_charge.release_usage(repo, u, "eval", day, refund=True)
    assert data_docs.get_usage_doc(repo, u, day).runs == 0
    assert data_docs.get_user(repo, u).active_runs == 0


# ---- repo hardening ----


def test_confirm_speaker_write_once_and_idempotent(repo):
    uid, sid = seed(repo)
    allowed = ("awaiting_input",)
    assert sessions_lifecycle.confirm_speaker(repo, uid, sid, "A", allowed) == "conflict"
    data_docs.update_session(repo, uid, sid, {"state": "awaiting_input"})
    assert sessions_lifecycle.confirm_speaker(repo, uid, sid, "A", allowed) == "written"
    assert data_docs.get_status(repo, uid, sid).speaker_confirmed
    for state in ("awaiting_input", "running", "report_ready"):
        data_docs.update_session(repo, uid, sid, {"state": state})
        before, status = data_docs.get_session(repo, uid, sid), data_docs.get_status(repo, uid, sid)
        assert sessions_lifecycle.confirm_speaker(repo, uid, sid, "A", allowed) == "same"
        assert sessions_lifecycle.confirm_speaker(repo, uid, sid, "B", allowed) == "conflict"
        assert data_docs.get_session(repo, uid, sid) == before
        assert data_docs.get_status(repo, uid, sid) == status


@pytest.mark.parametrize("state", ["failed", "cancelled", "deleting"])
@pytest.mark.parametrize("confirmed", [False, True])
def test_confirm_speaker_terminal_states_precede_idempotency(repo, state, confirmed):
    uid, sid = seed(repo)
    data_docs.update_session(repo,
        uid,
        sid,
        {
            "state": state,
            "speaker_confirmed": confirmed,
            "clinician_speaker": "A",
        },
    )
    before = data_docs.get_session(repo, uid, sid)
    for speaker in ("A", "B"):
        assert sessions_lifecycle.confirm_speaker(repo, uid, sid, speaker, ("awaiting_input",)) == "conflict"
    assert data_docs.get_session(repo, uid, sid) == before


def test_txn_does_not_retry_unrelated_value_error(repo):
    """Only contention is retried; a real ValueError from txn_fn surfaces at once."""
    calls = []

    def boom(txn):
        calls.append(1)
        raise ValueError("bad input")

    with pytest.raises(ValueError, match="bad input"):
        in_transaction(repo.client, boom)
    assert len(calls) == 1


# ---- discard_failed_upload ----


def test_discard_failed_upload_leaves_only_a_data_free_stub(repo):
    uid, sid = seed(repo)
    now = datetime.now(UTC)
    data_docs.add_recording(repo, uid, sid, "original", RecordingDoc(gcs_uri="gs://b/x"))
    data_docs.create_run(repo,
        uid,
        sid,
        "run1",
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=uid,
            session_id=sid,
            run_id="run1",
            started=now,
        ),
    )
    sessions_deletion.discard_failed_upload(repo, uid, sid, "audio_too_long")
    with pytest.raises(NotFoundError):
        data_docs.get_session(repo, uid, sid)
    st = data_docs.get_status(repo, uid, sid)
    assert (st.state, st.error_code) == ("upload_failed", "audio_too_long")
    assert abs((st.expire_at - st.updated_at) - timedelta(days=7)) < timedelta(seconds=5)
    assert all("session_status" in p for p in session_paths(repo, sid))
    page = data_docs.list_sessions(repo, uid)
    assert sid not in [s.id for s in page.items]
    with pytest.raises(NotFoundError):  # a second discard has no session to act on
        sessions_deletion.discard_failed_upload(repo, uid, sid, "audio_too_long")


def test_discard_failed_upload_refuses_a_cancelled_session(repo):
    """Cancel deletes nothing; a late file-check discard must not wipe it."""
    from onolys_api.data.store import ConflictError
    from onolys_api.usage import limits as caps
    from onolys_api.usage.limits import LimitDefaults

    uid, sid = seed(repo)
    data_docs.add_recording(repo, uid, sid, "original", RecordingDoc(gcs_uri="gs://b/x"))
    sessions_lifecycle.cancel_session(repo, uid, sid, caps.utc_date(), LimitDefaults(eval_day=10, interview_day=5))
    with pytest.raises(ConflictError):
        sessions_deletion.discard_failed_upload(repo, uid, sid, "audio_unreadable")
    assert data_docs.get_session(repo, uid, sid).state == "cancelled"
    assert data_docs.get_status(repo, uid, sid).state == "cancelled"  # no upload_failed stub
    assert len(data_docs.list_recordings(repo, uid, sid)) == 1


def test_discard_failed_upload_refuses_a_foreign_session(repo):
    uid, sid = seed(repo)
    with pytest.raises(NotFoundError):
        sessions_deletion.discard_failed_upload(repo, "someone-else", sid, "audio_unreadable")
    assert data_docs.get_session(repo, uid, sid)


@pytest.mark.parametrize("name", CHILD_WRITES)
def test_child_write_rechecks_parent_owner_inside_transaction(repo, monkeypatch, name):
    uid, sid = seed(repo)
    write = _child_writes(repo, uid, sid)[name]
    from onolys_api.data import docs

    create_child = docs._create_child

    def change_owner_before_transaction(*args, **kwargs):
        repo.client.document(f"sessions/{sid}").update({"uid": "other-owner"})
        return create_child(*args, **kwargs)

    monkeypatch.setattr(docs, "_create_child", change_owner_before_transaction)
    with pytest.raises(NotFoundError):
        write()
    assert sorted(session_paths(repo, sid)) == [f"session_status/{sid}", f"sessions/{sid}"]
