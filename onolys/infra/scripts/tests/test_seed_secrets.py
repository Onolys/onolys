"""Tests for seed-secrets.py logic (stub Secret Manager client, no network). Run: python3 -m pytest onolys/infra/scripts/tests -q"""
import importlib.util
import pathlib
from types import SimpleNamespace

import pytest
from google.api_core import exceptions

spec = importlib.util.spec_from_file_location("seed_secrets", pathlib.Path(__file__).parent.parent / "seed-secrets.py")
seed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed)


class Fake:
    def __init__(self, existing=None):
        self.v = dict(existing or {})
        self.adds = []

    def latest_value(self, sid):
        return self.v.get(sid)

    def add_version(self, sid, value):
        self.v[sid] = value
        self.adds.append(sid)


def run(c, env, target="staging", **kw):
    return seed.seed(c, env=target, provider_maps={"ANTHROPIC_API_KEY": "anthropic-api-key"}, environ=env, **kw)


def test_creates_hmac_and_key_then_idempotent():
    c = Fake()
    r1 = run(c, {"ANTHROPIC_API_KEY": "sk-test-1"})
    assert r1.ok and sorted(c.adds) == ["anthropic-api-key-staging", "uid-hmac-key-staging"]
    assert len(c.v["uid-hmac-key-staging"]) >= 32
    hmac1 = c.v["uid-hmac-key-staging"]
    r2 = run(c, {"ANTHROPIC_API_KEY": "sk-test-1"})
    assert r2.ok and len(c.adds) == 2 and c.v["uid-hmac-key-staging"] == hmac1


def test_changed_value_adds_version():
    c = Fake({"uid-hmac-key-staging": b"x" * 64, "anthropic-api-key-staging": b"old"})
    run(c, {"ANTHROPIC_API_KEY": "new"})
    assert c.adds == ["anthropic-api-key-staging"] and c.v["anthropic-api-key-staging"] == b"new"


def test_missing_env_value():
    c = Fake()
    r = run(c, {})
    assert not r.ok  # no value and no existing version
    c2 = Fake({"anthropic-api-key-staging": b"old", "uid-hmac-key-staging": b"h" * 64})
    assert run(c2, {}).ok and not c2.adds  # existing version kept


@pytest.mark.parametrize("environment", ["staging", "prod"])
def test_cli_passes_environment_and_provider_map(monkeypatch, environment):
    calls = {}
    client = object()

    def fake_seed(passed_client, **kw):
        assert passed_client is client
        calls.update(kw)
        return seed.Report()

    monkeypatch.setattr(seed, "SecretManager", lambda project: client)
    monkeypatch.setattr(seed, "seed", fake_seed)
    assert seed.main(["--env", environment, "--map", "CUSTOM_KEY=custom-key"]) == 0
    assert calls == {
        "env": environment,
        "provider_maps": {"CUSTOM_KEY": "custom-key"},
        "environ": seed.os.environ,
        "allowlist": False,
    }


def test_report_has_no_values():
    c = Fake()
    r = run(c, {"ANTHROPIC_API_KEY": "sk-secret-zzz"})
    assert "sk-secret-zzz" not in str(r.lines)


def test_envs_are_separate_secrets():
    c = Fake()
    run(c, {"ANTHROPIC_API_KEY": "staging-key"}, target="staging")
    run(c, {"ANTHROPIC_API_KEY": "prod-key"}, target="prod")
    assert c.v["anthropic-api-key-staging"] == b"staging-key"
    assert c.v["anthropic-api-key-prod"] == b"prod-key"
    assert "anthropic-api-key" not in c.v


def test_default_map_seeds_gemini_and_keeps_existing_anthropic():
    assert seed.DEFAULT_MAP == {"GEMINI_API_KEY": "gemini-api-key", "ANTHROPIC_API_KEY": "anthropic-api-key"}
    c = Fake({"anthropic-api-key-staging": b"old", "uid-hmac-key-staging": b"h" * 64})
    r = seed.seed(c, env="staging", provider_maps=seed.DEFAULT_MAP, environ={"GEMINI_API_KEY": "g-key"})
    assert r.ok and c.adds == ["gemini-api-key-staging"]  # unset ANTHROPIC_API_KEY keeps its version
    assert c.v["gemini-api-key-staging"] == b"g-key" and c.v["anthropic-api-key-staging"] == b"old"


