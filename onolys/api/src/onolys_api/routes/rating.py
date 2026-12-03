"""`/v1/sessions/{id}/rating`: the in-app rating card. Firestore only, no parsing.

`final=false` validates and overwrites the single draft doc without starting a run.
`final=true` is refused (409 `rating_final`) once a run started, a rating was submitted
or a report exists; otherwise it validates the card and writes a new revision
`ratings/{rating_id}`, copies `change_goal` to the session, sets
`rating_submitted`/`has_rating`, mirrors them to `session_status` and calls the first-run
hook. Allowed in every state but `deleting` (404).
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.rating import cards
from onolys_api.utils.errors import ERROR_RESPONSES
from onolys_api.utils.ids import ResourceId

router = APIRouter(prefix="/sessions/{id}/rating", tags=["rating"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


class RatingRequest(BaseModel):
    """A self-rating card for autosave or final submission, including an explicit skip."""
    model_config = ConfigDict(extra="forbid")

    final: bool = Field(description="`false` autosaves the draft; `true` submits a new revision")
    no_rating: bool = Field(False, description='With `final`: submit as a "no rating" revision')
    card: dict[str, Any] = Field(description="The rating card (`rating.schema.json`)")


class RatingSaved(BaseModel):
    """Acknowledgement of a draft save or a revision the caller has finalized."""
    final: bool
    rating_id: str | None = None
    no_rating: bool | None = None
    has_rating: bool | None = None
    updated_at: datetime


class FinalRating(BaseModel):
    """The stored revision of the submitted card, which may record an explicit skip."""
    rating_id: str
    no_rating: bool
    card: dict[str, Any]


class DraftRating(BaseModel):
    """A working copy that autosave can replace as the caller edits the card."""
    card: dict[str, Any]
    updated_at: datetime


class RatingView(BaseModel):
    """The latest submitted card, if any. A draft can be included before the first submission
    or when it is newer than the latest submitted card."""
    final: FinalRating | None = None
    draft: DraftRating | None = Field(
        None,
        description=(
            "Included before the first submission or when newer than the latest submitted card"
        ),
    )


@router.put(
    "",
    operation_id="putRating",
    status_code=202,
    response_model=RatingSaved,
    summary="Save the rating card (draft autosave or final revision)",
    description=(
        "`final=false`: overwrites the draft; the shape and size limits are checked (an unset "
        "`change_goal` is fine) and nothing else changes. `final=true`: validates the card "
        "(`change_goal` required), writes a new revision "
        "and sets `rating_submitted`/`has_rating`; `no_rating=true`, or a card with no scores, "
        'counts or notes, is a "no rating" revision (`has_rating=false`). Over 1,000 chars per '
        "reason/note/example or 3,000 for `notes` is 422 `rating_invalid`. Allowed in every state "
        "but `deleting` (404) and `cancelled` (409 `invalid_state`); a final card is refused "
        "with 409 `rating_final` once a rating was submitted (or a report exists): the "
        "rating is final, only drafts stay open. A final card may start the first run."
    ),
)
def put_rating(id: ResourceId, body: RatingRequest, request: Request, user: User) -> RatingSaved:
    """Autosave a working card or submit a final revision that may start the first run."""
    saved = cards.save_rating(
        request.app.state.db, request.app.state.queue,
        request.app.state.settings, user.uid, id, body.card,
        final=body.final, no_rating=body.no_rating,
        request_id=getattr(request.state, "request_id", None),
    )
    return RatingSaved(**saved)


@router.get(
    "",
    operation_id="getRating",
    response_model=RatingView,
    summary="Load the latest submitted card and any current draft",
)
def get_rating(id: ResourceId, request: Request, user: User) -> RatingView:
    """Load the latest submitted card, if any, and include a draft before the first submission
    or when it is newer than the latest submitted card."""
    final, draft = cards.read_rating(request.app.state.db, user.uid, id)
    view = RatingView()
    if final is not None:
        view.final = FinalRating(rating_id=final.id, no_rating=final.no_rating, card=final.card)
    if draft is not None:
        view.draft = DraftRating(card=draft.card, updated_at=draft.updated_at)
    return view
