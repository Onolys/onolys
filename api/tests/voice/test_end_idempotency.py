"""End idempotency."""


import pytest
from helpers import session_requests
from helpers.session_requests import alice_headers, interview

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_second_end_returns_the_same_success(api, repo):
    iid = interview(repo, state="live")
    a = await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": False})
    b = await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": False})
    assert a.status_code == b.status_code == 200
    assert a.json() == b.json() and b.json()["state"] == "ended"
