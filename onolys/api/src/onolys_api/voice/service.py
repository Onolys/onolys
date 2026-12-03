"""Practice interviews: lifecycle (create, settle, sweep, atomic connection ownership),
scenario loading, and the `/v1/scenarios` and `/v1/interviews` routes."""

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from jsonschema import Draft202012Validator
from onolys_engine import ConfigError

from onolys_api.external.cloud_tasks.queue import TaskPayload, TaskQueue
from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned, uid_query
from onolys_api.external.voice.provider import allowed_voices
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.usage.limits import (
    LimitDefaults,
    Reservation,
    ReserveUsageOutcome,
    decide_reserve,
    refuse_cap,
    release,
    utc_date,
)
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    INTERVIEW_ABANDONED,
    INTERVIEW_CREATED,
    INTERVIEW_ENDED,
    INTERVIEW_LIVE,
    INTERVIEW_OPEN_STATES,
    InterviewState,
)
from onolys_api.utils.errors import ApiError
from onolys_api.utils.http import ClientInfo
from onolys_api.voice import docs as interview_docs
from onolys_api.voice.docs import InterviewDoc, interview_refundable


def settle_interview(
    db: Db,
    settings: Settings,
    uid: str,
    iid: str,
    to_state: Literal["ended", "abandoned"],
    now: datetime,
    duration_s: float | None = None,
    expected_conn_id: str | None = None,
) -> InterviewDoc:
    """Move an open interview to `to_state` and settle its usage unit exactly once.
    Returns the interview as it now is (unchanged when it was already settled)."""
    fields = {"ended_at": now}
    if duration_s is not None:
        fields.update(duration_s=duration_s, seen_at=now)
    doc = transition_interview(db,
        uid, iid, c.INTERVIEW_OPEN_STATES, to_state, fields,
        refund_rule=(now, float(settings.ai_abandon_count_seconds), settings.ai_refunds_per_day),
        expected_conn_id=expected_conn_id,
    )  # fmt: skip
    if doc is None:
        return interview_docs.get_interview(db, uid, iid)
    release(db, uid, Reservation("interview", doc.reservation_date), doc.refunded)
    return doc


def abandon_open_interviews(db: Db, settings: Settings, uid: str, now: datetime) -> None:
    """Lazily abandon every unfinished interview of `uid` (same refund rule)."""
    for doc in interview_docs.list_open_interviews(db, uid):
        settle_interview(db, settings, uid, doc.id, INTERVIEW_ABANDONED, now)


def sweep_delay_s(settings: Settings) -> int:
    """Allow the full interview, reconnect window and grace period before the first sweep."""
    return settings.ai_max_seconds + settings.ai_reconnect_seconds + c.INTERVIEW_SWEEP_GRACE_S


def hard_ceiling_s(settings: Settings) -> int:
    """Cap how long a sweep can keep a trial open at twice the interview and reconnect windows."""
    return 2 * (settings.ai_max_seconds + settings.ai_reconnect_seconds)


def recheck_delay_s(settings: Settings) -> int:
    """Give a live trial another reconnect window plus grace before checking it again."""
    return settings.ai_reconnect_seconds + c.INTERVIEW_SWEEP_GRACE_S


def interview_is_alive(doc: InterviewDoc, settings: Settings, now: datetime) -> bool:
    """Is a still-open interview legitimately in progress (so the sweep must not abandon it)?"""
    live = doc.state == INTERVIEW_LIVE and doc.live_at is not None
    start = doc.live_at if live else doc.created_at
    if (now - start).total_seconds() >= hard_ceiling_s(settings):
        return False
    if doc.state == INTERVIEW_CREATED:
        return True
    ref = doc.disconnected_at if doc.disconnected_at is not None else doc.seen_at
    if ref is None:
        return False
    return (now - ref).total_seconds() <= settings.ai_reconnect_seconds + c.INTERVIEW_SWEEP_GRACE_S


def enqueue_sweep(queue: TaskQueue, settings: Settings, uid: str, iid: str) -> None:
    """Schedule the interview sweep. Enqueue errors propagate."""
    queue.enqueue(TaskPayload(kind="interview-sweep", uid=uid, sid=iid), sweep_delay_s(settings))


