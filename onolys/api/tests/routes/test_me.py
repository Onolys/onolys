"""GET /v1/me against the Firestore and Auth emulators."""

import logging

from helpers.auth import bearer, email_for, emulator_token
from helpers.flags import put_flag, reset_flag_cache

from onolys_api.flags import service as flag_service
from onolys_api.utils.constants import FLAG_NAMES

PATH = "/v1/me"
ALL_ON = {"ai_interview": True, "app_access": True, "coding_miti": True}
ALL_OFF = {name: False for name in ALL_ON}


def alice_headers():
    return bearer(emulator_token("alice"))


async def test_requires_auth(client):
    assert (await client.get(PATH)).status_code == 401
    assert (await client.get(PATH, headers=bearer("nope"))).status_code == 401


async def test_fixture_seeds_every_flag_on(client):
    r = await client.get(PATH, headers=alice_headers())
    assert r.status_code == 200
    assert r.json() == {"flags": ALL_ON}


async def test_every_flag_is_off_without_a_doc(app, client):
    for name in FLAG_NAMES:
        app.state.db.client.collection("feature_flags").document(name).delete()
    reset_flag_cache(app)
    r = await client.get(PATH, headers=alice_headers())
    assert r.status_code == 200
    assert r.json() == {"flags": ALL_OFF}


async def test_reflects_global_off(app, client):
    put_flag(app, {"enabled": False}, "coding_miti", reset_cache=True)
    r = await client.get(PATH, headers=alice_headers())
    assert r.json() == {"flags": {**ALL_ON, "coding_miti": False}}


async def test_member_of_lists_who_is_on(app, client):
    put_flag(app, {"enabled": True, "memberOf": [email_for("alice").upper()]}, "app_access")
    reset_flag_cache(app)
    assert (await client.get(PATH, headers=alice_headers())).json()["flags"]["app_access"] is True
    # another verified user is off
    bob = bearer(emulator_token("bob"))
    assert (await client.get(PATH, headers=bob)).json()["flags"]["app_access"] is False


async def test_member_of_is_ignored_unless_enabled(app, client):
    put_flag(app, {"enabled": False, "memberOf": [email_for("alice")]}, "app_access")
    reset_flag_cache(app)
    assert (await client.get(PATH, headers=alice_headers())).json()["flags"]["app_access"] is False


async def test_legacy_override_fields_are_not_honored(app, client):
    put_flag(app, {"users_on": [email_for("alice")]}, "ai_interview", reset_cache=True)
    assert (await client.get(PATH, headers=alice_headers())).json()["flags"]["ai_interview"] is False


async def test_unverified_user_never_matches_a_member_of_list(app, client, auth_emulator):
    unverified = bearer(auth_emulator.token("u1"))
    put_flag(app, {"enabled": True, "memberOf": [auth_emulator.email("u1")]}, "app_access")
    reset_flag_cache(app)
    r = await client.get(PATH, headers=unverified)
    assert r.status_code == 200  # accepted, unlike the gated routes
    assert r.json()["flags"]["app_access"] is False  # no verified email, so no list match
    assert r.json()["flags"]["ai_interview"] is True  # a list-free flag is on for everyone


async def test_unreadable_flag_is_off_not_a_5xx(client, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("firestore down")

    monkeypatch.setattr(flag_service, "get_unowned_doc", broken)
    caplog.set_level(logging.WARNING)
    r = await client.get(PATH, headers=alice_headers())
    assert r.status_code == 200
    assert r.json() == {"flags": ALL_OFF}
    assert email_for("alice") not in caplog.text


async def test_response_lists_every_registered_flag(client):
    body = (await client.get(PATH, headers=alice_headers())).json()
    assert set(body) == {"flags"}
    assert body["flags"].keys() == set(FLAG_NAMES)
