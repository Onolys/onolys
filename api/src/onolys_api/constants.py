"""Shared API configuration and behavior constants."""

from pathlib import Path

ENVS = ("local", "test", "staging", "prod")
SERVICE_MODES = ("api", "worker", "combined", "voice")
ADAPTER_KINDS = ("stub", "real")
AUTH_MODES = ("fake", "idp")
LOCAL_ENVS = ("local", "test")
# Keep in sync with the web action handler and docs/reference/web-email-actions.md.
APP_HOSTS = frozenset({
    "app.onolys.com", "onolys-app.web.app", "onolys-staging-app.web.app",
})


# Package-relative defaults also work in the installed API wheel and Docker image.
CONFIG_ROOT = Path(__file__).resolve().parent

# User-visible retries of a transient failure; not environment-configurable.
MAX_SESSION_RETRIES = 3

# Native Firestore commit attempts before retrying an aborted transaction.
FIRESTORE_TRANSACTION_ATTEMPTS = 5
