"""Authentication: Identity Platform ID tokens or `X-API-Key`, both resolving to a uid.

Also the token verifiers other services reuse: `FirebaseVerifier` for ID tokens of any Firebase
project and `GoogleInvokerVerifier` for Google OIDC tokens sent by one service account.
"""

from onolys_api.auth.deps import Authenticator, AuthUser, current_user, current_user_token_only
from onolys_api.auth.verify import (
    EmailNotVerified,
    FirebaseVerifier,
    GoogleInvokerVerifier,
    InvalidToken,
)

__all__ = [
    "AuthUser",
    "Authenticator",
    "EmailNotVerified",
    "FirebaseVerifier",
    "GoogleInvokerVerifier",
    "InvalidToken",
    "current_user",
    "current_user_token_only",
]
