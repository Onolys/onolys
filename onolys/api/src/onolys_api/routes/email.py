"""`/v1/auth/email/*`: verification and password-reset emails sent through our own sender.

PHI/PII-safe logs: `email_kind`, `outcome`, `provider_status` only; verify adds `uid_hash`,
reset logs no identifier. Never the address, the link or the action code.
"""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from onolys_api.auth.deps import AuthUser, current_user_unverified_ok
from onolys_api.email.service import (
    deliver_password_reset,
    deliver_verification,
    enqueue_password_reset,
)
from onolys_api.utils.errors import ERROR_RESPONSES

router = APIRouter(prefix="/auth/email", tags=["auth-email"], responses=ERROR_RESPONSES)

UnverifiedOkUser = Annotated[AuthUser, Depends(current_user_unverified_ok)]


class VerificationRequest(BaseModel):
    """An optional in-app destination to open after the signed-in user verifies."""
    model_config = ConfigDict(extra="forbid")

    next: str | None = Field(
        None, max_length=512, description="Optional in-app path to continue to after verifying."
    )


class ResetRequest(BaseModel):
    """The address to look up before sending a password reset link."""
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)


class Empty(BaseModel):
    """The acknowledgement body shared by both accepted email requests."""
    pass


@router.post(
    "/verification",
    operation_id="sendVerificationEmail",
    status_code=202,
    response_model=Empty,
    summary="Email the signed-in user a verification link (unverified tokens allowed)",
    description=(
        "Sends to the account's own address, never one from the request. An already verified "
        "account gets `202` and no email. "
        "`503 email_unavailable` when the email could not be sent."
    ),
)
def send_verification(request: Request, body: VerificationRequest, user: UnverifiedOkUser) -> Empty:
    """Send a verification link to the signed-in account if it still needs verification."""
    deliver_verification(request.app.state.auth_email(), user.uid, body.next)
    return Empty()


@router.post(
    "/password-reset",
    operation_id="sendPasswordResetEmail",
    status_code=202,
    response_model=Empty,
    summary="Email a password-reset link if the account exists (no auth)",
    description=(
        "Always `202 {}`: known, unknown, disabled and failed sends are "
        "indistinguishable, so account existence cannot be probed."
    ),
)
def send_password_reset(request: Request, body: ResetRequest, background: BackgroundTasks) -> Empty:
    """Accept an email address and keep the response identical regardless of lookup or delivery."""
    service = request.app.state.auth_email()
    fallback_key = enqueue_password_reset(
        request.app.state.queue, body.email,
        getattr(request.state, "request_id", None),
    )
    if fallback_key is not None:
        background.add_task(deliver_password_reset, service, body.email, fallback_key)
    return Empty()
