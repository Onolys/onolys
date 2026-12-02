"""`GET /v1/usage`: eval + interview used/cap/resets_at for the UTC day."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.usage import limits as caps
from onolys_api.usage.limits import Usage
from onolys_api.utils.errors import ERROR_RESPONSES

router = APIRouter(prefix="/usage", tags=["usage"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


@router.get("", operation_id="getUsage", response_model=Usage, summary="Usage and caps (UTC day)")
def get_usage(request: Request, user: User) -> Usage:
    return caps.usage_view(request.app.state.db, request.app.state.settings, user.uid)
