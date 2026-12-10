"""`GET /v1/usage`: eval + interview used/cap/resets_at for the UTC month."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.usage.allowance import Usage as MonthlyUsage
from onolys_api.utils.errors import ERROR_RESPONSES

router = APIRouter(prefix="/usage", tags=["usage"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


class Period(BaseModel):
    """An allowance window with its consumed amount and next reset time."""
    used: int
    cap: int
    resets_at: datetime


class KindUsage(BaseModel):
    """The monthly quota snapshot for one metered activity."""
    month: Period


class Usage(BaseModel):
    """The caller's separate monthly allowances for coding and practice interviews."""
    eval: KindUsage
    interview: KindUsage


@router.get("", operation_id="getUsage", response_model=Usage, summary="Usage and caps (UTC month)")
def get_usage(request: Request, user: User) -> Usage:
    """Check your monthly allowance, amount used and reset time for each metered activity."""
    usage = MonthlyUsage.view(request.app.state.db, request.app.state.settings, user.uid)
    return Usage(
        eval=KindUsage(month=Period.model_validate(usage.eval, from_attributes=True)),
        interview=KindUsage(month=Period.model_validate(usage.interview, from_attributes=True)),
    )
