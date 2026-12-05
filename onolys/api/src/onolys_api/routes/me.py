"""`GET /v1/me`: what is switched on for the caller."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from onolys_api.flags.deps import current_flags
from onolys_api.flags.models import MeFlags
from onolys_api.utils.errors import ERROR_RESPONSES

router = APIRouter(prefix="/me", tags=["me"], responses=ERROR_RESPONSES)


class Me(BaseModel):
    """The signed-in caller's view of the service."""
    flags: MeFlags


@router.get(
    "", operation_id="getMe", response_model=Me,
    summary="Which optional features are on for you",
    description=(
        "Every feature flag with the caller's resolved value. Also answers for a user whose "
        "email is not verified yet (global and default values only), and never fails because "
        "a flag could not be read: the default applies."
    ),
)  # fmt: skip
def get_me(flags: Annotated[MeFlags, Depends(current_flags)]) -> Me:
    """Check which optional features are available before showing them."""
    return Me(flags=flags)
