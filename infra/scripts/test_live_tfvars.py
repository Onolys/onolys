"""Tests for live-tfvars.py (fixture Cloud Run JSON, no network). Run: python3 -m pytest infra/scripts -q"""
import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location("live_tfvars", pathlib.Path(__file__).with_name("live-tfvars.py"))
lt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lt)


def service(env):
    return {"name": "projects/p/locations/r/services/onolys-api-staging", "template": {"containers": [{"image": "x", "env": env}]}}


def test_full_env_renders_four_values():
    out = lt.render(service([
        {"name": "ENV", "value": "staging"},
        {"name": "GIT_SHA", "value": "abc123"},
        {"name": "LLM_PROVIDER", "value": "anthropic"},
        {"name": "LLM_MODEL", "value": "claude-x"},
        {"name": "LLM_EFFORT", "value": "high"},
        {"name": "RESEND_API_KEY", "valueSource": {"secretKeyRef": {"secret": "s", "version": "1"}}},
    ]))
    lines = out.splitlines()
    assert lines[1:] == ['git_sha = "abc123"', 'llm_provider = "anthropic"', 'llm_model = "claude-x"', 'llm_effort = "high"']
    assert "resend" not in out.lower()


def test_absent_llm_is_null_and_missing_sha_is_unset():
    out = lt.render(service([{"name": "ENV", "value": "prod"}]))
    assert out.splitlines()[1:] == ['git_sha = "unset"', "llm_provider = null", "llm_model = null", "llm_effort = null"]


def test_prod_shape_blank_llm_env_vars_are_kept_as_empty_strings():
    # Prod deploys set LLM_PROVIDER/MODEL/EFFORT to "" (blank PROD_LLM_* vars clear overrides); the env vars exist on the
    # service, so Terraform must keep them (null would plan a drop of all three on api and worker).
    out = lt.render(service([
        {"name": "GIT_SHA", "value": "543091f9"},
        {"name": "LLM_PROVIDER", "value": ""},
        {"name": "LLM_MODEL", "value": ""},
        {"name": "EVAL_CAP_DAY", "value": "10"},
        {"name": "LLM_EFFORT", "value": ""},
    ]))
    assert out.splitlines()[1:] == ['git_sha = "543091f9"', 'llm_provider = ""', 'llm_model = ""', 'llm_effort = ""']


def test_read_tfvar():
    assert lt.read_tfvar('project           = "onolys-staging"\nregion = "us-central1"\n', "project") == "onolys-staging"


def test_fetch_service_404_returns_none(monkeypatch):
    import sys
    import types
    import urllib.error

    creds = types.SimpleNamespace(token="t", refresh=lambda request: None)
    google = types.ModuleType("google")
    auth = types.ModuleType("google.auth")
    auth.default = lambda scopes: (creds, "p")
    transport = types.ModuleType("google.auth.transport")
    requests = types.ModuleType("google.auth.transport.requests")
    requests.Request = lambda: None
    google.auth, auth.transport, transport.requests = auth, transport, requests
    for name, mod in (("google", google), ("google.auth", auth), ("google.auth.transport", transport), ("google.auth.transport.requests", requests)):
        monkeypatch.setitem(sys.modules, name, mod)

    def not_found(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(lt.urllib.request, "urlopen", not_found)
    assert lt.fetch_service("p", "r", "onolys-api-staging") is None


def test_main_missing_service_warns_and_writes_nothing(tmp_path, monkeypatch, capsys):
    (tmp_path / "staging").mkdir()
    (tmp_path / "staging" / "terraform.tfvars").write_text('project = "p"\nregion = "r"\n')
    monkeypatch.setattr(lt, "INFRA", tmp_path)
    monkeypatch.setattr(lt, "fetch_service", lambda project, region, name: None)
    assert lt.main(["staging"]) == 0
    assert not (tmp_path / "staging" / "live.tfvars").exists()
    assert "onolys-api-staging not found" in capsys.readouterr().err