@pytest.mark.parametrize("args,project", [
    (["--env", "staging"], "onolys-staging"),
    (["--env", "prod"], "onolys"),
    (["--env", "staging", "--project", "custom"], "custom"),
])
def test_project_is_derived_from_env(monkeypatch, args, project):
    seen = []
    monkeypatch.setattr(seed, "SecretManager", lambda p: seen.append(p) or object())
    monkeypatch.setattr(seed, "seed", lambda *a, **k: seed.Report())
    assert seed.main(args) == 0
    assert seen == [project]


def eval_run(c, env, **kw):
    return seed.seed(c, env="eval", provider_maps={"ANTHROPIC_API_KEY": "anthropic-api-key"}, environ=env, **kw)


def test_allowlist_only_when_requested():
    c = Fake()
    eval_run(c, {"ANTHROPIC_API_KEY": "k", "ALLOWED_EMAILS": "a@x.com"})
    assert "eval-allowed-emails-eval" not in c.v
    eval_run(c, {"ANTHROPIC_API_KEY": "k", "ALLOWED_EMAILS": "a@x.com"}, allowlist=True)
    assert c.v["eval-allowed-emails-eval"] == b"a@x.com"
    assert c.v["anthropic-api-key-eval"] == b"k" and "uid-hmac-key-eval" in c.v


def test_allowlist_missing_fails_and_existing_kept():
    assert not eval_run(Fake(), {"ANTHROPIC_API_KEY": "k"}, allowlist=True).ok
    c = Fake({"eval-allowed-emails-eval": b"keep"})
    assert eval_run(c, {"ANTHROPIC_API_KEY": "k"}, allowlist=True).ok
    assert c.v["eval-allowed-emails-eval"] == b"keep"


def test_cli_eval_targets_eval_project_with_allowlist(monkeypatch):
    seen, calls = [], {}
    monkeypatch.setattr(seed, "SecretManager", lambda p: seen.append(p) or object())
    monkeypatch.setattr(seed, "seed", lambda client, **kw: calls.update(kw) or seed.Report())
    assert seed.main(["--env", "eval", "--allowlist"]) == 0
    assert seen == ["onolys-eval"] and calls["env"] == "eval" and calls["allowlist"] is True


@pytest.mark.parametrize("args", [
    ["--env", "eval", "--project", "onolys-staging"],  # eval stays pinned to its own project
    ["--env", "staging", "--allowlist"],  # eval-only setting
    ["--env", "prod", "--allowlist"],
])
def test_cli_keeps_eval_scoped(monkeypatch, args):
    monkeypatch.setattr(seed, "SecretManager", lambda p: pytest.fail("must not connect"))
    with pytest.raises(SystemExit) as e:
        seed.main(args)
    assert e.value.code == 2


class StubClient:
    """Stands in for google.cloud.secretmanager.SecretManagerServiceClient (the library's own surface)."""

    def __init__(self, secrets=None):
        self.secrets = secrets or {}  # name -> list of version payloads
        self.added = []

    def access_secret_version(self, name):
        secret = name.rsplit("/versions/", 1)[0]
        if not self.secrets.get(secret):
            raise exceptions.NotFound("no version")
        return SimpleNamespace(payload=SimpleNamespace(data=self.secrets[secret][-1]))

    def get_secret(self, name):
        if name not in self.secrets:
            raise exceptions.NotFound("no secret")

    def add_secret_version(self, parent, payload):
        self.added.append((parent, payload["data"]))
        self.secrets[parent].append(payload["data"])


def test_secret_manager_reads_and_writes_through_library_client():
    stub = StubClient({"projects/p/secrets/a": [b"v1"], "projects/p/secrets/empty": []})
    sm = seed.SecretManager("p", client=stub)
    assert sm.latest_value("a") == b"v1"
    assert sm.latest_value("empty") is None
    sm.add_version("empty", b"new")
    assert stub.added == [("projects/p/secrets/empty", b"new")]


def test_secret_manager_missing_shell_exits():
    sm = seed.SecretManager("p", client=StubClient())
    with pytest.raises(SystemExit, match="secret shell does not exist"):
        sm.latest_value("nope")
