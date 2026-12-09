"""Auth-email request handling keeps delivery decisions outside HTTP routes."""

import json
import logging
from unittest.mock import Mock

import pytest
from helpers.logging import render

from onolys_api.email.service import deliver_verification, enqueue_password_reset
from onolys_api.external.email.firebase_links import AuthAccount
from onolys_api.tasks.handlers import task_name
from onolys_api.utils.error_codes import AdapterCode
from onolys_api.utils.errors import AdapterError, ApiError


@pytest.mark.parametrize("stage", ["require_configured", "get_account", "send_verification"])
@pytest.mark.parametrize("adapter_error", [False, True])
def test_verification_delivery_failures_keep_public_error_and_private_logs(
    stage, adapter_error, caplog,
):
    service = Mock()
    service.get_account.return_value = AuthAccount("private@example.org", False, False)
    error = AdapterError(AdapterCode.EMAIL_UNCONFIGURED) if adapter_error else RuntimeError("private")
    error.provider_status = 503
    getattr(service, stage).side_effect = error
    with caplog.at_level(logging.INFO), pytest.raises(ApiError) as caught:
        deliver_verification(service, "owner", "/sessions")
    assert caught.value.status == 503
    assert caught.value.details == [
        {"code": "email_unavailable", "message": "Email is temporarily unavailable."}
    ]
    events = [json.loads(render(r)) for r in caplog.records if r.name == "onolys_api.events"]
    (event,) = events
    assert event["email_kind"] == "verify" and event["uid_hash"]
    assert event["outcome"] == ("unconfigured" if adapter_error else "send_failed")
    assert event["exc_class"] == type(error).__name__
    assert ("provider_status" in event) == adapter_error
    if adapter_error:
        assert event["provider_status"] == 503
    assert "private" not in json.dumps(event)


def test_ambiguous_reset_enqueue_returns_the_original_key_for_fallback():
    queue = Mock()
    queue.enqueue.side_effect = RuntimeError("queue down after accepting")
    fallback_key = enqueue_password_reset(queue, "private@example.org", "request-id")
    payload = queue.enqueue.call_args.args[0]
    assert fallback_key == task_name(payload)
    assert payload.request_id == "request-id"
