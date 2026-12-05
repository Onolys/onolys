"""The speaker picker endpoints are gone: the clinician is detected, never confirmed by hand."""

import pytest
from helpers import session_requests
from helpers.session_requests import alice_headers, new_session, put_txt

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


@pytest.mark.parametrize("method,path", [("get", ("speakers",)), ("post", ("speakers", "confirm"))])
async def test_speaker_picker_endpoints_are_gone(api, method, path):
    sid = await new_session(api)
    assert (await put_txt(api, sid)).status_code == 202
    kwargs = {"json": {"clinician_speaker": "Therapist"}} if method == "post" else {}
    r = await getattr(api, method)(f"/v1/sessions/{sid}/{'/'.join(path)}", headers=alice_headers(), **kwargs)
    assert r.status_code in (404, 405)
