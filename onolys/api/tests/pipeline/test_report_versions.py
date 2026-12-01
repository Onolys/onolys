"""Report versions."""


import pytest
from helpers import session_requests
from helpers.session_requests import alice_headers, new_session

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


@pytest.mark.parametrize("version", ["99999999999999999999999", "9223372036854775808", "0", "-1"])
async def test_report_version_is_bounded(api, repo, version):
    sid = await new_session(api)
    r = await api.get(f"/v1/sessions/{sid}/reports/{version}", headers=alice_headers())
    assert r.status_code == 422, r.text
