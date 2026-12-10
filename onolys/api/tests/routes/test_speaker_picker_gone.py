"""Rule 16 guard: the speaker-picker endpoints were removed and stay gone."""

import pytest
from helpers.api_session import auth_headers, create, document, seed_transcribed

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("method,path", [("get", ("speakers",)), ("post", ("speakers", "confirm"))])
async def test_speaker_picker_endpoints_are_gone(client, app, method, path):
    sid = await create(client)
    seed_transcribed(app, sid, document())
    kwargs = {"json": {"clinician_speaker": "Therapist"}} if method == "post" else {}
    r = await getattr(client, method)(
        f"/v1/sessions/{sid}/{'/'.join(path)}", headers=auth_headers(), **kwargs
    )
    assert r.status_code in (404, 405)
