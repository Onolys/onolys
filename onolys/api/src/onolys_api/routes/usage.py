"""`GET /v1/usage`: eval + interview used/cap/resets_at for the UTC day."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.usage import limits as caps
from onolys_api.utils.errors import ERROR_RESPONSES

router = APIRouter(prefix="/usage", tags=["usage"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


class Period(BaseModel):
    used: int
    cap: int
    resets_at: datetime


class KindUsage(BaseModel):
    day: Period


class Usage(BaseModel):
    eval: KindUsage
    interview: KindUsage


@router.get("", operation_id="getUsage", response_model=Usage, summary="Usage and caps (UTC day)")
def get_usage(request: Request, user: User) -> Usage:
    usage = caps.usage_view(request.app.state.db, request.app.state.settings, user.uid)
    return Usage(
        eval=KindUsage(day=Period.model_validate(usage.eval, from_attributes=True)),
        interview=KindUsage(day=Period.model_validate(usage.interview, from_attributes=True)),
    )
