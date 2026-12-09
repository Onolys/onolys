"""Eval user gate, as ASGI middleware.

Checks an Identity Platform ID token (eval's own project, onolys-eval) against
`ALLOWED_EMAILS`.

Never logs the token or the email.
"""

import asyncio
import json
import logging
from typing import Any, Protocol

from onolys_api.external.firebase_auth.verify import EmailNotVerified, InvalidToken
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError

from onolys_eval_backend.logs import emit

log = logging.getLogger("onolys_eval_backend.allowlist")


class ClaimsVerifier(Protocol):
    """The identity provider contract used by the email gate."""

    def verify_claims(self, token: str) -> dict[str, Any]:
        """Validate the ID token and supply the authenticated identity claims."""
        ...


async def deny(send, status: int, code: str, message: str) -> None:
    """Send the JSON error directly, with a Bearer challenge on 401 responses."""
    body = json.dumps({"error": {"code": code, "message": message}}).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
    ]
    if status == 401:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def bearer_token(scope) -> str | None:
    """Extract credentials from a Bearer authorization header, if present."""
    for k, v in scope["headers"]:
        if k == b"authorization":
            parts = v.decode("latin-1").split(None, 1)
            if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
                return parts[1].strip()
            return None
    return None


class AllowlistMiddleware:
    """Admit requests from verified email addresses on the eval allowlist."""

    def __init__(self, app, verifier: ClaimsVerifier, allowed_emails: frozenset[str]) -> None:
        if not allowed_emails:
            raise ValueError("allowlist is empty: refusing to start")
        self.app = app
        self.verifier = verifier
        self.allowed = frozenset(e.strip().lower() for e in allowed_emails)

    async def __call__(self, scope, receive, send):
        """Pass through startup and preflight, and attach the verified user's identity."""
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        # Preflight is answered by the CORS layer; it carries no credentials.
        if scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        token = bearer_token(scope)
        if token is None:
            return await deny(send, 401, ErrorCode.UNAUTHENTICATED.code, "Authentication required.")
        try:
            claims = await asyncio.to_thread(self.verifier.verify_claims, token)
        except EmailNotVerified:
            emit(log, "eval_auth_denied", error_code=ErrorCode.EMAIL_UNVERIFIED.code)
            return await deny(send, 403, ErrorCode.EMAIL_UNVERIFIED.code, "Not allowed.")
        except InvalidToken:
            emit(log, "eval_auth_denied", error_code=ErrorCode.UNAUTHENTICATED.code)
            return await deny(send, 401, ErrorCode.UNAUTHENTICATED.code, "Authentication required.")
        except ApiError:  # the verifier raises only 503, when the signing keys are unreachable
            emit(
                log, "eval_auth_unavailable", logging.WARNING,
                error_code=ErrorCode.UPSTREAM_UNAVAILABLE.code,
            )
            return await deny(
                send, 503, ErrorCode.UPSTREAM_UNAVAILABLE.code, "Service temporarily unavailable."
            )
        uid = claims.get("sub")
        if not isinstance(uid, str) or not uid.strip():
            return await deny(send, 401, ErrorCode.UNAUTHENTICATED.code, "Authentication required.")
        email = claims.get("email")
        if not isinstance(email, str) or not email:
            emit(log, "eval_auth_denied", error_code=ErrorCode.EMAIL_UNVERIFIED.code)
            return await deny(send, 403, ErrorCode.EMAIL_UNVERIFIED.code, "Not allowed.")
        email = email.strip().lower()
        if email not in self.allowed:
            emit(log, "eval_auth_denied", error_code="not_allowlisted")
            return await deny(send, 403, "not_allowlisted", "Not allowed.")
        scope.setdefault("state", {}).update(user_uid=uid, user_email=email)
        await self.app(scope, receive, send)
