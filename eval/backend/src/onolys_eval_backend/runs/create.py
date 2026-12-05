"""Create a launch by pinning its sessions and queuing each run."""

import logging
from datetime import UTC, datetime
from uuid import uuid4

from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import ConfigError, Engine, InputError
from onolys_eval.constants import DEFAULT_EVALUATION
from pydantic import TypeAdapter

from onolys_eval_backend.constants import (
    DETECT_ENGINE,
    LOCAL_RUN_NAME_PREFIX,
    MAX_RUN_NAME_CHARS,
    ModelKind,
    task_of_engine,
)
from onolys_eval_backend.errors import failed_update
from onolys_eval_backend.eval_cells import RouteSnapshot
from onolys_eval_backend.eval_group import build_run_doc, session_entry
from onolys_eval_backend.eval_sessions import (
    EvalSession,
    canonical_sha256,
    ensure_session,
    session_set_hash,
)
from onolys_eval_backend.logs import emit
from onolys_eval_backend.matrix import (
    combo_key,
    plan_units,
    validate_selection,
)
from onolys_eval_backend.runs.responses import (
    DuplicateRuns,
    InputRef,
    ModelKindMismatch,
    RunInputError,
    SavedInputUnavailable,
)
from onolys_eval_backend.runs.sources import dataset_sources, pinned_sessions, upload_sources
from onolys_eval_backend.runs.versions import engine_identity
from onolys_eval_backend.scheduler.routes import route_snapshot

logger = logging.getLogger(__name__)
_model_kind_adapter = TypeAdapter(ModelKind)


def now():
    """Current UTC time in ISO format for run creation and failure records."""
    return datetime.now(UTC).isoformat()


def run_name_for_environment(name: str | None, environment: str) -> str | None:
    """Prefix runs from a local backend with `[local]`; other environments keep the name.

    A name that already carries the marker (a rerun of a local run) is not marked twice. The result
    is cut to the schema's name limit.
    """
    if environment != "local":
        return name
    if not name:
        return LOCAL_RUN_NAME_PREFIX
    if name == LOCAL_RUN_NAME_PREFIX or name.startswith(f"{LOCAL_RUN_NAME_PREFIX} "):
        return name[:MAX_RUN_NAME_CHARS]
    return f"{LOCAL_RUN_NAME_PREFIX} {name}"[:MAX_RUN_NAME_CHARS]


def _provenance(git_sha: str | None) -> dict:
    """Use the same monorepo revision for eval and engine provenance."""
    identity = engine_identity(git_sha)
    return {**identity, "eval_git_sha": identity["engine_git_sha"]}


def _enqueue_tick(services, rid):
    """Queue the first scheduling round and mark the saved run failed if enqueueing fails."""
    try:
        services.queue.enqueue(
            "tick", {"eval_run_id": rid, "n": 1}, task_id=f"{rid}-tick-1"
        )
    except Exception as exc:
        emit(
            logger, "tick_enqueue_failed", logging.ERROR,
            eval_run_id=rid, error_code=ErrorCode.ENQUEUE_FAILED, exc=exc,
        )
        services.repository.update_run(
            rid, {**failed_update(ErrorCode.ENQUEUE_FAILED), "finished_at": now()}
        )


def _run_doc(
    settings, *, engine, combo, model_kind: ModelKind, snapshot, provenance, launch_id, created_by,
    owner_uid,
    sessions: list[EvalSession],
    session_set_hash,
):
    """Build a queued run with pinned inputs and a fingerprint for detecting duplicate work."""
    ref = settings["input"]
    input_id = "dataset_id" if "dataset_id" in ref else "upload_id"
    execution = {
        field: settings[field] for field in ("repeats", "change_goal", "language", "coded_span")
    }
    # Cells use the normalized inputs pinned on each session.
    session_settings = {
        session.dataset_session_id: {
            "change_goal": session.change_goal,
            "language": session.language,
            "coded_span": session.coded_span.model_dump() if session.coded_span else None,
        }
        for session in sessions
    }
    dedupe_key = canonical_sha256({
        "input": {input_id: ref[input_id]},
        "session_set_hash": session_set_hash,
        "engine": engine,
        "engine_version": provenance["engine_version"],
        "route_alias": snapshot.alias,
        "repeats": execution["repeats"],
        "session_settings": session_settings,
    })
    doc = build_run_doc(
        task=task_of_engine(engine),
        name=settings["name"],
        description=settings["description"],
        input=ref,
        created_by=created_by,
        created_at=now(),
        launch_id=launch_id,
        engine=engine,
        combo=combo,
        combo_key=combo_key(combo),
        model_kind=model_kind,
        route_snapshot=snapshot.model_dump(mode="json"),
        sessions=_session_entries(sessions),
        total_units=len(sessions) * execution["repeats"],
        **execution,
        **provenance,
    )
    return {
        **doc, "session_set_hash": session_set_hash, "dedupe_key": dedupe_key,
        "owner_uid": owner_uid, "share_reference": settings["share_reference"],
    }


def _session_entries(sessions: list[EvalSession]) -> dict:
    """Index the ordered sessions by saved ID and pin their transcript hashes."""
    return {
        session.sid: session_entry(
            session.dataset_session_id, order, session.transcript_ref.sha256
        )
        for order, session in enumerate(sessions)
    }


