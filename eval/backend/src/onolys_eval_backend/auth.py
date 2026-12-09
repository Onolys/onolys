"""Separate Firebase user and Google service-account OIDC trust boundaries."""

import asyncio
from typing import Protocol

from onolys_api.external.firebase_auth.verify import (
    FirebaseVerifier,
    GoogleInvokerVerifier,
    InvalidToken,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError

from onolys_eval_backend.allowlist import AllowlistMiddleware, ClaimsVerifier, bearer_token, deny
from onolys_eval_backend.config import EvalConfig


class TokenVerifier(Protocol):
    """The identity contract for authenticating Cloud Tasks callers."""

    def verify(self, token: str) -> str:
        """Validate the task credential and return the authenticated caller identity."""
        ...


class EvalAuthMiddleware:
    """Only the exact /tasks/ namespace uses the task identity gate."""

    def __init__(
        self,
        app,
        config: EvalConfig,
        verifier: ClaimsVerifier | None = None,
        task_verifier: TokenVerifier | None = None,
    ) -> None:
        self.app = app
        self.users = AllowlistMiddleware(
            app, verifier or FirebaseVerifier(config.auth_project), config.allowed_emails
        )
        self.task_verifier = task_verifier or GoogleInvokerVerifier(
            config.task_audience, config.tasks_sa
        )

    async def __call__(self, scope, receive, send):
        """Check Google OIDC for task calls and send other traffic to the user gate."""
        if scope["type"] != "http" or not scope["path"].startswith("/tasks/"):
            return await self.users(scope, receive, send)
        # Cloud Tasks request headers are metadata, never proof of caller identity.
        token = bearer_token(scope)
        if token is None:
            return await deny(send, 401, ErrorCode.UNAUTHENTICATED.code, "Authentication required.")
        try:
            await asyncio.to_thread(self.task_verifier.verify, token)
        except InvalidToken:
            return await deny(send, 401, ErrorCode.UNAUTHENTICATED.code, "Authentication required.")
        except ApiError:  # the verifier raises only 503, when Google's certificates are down
            return await deny(
                send, 503, ErrorCode.UPSTREAM_UNAVAILABLE.code, "Service temporarily unavailable."
            )
        return await self.app(scope, receive, send)
