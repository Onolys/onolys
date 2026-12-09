"""Compare read failures and the registry code they map to."""

from onolys_api.utils.error_codes import ErrorCode


class GoldHashMismatch(ValueError):
    """Stored gold does not match the group's pinned content hash."""


class ReadLimitExceeded(ValueError):
    """The group exceeds the configured bounded compare input size."""


class CompareError(Exception):
    """A compare read that cannot be served; `code` maps to the HTTP error, `detail` is logged."""
    def __init__(self, code: ErrorCode, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail
