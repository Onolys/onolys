"""GET /v1/me against the Firestore and Auth emulators."""

import logging

from helpers.auth import bearer, emulator_token

from onolys_api.flags import service as flag_service
from onolys_api.utils.constants import FEATURE_FLAGS_COLLECTION

PATH = "/v1/me"


def put_flag(app, data, name="ai_interview"):
    """Write the flag doc before the app's first read (each test builds a fresh app)."""
    app.state.db.client.collection(FEATURE_FLAGS_COLLECTION).document(name).set(data)


def alice_headers():
    return bearer(emulator_token("alice"))


def alice_email():
    import hashlib

    return hashlib.sha256(b"alice").hexdigest() + "@example.org"


async def test_requires_auth(client):
    assert (await client.get(PATH)).status_code == 401
    assert (await client.get(PATH, headers=bearer("nope"))).status_code == 401


async def test_defaults_without_a_doc(client):
    r = await client.get(PATH, headers=alice_headers())
    assert r.status_code == 200
    assert r.json() == {"flags": {"ai_interview": True}}


async def test_reflects_global_off(app, client):
    put_flag(app, {"enabled": False})
    r = await client.get(PATH, headers=alice_headers())
    assert r.json() == {"flags": {"ai_interview": False}}


async def test_users_on_entry_beats_global_off(app, client):
    put_flag(app, {"enabled": False, "users_on": [alice_email().upper()]})
    assert (await client.get(PATH, headers=alice_headers())).json()["flags"] == {
        "ai_interview": True
    }
    # another verified user is still off
    assert (await client.get(PATH, headers=bearer(emulator_token("bob")))).json()["flags"] == {
        "ai_interview": False
    }


async def test_users_off_entry_beats_global_on(app, client):
    put_flag(app, {"enabled": True, "users_off": [alice_email()]})
    assert (await client.get(PATH, headers=alice_headers())).json()["flags"] == {
        "ai_interview": False
    }
    assert (await client.get(PATH, headers=bearer(emulator_token("bob")))).json()["flags"] == {
        "ai_interview": True
    }


async def test_unverified_user_gets_global_only_never_an_override(app, client, auth_emulator):
    unverified = bearer(auth_emulator.token("u1"))
    put_flag(app, {"enabled": False, "users_on": [auth_emulator.email("u1")]})
    r = await client.get(PATH, headers=unverified)
    assert r.status_code == 200  # accepted, unlike the gated routes
    assert r.json() == {"flags": {"ai_interview": False}}  # the users_on entry is ignored
    put_flag(app, {"enabled": True, "users_off": [auth_emulator.email("u1")]})
    app.state.flags = flag_service.FlagService(app.state.db)  # drop the cached doc
    assert (await client.get(PATH, headers=unverified)).json() == {"flags": {"ai_interview": True}}


async def test_unreadable_flag_is_the_default_not_a_5xx(app, client, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("firestore down")

    monkeypatch.setattr(flag_service, "get_unowned_doc", broken)
    caplog.set_level(logging.WARNING)
    r = await client.get(PATH, headers=alice_headers())
    assert r.status_code == 200
    assert r.json() == {"flags": {"ai_interview": True}}
    assert alice_email() not in caplog.text


async def test_response_lists_every_registered_flag(client):
    from onolys_api.utils.constants import FLAG_DEFAULTS

    body = (await client.get(PATH, headers=alice_headers())).json()
    assert set(body) == {"flags"}
    assert body["flags"].keys() == FLAG_DEFAULTS.keys()