def make_interview_sweep_handler(settings: Settings, clock: Callable[[], datetime]) -> Handler:
    """Build a queue handler that rechecks active trials and settles expired ones."""
    def handle(ctx: TaskContext) -> None:
        # NotFoundError (interview/user gone) is answered 2xx "gone" by the runner
        now = clock()
        doc = interview_docs.get_interview(ctx.db, ctx.uid, ctx.sid)
        if doc.state in c.INTERVIEW_OPEN_STATES and interview_is_alive(doc, settings, now):
            n = (ctx.payload.n or 0) + 1
            ctx.queue.enqueue(
                TaskPayload(kind="interview-sweep", uid=ctx.uid, sid=ctx.sid, n=n),
                recheck_delay_s(settings),
            )
            log.emit("interview_sweep_recheck", session_id=ctx.sid, n=n)
            return
        # a live interview that lost its client has real recorded time: end it (linkable), as the
        # relay does for the same case; never-live / stale-checkpoint ones are abandoned
        went_live = doc.state == INTERVIEW_LIVE and doc.disconnected_at is not None
        to_state = INTERVIEW_ENDED if went_live else INTERVIEW_ABANDONED
        settle_interview(ctx.db, settings, ctx.uid, ctx.sid, to_state, now)

    return handle


def create_interview(
    db: Db, settings: Settings, scenarios: Mapping[str, dict], voices: Sequence[str],
    queue: TaskQueue, uid: str, scenario_id: str, voice: str | None,
    client: ClientInfo, clock: Callable[[], datetime],
) -> InterviewDoc:
    """Validate the selection and atomically reserve a practice trial, with a delayed sweep."""
    scenario = scenarios.get(scenario_id)
    if scenario is None:
        raise ApiError.of(422, "invalid_parameters", "scenario_id: unknown scenario")
    voice = voice or scenario["voice"]
    if voice not in voices:
        raise ApiError.of(422, "invalid_parameters", "voice: unknown voice")
    now = clock()
    abandon_open_interviews(db, settings, uid, now)
    iid = uuid4().hex
    reservation = start_interview(
        db, settings, uid, iid,
        InterviewDoc(
            uid=uid, scenario_id=scenario_id, voice=voice, created_at=now,
            reservation_date=utc_date(now), client=client,
        ),
    )
    try:
        enqueue_sweep(queue, settings, uid, iid)
    except Exception:
        transition_interview(db, uid, iid, INTERVIEW_OPEN_STATES, INTERVIEW_ABANDONED)
        release(db, uid, reservation, refund=True)
        raise
    return interview_docs.get_interview(db, uid, iid)


def end_interview(
    db: Db, settings: Settings, uid: str, iid: str, discard: bool,
    client: ClientInfo, clock: Callable[[], datetime],
) -> InterviewDoc:
    """Keep create-time provenance, add recorder details and settle an owned trial once."""
    # foreign and missing ids both return 404
    old = interview_docs.get_interview(db, uid, iid).client
    merged = {k: getattr(old, k) or getattr(client, k) for k in ("web_version", "user_agent")}
    merged |= {k: getattr(client, k) or getattr(old, k) for k in ("recorder_mime", "audio_engine")}
    if merged != old.model_dump():
        interview_docs.update_interview(db, uid, iid, {"client": merged})
    to_state = INTERVIEW_ABANDONED if discard else INTERVIEW_ENDED
    return settle_interview(db, settings, uid, iid, to_state, clock())


def create_interview_reserved(
    db: Db, uid: str, iid: str, doc: InterviewDoc, defaults: LimitDefaults, max_active: int
) -> ReserveUsageOutcome | Literal["open_exists"]:
    """In one transaction, reject a second open trial or reserve quota and write the new record."""
    if doc.uid != uid:
        raise ValueError("document uid does not match the caller")
    date = doc.reservation_date
    day_ref = db.client.document(paths.usage(uid, date))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    iv_ref = db.client.document(paths.document(c.INTERVIEWS_COLLECTION, iid))
    open_q = uid_query(
        db.client.collection(paths.collection(c.INTERVIEWS_COLLECTION)),
        uid,
        where=(("state", "in", list(INTERVIEW_OPEN_STATES)),))

    def txn_fn(txn):
        if any(True for _ in open_q.get(transaction=txn)):
            return "open_exists"
        user = user_ref.get(transaction=txn).to_dict() or {}
        day = day_ref.get(transaction=txn).to_dict() or {}
        outcome = decide_reserve(user, day, "interview", defaults, max_active)
        if outcome != "ok":
            return outcome
        field = c.KIND_FIELD["interview"]
        txn.set(day_ref, {"uid": uid, "date": date, field: day.get(field, 0) + 1}, merge=True)
        txn.create(iv_ref, doc.to_store())
        return "ok"

    return in_transaction(db, txn_fn)