def _persist_run(services, doc):
    """Store a new run, queue its first tick and report the resulting status."""
    rid = uuid4().hex
    services.repository.create_group(rid, {**doc, "eval_run_id": rid})
    _enqueue_tick(services, rid)
    return {
        "run_id": rid,
        "engine": doc["engine"],
        "combo_key": doc["combo_key"],
        "status": services.repository.get_run(rid)["status"],
    }


def _check_model_kind(engine_name: str, engine: Engine, model_id: str, kind: ModelKind) -> None:
    """Reject provider model kinds that the selected evaluation pipeline cannot use."""
    allowed_pipeline = engine.allowed_pipeline
    if allowed_pipeline is None:
        raise ConfigError(f"Evaluation {engine_name!r} has no model kind.")
    try:
        allowed_pipeline.check_kind(kind)
    except InputError:
        raise ModelKindMismatch(engine_name, model_id) from None


def create_run(services, config, body, created_by, owner_uid):
    """Pin sessions, check all combinations for duplicates, then create and queue the runs."""
    choices = set(Engine.evaluations())
    detection = body.task == "clinician_detection"
    engines = [DETECT_ENGINE] if detection else list(body.engines)
    if not detection and any(e not in choices for e in engines):
        raise ValueError("Unknown engine")
    models = services.models
    ref = body.input
    combos, _dropped = validate_selection(
        {m.id: {t.id: list(t.efforts) for t in m.tiers.values()} for m in models.values()},
        body.selection.model_dump(),
    )

    # Pure and IO-free: an oversized launch is rejected before anything is read or written.
    n_requested = len(ref.session_ids or [ref.upload_id])
    plan_units([{"session_id": str(i)} for i in range(n_requested)], engines, combos, body.repeats)

    # Detection reads its prompt from the default evaluation's protocol and accepts every
    # model kind (chat models and classifiers decide through the same call).
    loaded_engines = {name: Engine.load(DEFAULT_EVALUATION if detection else name)
                      for name in engines}
    model_kinds = {model_id: models[model_id].kind for model_id in body.selection.models}
    if not detection:
        for name, engine in loaded_engines.items():
            for model_id, model_kind in model_kinds.items():
                _check_model_kind(name, engine, model_id, model_kind)

    sources = (dataset_sources(services, body) if ref.dataset_id
               else upload_sources(services, body, owner_uid))
    if not detection and any(e.requires_change_goal for e in loaded_engines.values()) and any(
        not (src.change_goal or "").strip() for src in sources
    ):
        raise RunInputError("A change goal is required for this evaluation.")

    snapshots = [route_snapshot(services, config.default_preset, combo) for combo in combos]
    sessions = [
        services.repository.get_session(ensure_session(services, source)) for source in sources
    ]
    set_hash = session_set_hash(sessions)
    launch_id = uuid4().hex
    provenance = _provenance(config.git_sha)
    settings = body.model_dump()
    settings["input"] = ref.model_dump(exclude_none=True)
    settings["name"] = run_name_for_environment(settings["name"], config.environment)
    docs = []
    for name, engine in loaded_engines.items():
        protocol_version = str(engine.protocol().version)
        for combo, snapshot in zip(combos, snapshots, strict=True):
            docs.append(_run_doc(
                settings, engine=name, combo=combo,
                model_kind=model_kinds[combo["model"]], snapshot=snapshot,
                provenance={**provenance, "protocol_version": protocol_version},
                launch_id=launch_id, created_by=created_by, owner_uid=owner_uid,
                sessions=sessions, session_set_hash=set_hash,
            ))

    # Check the whole launch before writing its first run. Concurrent launches may both pass.
    if not body.allow_duplicates:
        keys = dict.fromkeys(doc["dedupe_key"] for doc in docs)
        matches = [
            match for key in keys
            for match in services.repository.find_duplicate_runs(key, owner_uid)
        ]
        if matches:
            raise DuplicateRuns(matches)
    return launch_id, [_persist_run(services, doc) for doc in docs]


def rerun_saved(services, config, saved, body, created_by, owner_uid):
    """Queue one fresh run with the saved route and verified pinned sessions."""
    ref = InputRef.model_validate(saved["input"])
    name = saved["engine"]
    detection = task_of_engine(name) == "clinician_detection"
    engine = Engine.load(DEFAULT_EVALUATION if detection else name)
    combo = saved["combo"]
    model_id = combo["model"]
    if not isinstance(model_id, str) or not model_id:
        raise ValueError("Invalid saved model ID.")
    model_kind = _model_kind_adapter.validate_python(saved["model_kind"])
    if not detection:
        _check_model_kind(name, engine, model_id, model_kind)

    sessions = pinned_sessions(services, ref, saved.get("sessions") or {})
    set_hash = session_set_hash(sessions)
    if set_hash != saved["session_set_hash"]:
        raise SavedInputUnavailable("The saved input sessions have changed. Create a new run.")
    snapshot = RouteSnapshot.model_validate(saved["route_snapshot"])
    provenance = {
        **_provenance(config.git_sha),
        "protocol_version": str(engine.protocol().version),
    }
    settings = {**saved, "share_reference": False}
    if body is not None:
        settings.update(body.model_dump(exclude_unset=True))
    settings["name"] = run_name_for_environment(settings["name"], config.environment)
    launch_id = uuid4().hex
    doc = _run_doc(
        settings, engine=name, combo=combo, model_kind=model_kind, snapshot=snapshot,
        provenance=provenance, launch_id=launch_id, created_by=created_by, owner_uid=owner_uid,
        sessions=sessions, session_set_hash=set_hash,
    )
    return {"launch_id": launch_id, **_persist_run(services, doc)}
