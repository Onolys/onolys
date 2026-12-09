"""Document lifecycle."""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from helpers import document_builders
from helpers.document_builders import (
    CHILD_WRITES,
    DeleteOnPut,
    _child_writes,
    create_running_run,
    mk_session,
    new_ids,
    publish_fixture_report,
    seed,
    transcript,
)
from helpers.firestore import session_paths

from onolys_api.external.cloud_tasks.queue import InProcessQueue
from onolys_api.external.firestore.store import ConflictError, NotFoundError
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.rating import docs as rating_docs
from onolys_api.rating.cards import read_rating, save_rating
from onolys_api.rating.docs import RatingDraftDoc
from onolys_api.reports import docs as report_docs
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle
from onolys_api.sessions.models import (
    IdempotencyDoc,
    RecordingDoc,
    StepRecord,
    TranscriptDoc,
    transcript_sha256,
)
from onolys_api.tasks import runner as tasks_runner
from onolys_api.tasks.handlers import task_name
from onolys_api.utils import paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import MAX_INLINE_BYTES

blobs = document_builders.blobs

repo = document_builders.repo


def test_session_roundtrip_and_status_created_with_session(repo):
    uid, sid = seed(repo, title="mine")
    s = sessions_docs.get_session(repo, uid, sid)
    assert s.id == sid and s.uid == uid and s.title == "mine" and s.state == "created"
    st = sessions_docs.get_status(repo, uid, sid)
    assert st.uid == uid and st.state == "created" and st.progress == 0


def test_create_session_twice_conflicts(repo):
    uid, sid = seed(repo)
    s, st = mk_session(uid)
    with pytest.raises(ConflictError):
        sessions_docs.create_session(repo, uid, sid, s, st)


def test_create_session_rejects_foreign_uid_in_doc(repo):
    uid, sid = new_ids()
    s, st = mk_session("someone-else")
    with pytest.raises(ValueError):
        sessions_docs.create_session(repo, uid, sid, s, st)


def test_update_session_mirrors_status_and_dotted_fields(repo):
    uid, sid = seed(repo)
    step = StepRecord(status="running", attempts=1).model_dump(mode="python")
    sessions_docs.update_session(repo,
        uid,
        sid,
        {"state": "validating", "steps.validate": step, "transcript_ready": True},
        status={"state": "validating", "progress": 10, "transcript_ready": True},
    )
    s = sessions_docs.get_session(repo, uid, sid)
    assert s.state == "validating" and s.transcript_ready is True
    assert s.steps["validate"].status == "running" and s.steps["validate"].attempts == 1
    assert s.updated_at is not None
    st = sessions_docs.get_status(repo, uid, sid)
    assert st.state == "validating" and st.progress == 10 and st.transcript_ready is True


def test_status_doc_holds_no_phi_fields(repo):
    uid, sid = seed(repo, title="secret title")
    keys = set(sessions_docs.get_status(repo, uid, sid).model_dump())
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
    p1 = sessions_docs.list_sessions(repo, uid, limit=2)
    assert [s.id for s in p1.items] == [sids[4], sids[3]]
    assert p1.next_cursor
    p2 = sessions_docs.list_sessions(repo, uid, limit=2, cursor=p1.next_cursor)
    assert [s.id for s in p2.items] == [sids[2], sids[1]]
    p3 = sessions_docs.list_sessions(repo, uid, limit=2, cursor=p2.next_cursor)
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
        sessions_docs.update_session(repo, uid, sids[i], {"state": "deleting"})
    p1 = sessions_docs.list_sessions(repo, uid, limit=2)
    assert [s.id for s in p1.items] == [sids[3], sids[1]] and p1.next_cursor
    sessions_docs.delete_session(repo, uid, sids[1])  # the cursor's own session disappears
    p2 = sessions_docs.list_sessions(repo, uid, limit=2, cursor=p1.next_cursor)
    assert [s.id for s in p2.items] == [sids[0]] and p2.next_cursor is None


def test_list_sessions_bad_cursor_is_not_found(repo):
    uid, _ = new_ids()
    with pytest.raises(NotFoundError):
        sessions_docs.list_sessions(repo, uid, limit=2, cursor="bm9wZQ")  # "nope"


def test_recordings_roundtrip(repo):
    uid, sid = seed(repo)
    sessions_docs.add_recording(repo,
        uid,
        sid,
        "r1",
        RecordingDoc(gcs_uri="gs://b/x", size=10, duration_ms=5, format="wav", sha256="ab"),
    )
    recs = sessions_docs.list_recordings(repo, uid, sid)
    assert [r.id for r in recs] == ["r1"] and recs[0].format == "wav"


