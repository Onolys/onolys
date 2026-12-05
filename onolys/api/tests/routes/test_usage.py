"""GET /v1/usage: eval + interview x UTC month, used/cap/resets_at."""

from datetime import UTC, datetime

import httpx
import pytest
from helpers.auth import emulator_token

from onolys_api.app import create_app
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.usage import docs as usage_docs
from onolys_api.utils.config import Settings


def alice_headers():
    return {"Authorization": "Bearer " + emulator_token('alice')}


@pytest.fixture
def repo(tmp_path, *, db_factory):
    return db_factory(LocalBlobStore(tmp_path / "b"))


@pytest.fixture
async def api(tmp_path, repo):
    app = create_app(
        Settings(
            env="test",
            service_mode="combined",
            session_cap_month=20,
            ai_cap_month=4,
        ),
        db=repo,
        blobs=LocalBlobStore(tmp_path / "b2"),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        yield c


def seed(repo, uid, key, **fields):
    d = repo.client.document(f"usage/{uid}_{key}").get().to_dict() or {}
    repo.client.document(f"usage/{uid}_{key}").set({**d, "uid": uid, "month": key, **fields})


def today():
    return datetime.now(UTC).strftime("%Y-%m")


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


async def test_requires_auth(api):
    assert (await api.get("/v1/usage")).status_code == 401


async def test_shape_defaults_and_resets(api):
    r = await api.get("/v1/usage", headers=alice_headers())
    assert r.status_code == 200
    b = r.json()
    assert set(b) == {"eval", "interview"}
    for kind in b.values():
        assert set(kind) == {"month"}  # no day period
        for p in kind.values():
            assert set(p) == {"used", "cap", "resets_at"} and p["used"] == 0
    assert b["eval"]["month"]["cap"] == 20 and b["interview"]["month"]["cap"] == 4
    now = datetime.now(UTC)
    for kind in b.values():
        d = ts(kind["month"]["resets_at"])
        assert now < d and (d.day, d.hour, d.minute, d.second) == (1, 0, 0, 0)


async def test_used_counts_both_kinds(api, repo):
    seed(repo, "alice", today(), runs=3, interviews=2)
    b = (await api.get("/v1/usage", headers=alice_headers())).json()
    assert (b["eval"]["month"]["used"], b["interview"]["month"]["used"]) == (3, 2)


async def test_overrides_reflected(api, repo):
    repo.client.document("users/alice").set(
        {"limits": {"eval": {"month": 9}, "interview": {"day": 12}}},
    )
    b = (await api.get("/v1/usage", headers=alice_headers())).json()
    assert b["eval"]["month"]["cap"] == 9
    assert b["interview"]["month"]["cap"] == 4  # a stale `day` override is ignored


async def test_used_above_cap_after_lowered_override(api, repo):
    seed(repo, "alice", today(), runs=8, interviews=3)
    repo.client.document("users/alice").set({"limits": {"eval": {"month": 2}, "interview": {"month": 1}}})
    b = (await api.get("/v1/usage", headers=alice_headers())).json()
    assert b["eval"]["month"]["used"] == 8 > b["eval"]["month"]["cap"] == 2
    assert b["interview"]["month"]["used"] == 3 > b["interview"]["month"]["cap"] == 1


async def test_per_user_isolation(api, repo):
    seed(repo, "bob", today(), runs=4, interviews=2)
    repo.client.document("users/bob").set({"limits": {"eval": {"month": 1}}})
    b = (await api.get("/v1/usage", headers=alice_headers())).json()
    assert b["eval"]["month"] == {**b["eval"]["month"], "used": 0, "cap": 20}
    assert b["interview"]["month"]["used"] == 0


@pytest.mark.parametrize(
    "raw", [{"limits": "oops"}, {"limits": [1]}, {"limits": 5}]
)
async def test_malformed_user_limits_never_500_and_use_defaults(api, repo, raw):
    repo.client.document("users/alice").set(raw)
    r = await api.get("/v1/usage", headers=alice_headers())
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["eval"]["month"]["cap"] == 20 and b["interview"]["month"]["cap"] == 4
    assert usage_docs.ensure_user(repo, "alice") is not None  # every route's ensure_user survives it


async def test_old_day_docs_never_read(api, repo):
    seed(repo, "alice", datetime.now(UTC).strftime("%Y-%m-%d"), runs=7, interviews=3)
    b = (await api.get("/v1/usage", headers=alice_headers())).json()
    assert (b["eval"]["month"]["used"], b["interview"]["month"]["used"]) == (0, 0)
