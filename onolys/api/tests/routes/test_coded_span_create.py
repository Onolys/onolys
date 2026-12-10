"""A coded span is checked when the session is created."""

import pytest
from helpers.api_session import auth_headers

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("span", [
    {"start_ms": 5000, "end_ms": 5000}, {"start_ms": 9000, "end_ms": 1000},
    {"start_turn": 3, "end_turn": 1}, {"start_ms": 0}, {"start_ms": 0, "end_ms": 1, "start_turn": 0, "end_turn": 1},
])
async def test_an_inverted_or_incomplete_coded_span_is_invalid_coded_span(client, span):
    r = await client.post("/v1/sessions", headers=auth_headers(), json={"coded_span": span})
    assert r.status_code == 422
    assert r.json()["details"][0]["code"] == "invalid_coded_span"


async def test_a_coded_span_over_the_limit_is_rejected_at_create(client):
    r = await client.post(
        "/v1/sessions", headers=auth_headers(),
        json={"coded_span": {"start_ms": 0, "end_ms": 25 * 60_000 + 1}},
    )
    assert (r.status_code, r.json()["details"][0]["code"]) == (422, "session_too_long")
