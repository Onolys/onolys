"""Run documents (`sessions/{sid}/runs/{run_id}`) and their named operations."""

from datetime import datetime
from typing import Any

from onolys_engine import MAX_CHANGE_GOAL_CHARS, CodedSpan
from pydantic import BaseModel, Field

from onolys_api.external.firestore.doc import Doc, utcnow
from onolys_api.external.firestore.store import (
    Db,
    NotFoundError,
    child_ref,
    get_doc,
    query,
    update_doc,
)
from onolys_api.sessions.docs import create_child, session_ref
from onolys_api.sessions.models import SttInfo
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import (
    TASK_PENDING,
    TaskStatus,
)


class OutputValidationIssue(BaseModel):
    path: str
    message: str


class OutputValidation(BaseModel):
    attempts: int = Field(ge=1, le=2)
    first_issues: list[OutputValidationIssue] = Field(default_factory=list, max_length=10)


class RunDoc(Doc):
    change_goal: str = Field(max_length=MAX_CHANGE_GOAL_CHARS)
    clinician_speaker: str
    language: str
    transcript_sha256: str
    coded_span: CodedSpan | None = None
    uid: str
    session_id: str
    run_id: str
    n_runs: int = 1
    preset: str | None = None
    rating_id: str | None = None
    stt: SttInfo | None = None
    code_version: str = ""
    status: TaskStatus = TASK_PENDING
    attempts: int = 0
    stage: str | None = None
    started: datetime | None = None
    ended: datetime | None = None
    error: str | None = None
    run_info: dict[str, Any] | None = None
    validation: OutputValidation | None = None
    artifacts_prefix: str | None = None
    cap_date: str | None = None  # UTC day the cap slot was reserved on
    counted: bool = True  # False: run did not consume an eval slot (exempt first run)
    units: int = 1  # usage units charged when `counted` (= n_runs); a refund gives all back
    released: bool = False  # the cap slot was handed back: guards double release
    llm_started: bool = False  # the evaluation was called on some attempt: a unit is spent
    unit_kept: bool | None = None  # set on release: a unit of the limit stays spent (None: open)


def create_run(db: Db, uid: str, sid: str, run_id: str, run: RunDoc) -> None:
    if run.uid != uid:
        raise ValueError("document uid does not match the caller")
    ref = child_ref(db, session_ref(db, uid, sid), c.RUNS_COLLECTION, run_id)
    create_child(db, uid, sid, ref, run.to_store(), exclusive=True)


def get_run(db: Db, uid: str, sid: str, run_id: str) -> RunDoc:
    return get_doc(db, paths.child(sid, c.RUNS_COLLECTION, run_id), RunDoc, uid)


def update_run(db: Db, uid: str, sid: str, run_id: str, fields: dict[str, Any]) -> None:
    update_doc(db, paths.child(sid, c.RUNS_COLLECTION, run_id), fields, uid)


def list_runs(db: Db, uid: str, sid: str) -> list[RunDoc]:
    return sorted(
        query(db, paths.child_collection(sid, c.RUNS_COLLECTION), RunDoc, uid).items,
        key=lambda r: (r.started or utcnow(), r.run_id),
    )


def get_run_by_id(db: Db, uid: str, run_id: str) -> RunDoc:
    page = query(
        db, c.RUNS_COLLECTION, RunDoc, uid, group=True, where=(("run_id", "==", run_id),), limit=1
    )
    if not page.items:
        raise NotFoundError()
    return page.items[0]