def test_transcript_small_stays_inline(repo, blobs):
    uid, sid = seed(repo)
    sessions_docs.put_transcript(repo, uid, sid, "tr1", transcript())
    raw = sessions_docs.get_transcript(repo, uid, sid, "tr1", resolve=False)
    assert raw.pointer is None and raw.transcript is not None
    assert sessions_docs.get_transcript(repo, uid, sid, "tr1").transcript == transcript()
    assert blobs.list_keys("") == []


def test_transcript_over_500kb_goes_to_blob_with_pointer_roundtrip(repo, blobs):
    uid, sid = seed(repo)
    big = transcript(n=60, text="x" * 10_000)
    assert len(big.model_dump_json()) > MAX_INLINE_BYTES
    sessions_docs.put_transcript(repo, uid, sid, "tr1", big)
    raw = sessions_docs.get_transcript(repo, uid, sid, "tr1", resolve=False)
    assert raw.transcript is None and raw.pointer is not None
    assert raw.pointer.key == f"{uid}/{sid}/transcript.json"
    assert raw.pointer.uri == f"gs://test-bucket/{uid}/{sid}/transcript.json"
    assert raw.pointer.size_bytes > MAX_INLINE_BYTES
    assert blobs.exists(raw.pointer.key)
    assert sessions_docs.get_transcript(repo, uid, sid, "tr1").transcript == big


