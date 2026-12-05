"""Provider credit and quota failures, built from the vendors' own exception classes.

OpenAI shapes come from `openai.RateLimitError` run through LiteLLM's own exception mapping,
with the JSON bodies OpenAI documents. The Anthropic body is a TEMPORARY placeholder: the
message text is the remembered "credit balance is too low" wording, not a captured payload.
Replace it with the real body once the owner reports one.
"""

import httpx
import litellm
import openai
from litellm.litellm_core_utils.exception_mapping_utils import exception_type

_REQUEST = httpx.Request("POST", "https://provider.test/v1/chat")

OPENAI_QUOTA_BODY = {
    "message": "You exceeded your current quota, please check your plan and billing details.",
    "type": "insufficient_quota",
    "param": None,
    "code": "insufficient_quota",
}
OPENAI_RATE_LIMIT_BODY = {
    "message": "Rate limit reached for gpt-4o in organization org-x on requests per min.",
    "type": "requests",
    "param": None,
    "code": "rate_limit_exceeded",
}
# TEMPORARY placeholder, see the module docstring.
ANTHROPIC_CREDIT_BODY = {
    "type": "error",
    "error": {
        "type": "invalid_request_error",
        "message": (
            "Your credit balance is too low to access the Anthropic API. "
            "Please go to Plans & Billing to upgrade or purchase credits."
        ),
    },
}
ANTHROPIC_BAD_REQUEST_BODY = {
    "type": "error",
    "error": {"type": "invalid_request_error", "message": "max_tokens: field required"},
}


def _response(status: int, body: dict) -> httpx.Response:
    return httpx.Response(status, json=body, request=_REQUEST)


def _mapped(original: Exception, provider: str, model: str) -> Exception:
    """The exception LiteLLM raises for a provider SDK exception."""
    try:
        exception_type(
            model=model,
            original_exception=original,
            custom_llm_provider=provider,
            completion_kwargs={},
            extra_kwargs={},
        )
    except Exception as mapped:
        return mapped
    raise AssertionError("LiteLLM did not map the exception")


def openai_insufficient_quota() -> Exception:
    resp = _response(429, {"error": OPENAI_QUOTA_BODY})
    original = openai.RateLimitError(OPENAI_QUOTA_BODY["message"], response=resp, body=OPENAI_QUOTA_BODY)
    return _mapped(original, "openai", "gpt-4o")


def openai_rate_limit() -> Exception:
    resp = _response(429, {"error": OPENAI_RATE_LIMIT_BODY})
    original = openai.RateLimitError(
        OPENAI_RATE_LIMIT_BODY["message"], response=resp, body=OPENAI_RATE_LIMIT_BODY
    )
    return _mapped(original, "openai", "gpt-4o")


def openai_insufficient_quota_without_body() -> Exception:
    """LiteLLM exception whose `body` was dropped; only `response.json()` carries the code."""
    return litellm.RateLimitError(
        "quota", "openai", "gpt-4o", response=_response(429, {"error": OPENAI_QUOTA_BODY})
    )


def anthropic_credit_balance_low() -> Exception:
    message = "AnthropicException - " + str(ANTHROPIC_CREDIT_BODY)
    return litellm.BadRequestError(
        message, "claude-sonnet", "anthropic", response=_response(400, ANTHROPIC_CREDIT_BODY)
    )


def anthropic_bad_request() -> Exception:
    message = "AnthropicException - " + str(ANTHROPIC_BAD_REQUEST_BODY)
    return litellm.BadRequestError(
        message, "claude-sonnet", "anthropic", response=_response(400, ANTHROPIC_BAD_REQUEST_BODY)
    )


def payment_required() -> Exception:
    """HTTP 402 from a provider; LiteLLM has no 402 class, so it surfaces as a generic API error."""
    return litellm.APIError(
        402, "Payment Required", "openrouter", "m", request=_REQUEST,
    )
