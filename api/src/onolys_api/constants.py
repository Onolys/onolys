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
FIRESTORE_PAGE_LIMIT = 50

# Persisted Firestore names and document ids.
USERS_COLLECTION = "users"
SESSIONS_COLLECTION = "sessions"
SESSION_STATUS_COLLECTION = "session_status"
RECORDINGS_COLLECTION = "recordings"
TRANSCRIPTS_COLLECTION = "transcripts"
RATINGS_COLLECTION = "ratings"
RUNS_COLLECTION = "runs"
REPORTS_COLLECTION = "reports"
API_KEYS_COLLECTION = "api_keys"
USAGE_COLLECTION = "usage"
INTERVIEWS_COLLECTION = "interviews"
IDEMPOTENCY_COLLECTION = "idempotency"
MAINTENANCE_COLLECTION = "_maintenance"
EMAIL_RATE_COLLECTION = "email_rate"
ACTIVE_SCAN_ID = "sweep_active_runs"
RATING_DRAFT_ID = "draft"
TRANSCRIPT_ID = "current"

# Existing object addresses; keep upload staging separate from committed session data.
SESSION_BLOB_PREFIX = "{uid}/{sid}/"
UPLOAD_BLOB_PREFIX = "uploads/{uid}/{sid}/"
AUDIO_BLOB_PREFIX = "{uid}/{sid}/audio/"
STAGING_BLOB_KEY = "uploads/{uid}/{sid}/{upload_id}"
ORIGINAL_BLOB_KEY = "{uid}/{sid}/audio/original.{fmt}"
CANONICAL_BLOB_KEY = "{uid}/{sid}/audio/canonical.flac"
TRANSCRIPT_BLOB_KEY = "{uid}/{sid}/transcript.json"
TRANSCRIPT_UPLOAD_BLOB_KEY = "{uid}/{sid}/transcripts/{transcript_id}.json"
REPORT_BLOB_KEY = "{uid}/{sid}/reports/{report_id}.json"
MAX_INLINE_BYTES = 500 * 1024

RUN_BLOB_PREFIX = "{uid}/{sid}/runs/{run_id}/"
ARTIFACT_BLOB_KEY = "{uid}/{sid}/runs/{run_id}/{name}.json"

# Usage quotas and their refusal states.

# Kind -> usage-doc counter field. `runs` is the stored eval count.
KIND_FIELD = {"eval": "runs", "interview": "interviews"}
_CANCEL_EARLY = frozenset({"created", "uploading", "upload_incomplete", "validating"})
CANCELLABLE_STATES = _CANCEL_EARLY | {"transcribing", "awaiting_input", "running"}
# Run-start refusals and the session error code held first runs expose.
START_OUTCOME = {"day_cap": "daily_cap", "concurrent": "concurrent"}
HELD_ERROR_CODE = {
    "daily_cap": "daily_cap_reached",
    "concurrent": "concurrent_runs",
}
DAILY_MESSAGE = "Daily run limit reached."
CONCURRENT_MESSAGE = "Too many runs in progress."
INTERVIEW_DAILY_MESSAGE = "Daily AI interview limit reached."
