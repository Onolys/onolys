"""Authentication with Identity Platform ID tokens.

Also the token verifiers other services reuse: `FirebaseVerifier` for ID tokens of any Firebase
project and `GoogleInvokerVerifier` for Google OIDC tokens sent by one service account.
"""

from onolys_api.auth.deps import Authenticator, AuthUser, current_user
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
]
