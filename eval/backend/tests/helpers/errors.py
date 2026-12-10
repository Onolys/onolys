"""Assertions for eval's registry error bodies."""

from onolys_api.utils.error_codes import ErrorCode


def assert_registry_error(response, code: ErrorCode, **extra):
    """The status and body are exactly the registry's; `extra` is structured data (`matches`)."""
    assert response.status_code == code.http_status, response.text
    assert response.json() == {"error": {"code": code.code, "message": code.message, **extra}}
