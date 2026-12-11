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
    DETECTION_TASK,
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
from onolys_eval_backend.runs.sources import pinned_sessions, upload_sources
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


def enqueue_tick(services, rid, *, fail_run=False):
    """Queue the first scheduling round, leaving preparation launches to the watchdog on error."""
    try:
        services.queue.enqueue(
            "tick", {"eval_run_id": rid, "n": 1}, task_id=f"{rid}-tick-1"
        )
    except Exception as exc:
        emit(
            logger, "tick_enqueue_failed", logging.ERROR,
            eval_run_id=rid, error_code=ErrorCode.ENQUEUE_FAILED, exc=exc,
        )
        if fail_run:
            services.repository.update_run(
                rid, {**failed_update(ErrorCode.ENQUEUE_FAILED), "finished_at": now()}
            )


def _run_doc(
    settings, *, engine, combo, model_kind: ModelKind, snapshot, provenance, launch_id, created_by,
    owner_uid,
    session_count: int,
):
    """Build the public run record from the validated launch settings."""
    execution = {
        field: settings[field] for field in ("repeats", "change_goal", "language", "coded_span")
    }
    doc = build_run_doc(
        name=settings["name"],
        description=settings["description"],
        input=settings["input"],
        created_by=created_by,
        created_at=now(),
        launch_id=launch_id,
        engine=engine,
        combo=combo,
        combo_key=combo_key(combo),
        model_kind=model_kind,
        route_snapshot=snapshot.model_dump(mode="json"),
        sessions={},
        total_units=session_count * execution["repeats"],
        **execution,
        **provenance,
    )
    return {**doc, "session_count": session_count, "session_set_hash": "", "owner_uid": owner_uid}


def pinned_run_fields(doc, sessions: list[EvalSession], set_hash: str, entries: dict) -> dict:
    """Identify the inputs and execution settings that make two runs duplicates."""
    ref = doc["input"]
    input_id = "dataset_id" if "dataset_id" in ref else "upload_id"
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
        "session_set_hash": set_hash,
        "engine": doc["engine"],
        "engine_version": doc["engine_version"],
        "route_alias": RouteSnapshot.model_validate(doc["route_snapshot"]).alias,
        "repeats": doc["repeats"],
        "session_settings": session_settings,
    })
    return {"sessions": entries, "session_set_hash": set_hash, "dedupe_key": dedupe_key}


def session_entries(sessions: list[EvalSession]) -> dict:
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
    enqueue_tick(services, rid, fail_run=True)
    return {
        "run_id": rid,
        "engine": doc["engine"],
        "combo_key": doc["combo_key"],
        "status": services.repository.get_run(rid)["status"],
    }


def _check_pipeline_selection(
    engine_name: str, engine: Engine, model_id: str, kind: ModelKind,
) -> None:
    """Require the selected task and model kind to be supported by the loaded pipeline."""
    if engine_name == DETECT_ENGINE:
        if not engine.should_detect_clinician(None):
            raise RunInputError("Clinician detection is unavailable for this pipeline.")
        return
    allowed_pipeline = engine.allowed_pipeline
    if allowed_pipeline is None:
        raise ConfigError(f"Evaluation {engine_name!r} has no model kind.")
    try:
        allowed_pipeline.check_kind(kind)
    except InputError:
        raise ModelKindMismatch(engine_name, model_id) from None


