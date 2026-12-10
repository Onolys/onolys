"""Practice interviews: lifecycle (create, settle, sweep, atomic connection ownership),
scenario loading, and the `/v1/scenarios` and `/v1/interviews` routes."""

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from jsonschema import Draft202012Validator
from onolys_engine import ConfigError

from onolys_api.external.cloud_tasks.queue import TaskPayload, TaskQueue
from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.external.voice.provider import allowed_voices
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.usage import slots
from onolys_api.usage.allowance import (
    RefundLog,
    Usage,
    log_charge,
    log_refund,
)
from onolys_api.usage.limits import LimitDefaults, utc_month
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
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError
from onolys_api.utils.http import ClientInfo
from onolys_api.voice import docs as interview_docs
from onolys_api.voice.docs import InterviewDoc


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
    """Move an open interview to `to_state`; a short one gives its month unit back in the same
    transaction, so the refund happens exactly once. Returns the interview as it now is
    (unchanged when it was already settled)."""
    fields = {"ended_at": now}
    if duration_s is not None:
        fields.update(duration_s=duration_s, seen_at=now)
    doc = transition_interview(db,
        uid, iid, c.INTERVIEW_OPEN_STATES, to_state, fields,
        settlement=(now, settings),
        expected_conn_id=expected_conn_id,
    )  # fmt: skip
    return interview_docs.get_interview(db, uid, iid) if doc is None else doc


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
        raise ApiError(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"unknown scenario_id ({len(scenario_id)} characters)",
        )
    voice = voice or scenario["voice"]
    if voice not in voices:
        raise ApiError(
            ErrorCode.INVALID_PARAMETERS, detail=f"unknown voice ({len(voice)} characters)"
        )
    now = clock()
    abandon_open_interviews(db, settings, uid, now)
    iid = uuid4().hex
    start_interview(
        db, settings, uid, iid,
        InterviewDoc(
            uid=uid, scenario_id=scenario_id, voice=voice, created_at=now,
            reservation_month=utc_month(now), client=client,
        ),
    )
    try:
        enqueue_sweep(queue, settings, uid, iid)
    except Exception:
        # Reverse the charge in the same transaction as the abandon.
        transition_interview(
            db, uid, iid, INTERVIEW_OPEN_STATES, INTERVIEW_ABANDONED,
            settlement=(now, settings), start_failed=True,
        )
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


class InterviewReservationOutcome(StrEnum):
    """Whether an interview was created or an open one already exists."""

    CREATED = "ok"
    OPEN_EXISTS = "open_exists"


def create_interview_reserved(
    db: Db, uid: str, iid: str, doc: InterviewDoc, defaults: LimitDefaults
) -> InterviewReservationOutcome:
    """In one transaction, reject a second open trial or charge the month's interview unit
    (`doc.reservation_month`) and write the new record. Raises 429 `interview_cap_reached` when the
    month is full."""
    if doc.uid != uid:
        raise ValueError("document uid does not match the caller")
    iv_ref = db.client.document(paths.document(c.INTERVIEWS_COLLECTION, iid))

    def txn_fn(txn):
        if slots.open_interview_exists(db, txn, uid):
            return InterviewReservationOutcome.OPEN_EXISTS
        store = doc.to_store()
        Usage.interview(db, txn, uid, iv_ref, store).charge(defaults=defaults)
        txn.create(iv_ref, store)
        return InterviewReservationOutcome.CREATED

    try:
        outcome = in_transaction(db, txn_fn)
    except ApiError as error:
        log_charge(uid, "interview", iid, error=error)
        raise
    if outcome is InterviewReservationOutcome.CREATED:
        log_charge(uid, "interview", iid)
    return outcome


def transition_interview(
    db: Db, uid: str, iid: str, from_states: tuple[InterviewState, ...],
    to_state: InterviewState, fields: dict[str, Any] | None = None,
    settlement: tuple[datetime, Settings] | None = None,
    expected_conn_id: str | None = None,
    *, start_failed: bool = False,
) -> InterviewDoc | None:  # fmt: skip
    """Change state if the expected state and lease match, settling usage when requested."""
    ref = db.client.document(paths.document(c.INTERVIEWS_COLLECTION, iid))
    owned(ref, uid)

    def txn_fn(txn) -> tuple[dict | None, RefundLog | None]:
        data = ref.get(transaction=txn).to_dict() or {}
        if data.get("uid") != uid:
            raise NotFoundError()
        if data.get("state") not in from_states:
            return None, None
        if expected_conn_id is not None and (
            data.get("state") != INTERVIEW_LIVE or data.get("conn_id") != expected_conn_id
        ):
            return None, None
        data = {**data, **(fields or {}), "state": to_state}
        refund = None
        if settlement is not None:
            usage = Usage.interview(db, txn, uid, ref, data)
            # Usage sets `refunded` on `data` when it refunds
            usage.refund_interview(*settlement, reason=to_state, start_failed=start_failed)
            refund = usage.refund_log
            data.setdefault("refunded", False)
        txn.set(ref, data)
        return data, refund

    data, refund = in_transaction(db, txn_fn)
    log_refund(refund)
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


def start_interview(db: Db, settings: Settings, uid: str, iid: str, doc: InterviewDoc) -> None:
    """Charge one interview unit and create `doc` in ONE db transaction: concurrent starts
    cannot both charge. 429 `interview_cap_reached` when the month is full; 409 `conflict`
    when the caller already has an open one."""
    outcome = create_interview_reserved(db, uid, iid, doc, LimitDefaults.from_settings(settings))
    if outcome is InterviewReservationOutcome.OPEN_EXISTS:
        raise ApiError(
            ErrorCode.CONFLICT, detail=f"interview {iid} not started: an open interview exists"
        )
