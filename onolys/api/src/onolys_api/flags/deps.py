"""FastAPI dependencies: gate a route on a flag and resolve the caller's flags."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from onolys_api.auth.deps import AuthUser, current_user, current_user_unverified_ok
from onolys_api.flags.models import MeFlags
from onolys_api.flags.service import FlagService
from onolys_api.utils.constants import FlagName
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError


def flag_service(request: Request) -> FlagService:
    """The process-wide service built in `create_app`."""
    return request.app.state.flags


def require_flag(name: FlagName) -> Callable[..., None]:
    """Dependency factory: 403 `feature_disabled` unless the flag is on for the caller.

    Built on `current_user`, so a missing token (401) or an unverified email comes first. The body
    names neither the flag nor the caller's email.
    """

    def check(
        user: Annotated[AuthUser, Depends(current_user)],
        flags: Annotated[FlagService, Depends(flag_service)],
    ) -> None:
        if not flags.evaluate(name, user.email):
            raise ApiError.of(403, ErrorCode.FEATURE_DISABLED)

    return check


def current_flags(
    user: Annotated[AuthUser, Depends(current_user_unverified_ok)],
    flags: Annotated[FlagService, Depends(flag_service)],
) -> MeFlags:
    """Every registered flag for the caller; unverified callers get global and default values."""
    return MeFlags(**flags.resolve_all(user.email))
