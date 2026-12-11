"""Access to uploads and eval runs for authenticated user requests."""

import re
from collections.abc import Mapping

from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.constants import DOC_ID_PATTERN
from onolys_eval_backend.errors import error


def valid_record_id(value: str) -> bool:
    """Check the document ID format before building a repository lookup."""
    return re.fullmatch(DOC_ID_PATTERN, value) is not None


def owned_by(record: Mapping | None, uid: str) -> bool:
    """Require an existing record and an authenticated ID matching its owner."""
    return bool(record and uid and record.get("owner_uid") == uid)


def owned_upload(repository, upload_id: str, uid: str) -> dict | None:
    """Find an upload only when its ID is valid and it belongs to the caller."""
    saved = repository.get_upload(upload_id) if valid_record_id(upload_id) else None
    return saved if owned_by(saved, uid) else None


def require_run(repository, run_id: str, uid: str, *, write: bool = False) -> dict:
    """Load a saved run for an allowlisted caller and require ownership for writes."""
    run = repository.get_run(run_id) if valid_record_id(run_id) else None
    if run is None or (write and not owned_by(run, uid)):
        error(ErrorCode.NOT_FOUND, detail="requested run is absent or unavailable to the caller")
    return run