def transition_interview(
    db: Db, uid: str, iid: str, from_states: tuple[InterviewState, ...],
    to_state: InterviewState, fields: dict[str, Any] | None = None,
    refund_rule: tuple[datetime, float, int] | None = None,
    expected_conn_id: str | None = None,
) -> InterviewDoc | None:  # fmt: skip
    """Change state if the expected state and lease match, counting any refund atomically."""
    ref = db.client.document(paths.document(c.INTERVIEWS_COLLECTION, iid))
    owned(ref, uid)

    def txn_fn(txn) -> dict | None:
        data = ref.get(transaction=txn).to_dict() or {}
        if data.get("uid") != uid:
            raise NotFoundError()
        if data.get("state") not in from_states:
            return None
        if expected_conn_id is not None and (
            data.get("state") != INTERVIEW_LIVE or data.get("conn_id") != expected_conn_id
        ):
            return None
        data = {**data, **(fields or {}), "state": to_state}
        if refund_rule is not None:
            data["refunded"] = interview_refundable(data, *refund_rule[:2])
            if data["refunded"]:
                day_ref = db.client.document(paths.usage(uid, data["reservation_date"]))
                given = (day_ref.get(transaction=txn).to_dict() or {}).get(
                    "interview_refunds", 0
                )
                if given >= refund_rule[2]:
                    data["refunded"] = False
                else:
                    txn.set(
                        day_ref,
                        {"uid": uid, "date": data["reservation_date"],
                         "interview_refunds": given + 1},
                        merge=True,
                    )  # fmt: skip
        txn.set(ref, data)
        return data

    data = in_transaction(db, txn_fn)
    return None if data is None else InterviewDoc.model_validate({**data, "id": iid})


def update_interview_if_conn(
    db: Db, uid: str, iid: str, conn_id: str, fields: dict[str, Any]
) -> bool:
    """Patch a live trial only while the calling relay connection still holds its lease."""
    ref = db.client.document(paths.document(c.INTERVIEWS_COLLECTION, iid))
    owned(ref, uid)

    def txn_fn(txn) -> bool:
        data = ref.get(transaction=txn).to_dict() or {}
        if data.get("uid") != uid:
            raise NotFoundError()
        if data.get("state") != INTERVIEW_LIVE or data.get("conn_id") != conn_id:
            return False
        txn.set(ref, fields, merge=True)
        return True

    return in_transaction(db, txn_fn)


def scenarios_dir() -> Path:
    """Locate the scenario JSON files bundled alongside this package."""
    return Path(__file__).parent / "data" / "scenarios"


def load_scenarios(
    directory: Path | None = None, voices: list[str] | None = None
) -> dict[str, dict]:
    """Load scenarios by ID and validate them against `scenario.schema.json`.
    ConfigError identifies the path and JSON pointer without exposing the content.
    """
    d = directory or scenarios_dir()
    try:
        validator = Draft202012Validator(
            json.loads((d / c.SCENARIO_SCHEMA_NAME).read_text("utf-8"))
        )
    except (OSError, ValueError) as e:
        raise ConfigError(f"scenario schema unreadable in {d}") from e
    allowed = set(voices if voices is not None else allowed_voices())
    out: dict[str, dict] = {}
    for path in sorted(d.glob("*.json")):
        if path.name == c.SCENARIO_SCHEMA_NAME:
            continue
        try:
            sc = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError) as e:
            raise ConfigError(f"scenario {path.name}: not readable JSON") from e
        errors = sorted(validator.iter_errors(sc), key=lambda e: list(e.absolute_path))
        if errors:  # paths only: messages can quote persona text
            where = ", ".join("/" + "/".join(str(p) for p in e.absolute_path) for e in errors[:5])
            raise ConfigError(f"scenario {path.name}: invalid at {where}")
        if sc["id"] in out:
            raise ConfigError(f"scenario {path.name}: duplicate id {sc['id']!r}")
        if sc["voice"] not in allowed:
            raise ConfigError(
                f"scenario {path.name}: voice {sc['voice']!r} is not a configured voice"
            )
        out[sc["id"]] = sc
    if not out:
        raise ConfigError(f"no scenarios found in {d}")
    return out


def public_view(sc: dict[str, Any]) -> dict[str, Any]:
    """`id,title,difficulty,summary,language,voice` only (never persona, hidden_info, rules)."""
    pub = sc["public"]
    return {
        "id": sc["id"], "title": pub["title"], "difficulty": pub["difficulty"],
        "summary": pub["summary"], "language": sc["language"], "voice": sc["voice"],
    }  # fmt: skip


def start_interview(
    db: Db, settings: Settings, uid: str, iid: str, doc: InterviewDoc
) -> Reservation:
    """Reserve one interview unit and create `doc` in ONE db transaction: concurrent starts
    cannot both reserve. 429 when capped; 409 `conflict` when the caller already has an open one."""
    outcome = create_interview_reserved(db,
        uid, iid, doc, LimitDefaults.from_settings(settings), settings.max_active_runs
    )
    if outcome == "ok":
        return Reservation("interview", doc.reservation_date)
    if outcome == "open_exists":
        raise ApiError.of(409, "conflict", "Another interview is already starting.")
    refuse_cap("interview", outcome)