def create_run(services, config, body, created_by, owner_uid):
    """Save a launch after validating its settings and queue preparation of its inputs."""
    choices = set(Engine.evaluations())
    detection = body.task == DETECTION_TASK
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

    # Detection uses the declared step in the default evaluation with the selected model.
    loaded_engines = {name: Engine.load(DEFAULT_EVALUATION if detection else name)
                      for name in engines}
    model_kinds = {model_id: models[model_id].kind for model_id in body.selection.models}
    for name, engine in loaded_engines.items():
        for model_id, model_kind in model_kinds.items():
            _check_pipeline_selection(name, engine, model_id, model_kind)

    requires_goal = not detection and any(e.requires_change_goal for e in loaded_engines.values())
    if ref.upload_id:
        validate_goals(upload_sources(services, body, owner_uid), requires_goal)

    snapshots = [route_snapshot(services, config.default_preset, combo) for combo in combos]
    launch_id = uuid4().hex
    provenance = _provenance(config.git_sha)
    settings = body.model_dump(mode="json")
    settings["input"] = ref.model_dump(exclude_none=True)
    settings["name"] = run_name_for_environment(settings["name"], config.environment)

    request_key = canonical_sha256({
        "request": body.model_dump(
            mode="json", exclude={"name", "description", "allow_duplicates"},
        ),
        "owner_uid": owner_uid, "engine_version": provenance["engine_version"],
        "routes": [snapshot.alias for snapshot in snapshots],
    })
    if not body.allow_duplicates:
        keys = services.repository.recent_preparation_conflict(request_key, now())
        if matches := duplicate_matches(services, keys):
            raise DuplicateRuns(matches)

    docs = {}
    for name, engine in loaded_engines.items():
        protocol_version = str(engine.protocol().version)
        for combo, snapshot in zip(combos, snapshots, strict=True):
            rid = uuid4().hex if docs else launch_id
            docs[rid] = _run_doc(
                settings, engine=name, combo=combo,
                model_kind=model_kinds[combo["model"]], snapshot=snapshot,
                provenance={**provenance, "protocol_version": protocol_version},
                launch_id=launch_id, created_by=created_by, owner_uid=owner_uid,
                session_count=n_requested,
            )
    for doc in docs.values():
        doc["preparation_id"] = launch_id
    docs[launch_id]["preparation"] = {
        "request": body.model_dump(mode="json"), "run_ids": list(docs),
        "requires_goal": requires_goal, "request_key": request_key, "attempt": 0,
    }
    services.repository.create_groups(docs)
    try:
        enqueue_preparation(services, launch_id)
    except Exception as exc:
        # The sweep recovers this committed launch if the queue did not receive the task.
        emit(logger, "preparation_enqueue_failed", logging.ERROR,
             eval_run_id=launch_id, error_code=ErrorCode.ENQUEUE_FAILED, exc=exc)
    return launch_id, [
        {"run_id": rid, **{field: doc[field] for field in ("engine", "combo_key", "status")}}
        for rid, doc in docs.items()
    ]


def validate_goals(sources, required):
    """Require a saved change goal for models whose evaluation uses one."""
    if required and any(not (src.change_goal or "").strip() for src in sources):
        raise RunInputError("A change goal is required for this evaluation.")


def duplicate_matches(services, keys):
    """Return saved active or completed matches for the given execution fingerprints."""
    return [match for key in dict.fromkeys(keys)
            for match in services.repository.find_duplicate_runs(key)]


def enqueue_preparation(services, launch_id: str, recovery: int | None = None):
    """Schedule worker preparation with a fresh task name when the watchdog retries it."""
    suffix = f"-recover-{recovery}" if recovery is not None else ""
    services.queue.enqueue(
        "prepare", {"launch_id": launch_id}, task_id=f"{launch_id}-prepare{suffix}",
    )


def rerun_saved(services, config, saved, body, created_by, owner_uid):
    """Queue one fresh run with the saved route and verified pinned sessions."""
    ref = InputRef.model_validate(saved["input"])
    name = saved["engine"]
    detection = task_of_engine(name) == DETECTION_TASK
    engine = Engine.load(DEFAULT_EVALUATION if detection else name)
    combo = saved["combo"]
    model_id = combo["model"]
    if not isinstance(model_id, str) or not model_id:
        raise ValueError("Invalid saved model ID.")
    model_kind = _model_kind_adapter.validate_python(saved["model_kind"])
    _check_pipeline_selection(name, engine, model_id, model_kind)

    sessions = pinned_sessions(services, ref, saved.get("sessions") or {})
    set_hash = session_set_hash(sessions)
    if set_hash != saved["session_set_hash"]:
        raise SavedInputUnavailable("The saved input sessions have changed. Create a new run.")
    snapshot = RouteSnapshot.model_validate(saved["route_snapshot"])
    provenance = {
        **_provenance(config.git_sha),
        "protocol_version": str(engine.protocol().version),
    }
    settings = dict(saved)
    if body is not None:
        settings.update(body.model_dump(exclude_unset=True))
    settings["name"] = run_name_for_environment(settings["name"], config.environment)
    launch_id = uuid4().hex
    doc = _run_doc(
        settings, engine=name, combo=combo, model_kind=model_kind, snapshot=snapshot,
        provenance=provenance, launch_id=launch_id, created_by=created_by, owner_uid=owner_uid,
        session_count=len(sessions),
    )
    doc.update(pinned_run_fields(doc, sessions, set_hash, session_entries(sessions)))
    return {"launch_id": launch_id, **_persist_run(services, doc)}