@pytest.mark.parametrize("large_body", [False, True])
@pytest.mark.parametrize(
    "transcript_language,session_language,effective",
    [("fr", "auto", "fr"), (None, "auto", "auto"), (None, "de", "de"), ("", "de", "de")],
)
def test_transcript_stored_inputs(
    repo, large_body, transcript_language, session_language, effective
):
    uid, sid = seed(repo)
    sessions_docs.update_session(repo, uid, sid, {"language": session_language})
    original = transcript(n=60, text="é" * 10_000) if large_body else transcript(text="échange")
    original.language = transcript_language
    sessions_docs.put_transcript(repo, uid, sid, "tr1", original)
    raw = sessions_docs.get_transcript(repo, uid, sid, "tr1", resolve=False)
    assert (raw.pointer is not None) == large_body
    canonical = json.dumps(
        original.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    assert raw.sha256 == hashlib.sha256(canonical).hexdigest()
    assert raw.language == effective
    resolved = sessions_docs.get_transcript(repo, uid, sid, "tr1")
    assert transcript_sha256(resolved.transcript) == raw.sha256
    sessions_docs.put_transcript(repo, uid, sid, "tr2", original.model_copy(deep=True))
    assert sessions_docs.get_transcript(repo, uid, sid, "tr2", resolve=False).sha256 == raw.sha256


def test_transcript_factory_hashes_content_and_resolves_language():
    original = transcript(text="échange")
    a = TranscriptDoc.build(original, None, "auto")
    b = TranscriptDoc.build(original.model_copy(deep=True), None, "de")
    assert a.sha256 == b.sha256 == transcript_sha256(original)
    assert a.language == b.language == "en"
    changed = original.model_copy(deep=True)
    changed.turns[0].text = "changed"
    assert transcript_sha256(changed) != a.sha256


def test_read_rating_returns_final_and_latest_draft(repo):
    uid, sid = seed(repo)
    settings = Settings(env="test")
    assert read_rating(repo, uid, sid) == (None, None)

    save_rating(repo, InProcessQueue(task_name_fn=task_name), settings, uid, sid, {"notes": "early"}, final=False)
    saved = save_rating(repo, InProcessQueue(task_name_fn=task_name), settings, uid, sid, {"change_goal": "g"}, final=True)
    final, draft = read_rating(repo, uid, sid)
    assert final.id == saved["rating_id"] and final.card == {"change_goal": "g"}
    assert draft is None

    save_rating(repo, InProcessQueue(task_name_fn=task_name), settings, uid, sid, {"notes": "later"}, final=False)
    save_rating(repo, InProcessQueue(task_name_fn=task_name), settings, uid, sid, {"notes": "latest"}, final=False)
    final, draft = read_rating(repo, uid, sid)
    assert final.id == saved["rating_id"] and draft.card == {"notes": "latest"}


def test_runs_create_update_list_and_lookup_by_id(repo):
    uid, sid = seed(repo)
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC)
    run_docs.create_run(repo,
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
        run_docs.create_run(repo,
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
    run_docs.update_run(repo, uid, sid, run_id, {"status": "done", "stage": "assemble"})
    r = run_docs.get_run(repo, uid, sid, run_id)
    assert r.status == "done" and r.stage == "assemble"
    assert [x.run_id for x in run_docs.list_runs(repo, uid, sid)] == [run_id]
    by_id = run_docs.get_run_by_id(repo, uid, run_id)
    assert by_id.session_id == sid
    with pytest.raises(NotFoundError):
        run_docs.get_run_by_id(repo, new_ids()[0], run_id)


def test_reports_small_inline_big_pointer_and_by_version(repo, blobs):
    uid, sid = seed(repo)
    create_running_run(repo, uid, sid, "r1")
    small = publish_fixture_report(repo, uid, sid, "r1", {"k": "v"})
    create_running_run(repo, uid, sid, "r2")
    big_payload = {"blob": "y" * (MAX_INLINE_BYTES + 10)}
    big = publish_fixture_report(repo, uid, sid, "r2", big_payload)
    assert (small.id, small.version, big.id, big.version) == ("r1", 1, "r2", 2)
    raw2 = report_docs.get_report(repo, uid, sid, "r2", resolve=False)
    assert raw2.report is None and raw2.pointer.key.startswith(f"{uid}/{sid}/reports/r2-")
    assert blobs.list_keys("") == [raw2.pointer.key]
    assert report_docs.get_report(repo, uid, sid, "r2").report == big_payload
    assert report_docs.get_report(repo, uid, sid, "r1", resolve=False).pointer is None
    assert [r.version for r in report_docs.list_reports(repo, uid, sid)] == [1, 2]
    assert report_docs.get_report_by_version(repo, uid, sid, 2).id == "r2"
    with pytest.raises(NotFoundError):
        report_docs.get_report_by_version(repo, uid, sid, 3)


def test_delete_session_removes_doc_status_and_every_subcollection(repo):
    uid, sid = seed(repo)
    sessions_docs.add_recording(repo, uid, sid, "r1", RecordingDoc(gcs_uri="gs://b/x"))
    sessions_docs.put_transcript(repo, uid, sid, "tr1", transcript())
    settings = Settings(env="test")
    save_rating(repo, InProcessQueue(task_name_fn=task_name), settings, uid, sid, {"change_goal": "g"}, final=True)
    save_rating(repo, InProcessQueue(task_name_fn=task_name), settings, uid, sid, {"notes": "draft"}, final=False)
    create_running_run(repo, uid, sid, "run1")
    assert publish_fixture_report(repo, uid, sid, "run1", {}) is not None
    assert sessions_docs.delete_session(repo, uid, sid) is True
    with pytest.raises(NotFoundError):
        sessions_docs.get_session(repo, uid, sid)
    with pytest.raises(NotFoundError):
        sessions_docs.get_status(repo, uid, sid)
    assert session_paths(repo, sid) == []
    assert sessions_docs.delete_session(repo, uid, sid) is False  # idempotent for retried cleanup


@pytest.mark.parametrize("name", CHILD_WRITES)
def test_child_write_on_deleted_session_leaves_no_orphan(repo, name):
    uid, sid = seed(repo)
    writes = _child_writes(repo, uid, sid)
    sessions_docs.delete_session(repo, uid, sid)
    with pytest.raises(NotFoundError):
        writes[name]()
    assert session_paths(repo, sid) == []


@pytest.mark.parametrize("name", CHILD_WRITES)
def test_child_write_on_deleting_session_is_refused(repo, name):
    uid, sid = seed(repo)
    sessions_docs.update_session(repo, uid, sid, {"state": "deleting"}, status={"state": "deleting"})
    with pytest.raises(NotFoundError):
        _child_writes(repo, uid, sid)[name]()
    assert sorted(session_paths(repo, sid)) == sorted([f"sessions/{sid}", f"session_status/{sid}"])


@pytest.mark.parametrize("kind", ["report", "transcript"])
def test_delete_racing_a_big_write_leaves_no_doc_and_no_blob(db_factory, tmp_path, kind):
    blobs = DeleteOnPut(tmp_path / "race", bucket="test-bucket")
    repo = db_factory(blobs)
    uid, sid = seed(repo)
    from onolys_api.sessions.deletion import delete_session_data

    if kind == "report":
        create_running_run(repo, uid, sid, "r")
    blobs.hook = lambda: delete_session_data(repo, blobs, uid, sid)
    with pytest.raises(NotFoundError):
        if kind == "report":
            publish_fixture_report(repo, uid, sid, "r", {"x": "y" * (MAX_INLINE_BYTES + 10)})
        else:
            sessions_docs.put_transcript(repo, uid, sid, "tr1", transcript(text="z" * (MAX_INLINE_BYTES + 10)))
    assert session_paths(repo, sid) == []
    assert [k for k in blobs.list_keys("") if f"{sid}/" in k] == []


def test_update_run_on_deleted_session_is_not_found_and_creates_nothing(repo):
    uid, sid = seed(repo)
    run_docs.create_run(repo,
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
    sessions_docs.delete_session(repo, uid, sid)
    with pytest.raises(NotFoundError):
        run_docs.update_run(repo, uid, sid, "run1", {"status": "failed"})
    assert session_paths(repo, sid) == []


def test_idempotency_set_if_absent(repo):
    uid, _ = new_ids()
    now = datetime.now(UTC)
    doc = IdempotencyDoc(body_hash="b", response={"id": "s1"}, created_at=now)
    assert sessions_docs.get_idempotency(repo, uid, "k1") is None
    assert sessions_docs.put_idempotency(repo, uid, "k1", doc) is True
    assert sessions_docs.put_idempotency(repo, uid, "k1", doc.model_copy(update={"body_hash": "z"})) is False
    got = sessions_docs.get_idempotency(repo, uid, "k1")
    assert got.body_hash == "b" and got.response == {"id": "s1"}
    assert sessions_docs.get_idempotency(repo, new_ids()[0], "k1") is None


def test_two_user_cross_uid_reads_and_writes_are_not_found(repo):
    a, sid = seed(repo, title="A's")
    b, _ = new_ids()
    now = datetime.now(UTC)
    sessions_docs.add_recording(repo, a, sid, "r1", RecordingDoc(gcs_uri="gs://b/x"))
    sessions_docs.put_transcript(repo, a, sid, "tr1", transcript())
    settings = Settings(env="test")
    save_rating(repo, InProcessQueue(task_name_fn=task_name), settings, a, sid, {"change_goal": "g"}, final=True)
    save_rating(repo, InProcessQueue(task_name_fn=task_name), settings, a, sid, {"notes": "draft"}, final=False)
    create_running_run(repo, a, sid, "run1")
    assert publish_fixture_report(repo, a, sid, "run1", {}) is not None

    calls = {
        "get_session": lambda: sessions_docs.get_session(repo, b, sid),
        "get_status": lambda: sessions_docs.get_status(repo, b, sid),
        "update_session": lambda: sessions_docs.update_session(repo, b, sid, {"title": "pwn"}, status={}),
        "list_recordings": lambda: sessions_docs.list_recordings(repo, b, sid),
        "add_recording": lambda: sessions_docs.add_recording(repo, b, sid, "r9", RecordingDoc(gcs_uri="g")),
        "get_transcript": lambda: sessions_docs.get_transcript(repo, b, sid, "tr1"),
        "put_transcript": lambda: sessions_docs.put_transcript(repo, b, sid, "tr9", transcript()),
        "read_rating": lambda: read_rating(repo, b, sid),
        "latest_rating": lambda: rating_docs.latest_rating(repo, b, sid),
        "get_rating_draft": lambda: rating_docs.get_rating_draft(repo, b, sid),
        "put_rating_draft": lambda: rating_docs.put_rating_draft(repo,
            b, sid, RatingDraftDoc(card={}, updated_at=now)
        ),
        "save_rating": lambda: save_rating(
            repo, InProcessQueue(task_name_fn=task_name), settings, b, sid, {"change_goal": "g"}, final=True
        ),
        "get_run": lambda: run_docs.get_run(repo, b, sid, "run1"),
        "update_run": lambda: run_docs.update_run(repo, b, sid, "run1", {"status": "failed"}),
        "list_runs": lambda: run_docs.list_runs(repo, b, sid),
        "get_run_by_id": lambda: run_docs.get_run_by_id(repo, b, "run1"),
        "get_report": lambda: report_docs.get_report(repo, b, sid, "run1"),
        "get_report_by_version": lambda: report_docs.get_report_by_version(repo, b, sid, 1),
        "list_reports": lambda: report_docs.list_reports(repo, b, sid),
        "publish_report": lambda: publish_fixture_report(repo, b, sid, "run1", {}),
        "delete_session": lambda: sessions_docs.delete_session(repo, b, sid),
    }
    for call in calls.values():
        with pytest.raises(NotFoundError):
            call()
        # and NotFoundError is a 404 ApiError (never 403)
    try:
        sessions_docs.get_session(repo, b, sid)
    except NotFoundError as e:
        assert e.status == 404 and e.details[0]["code"] == "not_found"

    assert sessions_docs.list_sessions(repo, b).items == []
    # owner still intact after the failed attacks
    assert sessions_docs.get_session(repo, a, sid).title == "A's"
    assert rating_docs.get_rating_draft(repo, a, sid) is not None
    assert run_docs.get_run(repo, a, sid, "run1").status == "done"


def test_missing_session_and_foreign_session_look_identical(repo):
    a, sid = seed(repo)
    b, missing = new_ids()
    with pytest.raises(NotFoundError) as e1:
        sessions_docs.get_session(repo, b, sid)
    with pytest.raises(NotFoundError) as e2:
        sessions_docs.get_session(repo, b, missing)
    assert (e1.value.status, e1.value.message, e1.value.details) == (
        e2.value.status,
        e2.value.message,
        e2.value.details,
    )


def test_session_update_without_status_keeps_status_unchanged(tmp_path, *, db_factory):
    repo = db_factory(LocalBlobStore(tmp_path))
    uid, sid = seed(repo)
    sessions_docs.update_session(repo,
        uid, sid, {"state": "uploading"}, status={"state": "uploading", "progress": 5}
    )
    before = repo.client.document(f"session_status/{sid}").get()
    sessions_docs.update_session(repo, uid, sid, {"title": "x"})
    after = repo.client.document(f"session_status/{sid}").get()
    assert after.update_time == before.update_time
    assert (after.to_dict()["state"], after.to_dict()["progress"]) == ("uploading", 5)
    assert sessions_docs.get_session(repo, uid, sid).title == "x"


def test_idempotency_delete_is_scoped_and_repeatable(repo):
    uid, _ = new_ids()
    other, _ = new_ids()
    doc = IdempotencyDoc(body_hash="b", response={"id": "s1"}, created_at=datetime.now(UTC))
    sessions_docs.put_idempotency(repo, uid, "k1", doc)
    sessions_docs.delete_idempotency(repo, other, "k1")  # another uid's key: untouched
    assert sessions_docs.get_idempotency(repo, uid, "k1") is not None
    sessions_docs.delete_idempotency(repo, uid, "k1")
    sessions_docs.delete_idempotency(repo, uid, "k1")  # repeatable
    assert sessions_docs.get_idempotency(repo, uid, "k1") is None
    assert sessions_docs.put_idempotency(repo, uid, "k1", doc) is True


@pytest.mark.parametrize("stored_uid", [None, "someone-else"])
def test_idempotency_read_and_delete_require_explicit_owner(repo, stored_uid):
    uid, _ = new_ids()
    ref = repo.client.document(paths.idempotency(uid, "k1"))
    record = IdempotencyDoc(body_hash="b", response={"id": "s1"}).to_store()
    if stored_uid is not None:
        record["uid"] = stored_uid
    ref.create(record)

    with pytest.raises(NotFoundError):
        sessions_docs.get_idempotency(repo, uid, "k1")
    with pytest.raises(NotFoundError):
        sessions_docs.delete_idempotency(repo, uid, "k1")
    assert ref.get().exists


@pytest.mark.parametrize("name", CHILD_WRITES)
def test_child_write_rechecks_parent_owner_inside_transaction(repo, monkeypatch, name):
    uid, sid = seed(repo)
    before = sorted(session_paths(repo, sid))
    write = _child_writes(repo, uid, sid)[name]
    module, operation = {
        "rating": (lifecycle, "in_transaction"),
        "report": (tasks_runner, "in_transaction"),
        "draft": (rating_docs, "create_child"),  # feature docs bind `create_child` by name
        "run": (run_docs, "create_child"),
    }.get(name, (sessions_docs, "create_child"))
    transact = getattr(module, operation)

    def change_owner_before_transaction(*args, **kwargs):
        repo.client.document(f"sessions/{sid}").update({"uid": "other-owner"})
        return transact(*args, **kwargs)

    monkeypatch.setattr(module, operation, change_owner_before_transaction)
    with pytest.raises(NotFoundError):
        write()
    assert sorted(session_paths(repo, sid)) == before
