"""Persist draft and final rating cards, then reconsider the first-run gate."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from onolys_api.external.cloud_tasks.queue import TaskQueue
from onolys_api.external.firestore.store import Db
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.rating import docs as rating_docs
from onolys_api.rating.docs import RatingDoc, RatingDraftDoc
from onolys_api.rating.validate import Issue, is_no_rating, validate_rating
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions.lifecycle import owned_open
from onolys_api.sessions.state import has_final_report, invalid_state, rating_final, transition_plan
from onolys_api.utils import paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    RATING_MAX_ISSUES,
    RATING_SCHEMA_VERSION,
    RATINGS_COLLECTION,
    SESSION_CANCELLED,
    SESSION_REPORT_READY,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError, ErrorDetail, error_detail


def _invalid(issues: list[Issue]) -> ApiError:
    """422 `rating_invalid`: one detail per issue code in the response; the logged `detail` names
    known card paths and counts unrecognised keys."""
    found = sorted({(i.path, i.code) for i in issues})[:RATING_MAX_ISSUES]
    details: list[ErrorDetail] = [
        error_detail(ErrorCode.RATING_INVALID, issue=code)
        for code in dict.fromkeys(c for _, c in found)
    ]
    # Unknown paths can contain user text, so log only their count.
    named = [f"{path or '$'}: {code}" for path, code in found if code != "unknown_key"]
    unknown = sum(code == "unknown_key" for _, code in found)
    if unknown:
        named.append(f"{unknown} unknown_key")
    where = "; ".join(named)
    return ApiError(
        ErrorCode.RATING_INVALID, details=details, detail=f"invalid rating card: {where}"
    )


def save_rating(
    db: Db, queue: TaskQueue, settings: Settings, uid: str, sid: str,
    card: dict[str, Any], *, final: bool, no_rating: bool = False,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Autosave a draft, or atomically commit the final revision before the first-run hook."""
    session = owned_open(db, uid, sid)
    if session.state == SESSION_CANCELLED:
        raise invalid_state()  # terminal; GET /rating still reads
    now = datetime.now(UTC)
    if not final:
        if issues := validate_rating(card, final=False):
            raise _invalid(issues)
        rating_docs.put_rating_draft(db, uid, sid, RatingDraftDoc(card=card, updated_at=now))
        return dict(final=False, updated_at=now)

    if (
        session.first_run_id
        or session.rating_submitted
        or has_final_report(db, uid, sid, session.state)
    ):
        raise rating_final()  # The goal is locked when the first run starts.
    if issues := validate_rating(card, final=True):
        raise _invalid(issues)
    no_rating = no_rating or is_no_rating(card)
    rating_id = uuid4().hex
    revision = RatingDoc(
        card=card,
        no_rating=no_rating,
        has_rating=not no_rating,
        schema_version=RATING_SCHEMA_VERSION,
        created_at=now,
    )

    def _not_final(s) -> None:  # in the transaction: the loser of two racing submits gets 409
        if (
            s.first_run_id
            or s.rating_submitted
            or s.state == SESSION_REPORT_READY
            or s.latest_report_version
        ):
            raise rating_final()

    # ONE transaction: the final-check, the revision and the flags commit together.
    sessions_lifecycle.transition_session(db,
        uid, sid,
        transition_plan(
            flags={"rating_submitted": True, "has_rating": not no_rating},
            extra_fields={"change_goal": card["change_goal"]},
            guard=_not_final,
        ),
        children=((paths.relative_child(RATINGS_COLLECTION, rating_id),
                   revision.to_store(), True),),
    )  # fmt: skip
    maybe_start_first_run(db, queue, uid, sid, settings, request_id)
    return dict(
        final=True, rating_id=rating_id, no_rating=no_rating, has_rating=not no_rating,
        updated_at=now,
    )  # fmt: skip


def read_rating(
    db: Db, uid: str, sid: str,
) -> tuple[RatingDoc | None, RatingDraftDoc | None]:
    """Read the latest final and only a draft newer than that revision."""
    owned_open(db, uid, sid)
    final = rating_docs.latest_rating(db, uid, sid)
    draft = rating_docs.get_rating_draft(db, uid, sid)
    if draft is not None and final is not None and draft.updated_at <= final.created_at:
        draft = None
    return final, draft
