"""Tests for identity-config.py logic (fake client, no network). Run: python3 -m pytest onolys/infra/scripts/tests -q"""
import importlib.util
import io
import json
import pathlib
import sys
import types

import pytest

spec = importlib.util.spec_from_file_location("identity_config", pathlib.Path(__file__).parent.parent / "identity-config.py")
ic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ic)


class Fake:
    def __init__(self, cfg):
        self.cfg = cfg
        self.patches = []

    def get(self):
        return self.cfg

    def patch(self, mask, body):
        self.patches.append((mask, body))


CB = "https://app.onolys.com/auth/action"
GOOD = {
    "passwordPolicyConfig": {
        "passwordPolicyEnforcementState": "ENFORCE",
        "passwordPolicyVersions": [{"customStrengthOptions": {"minPasswordLength": 8}}],
    },
    "emailPrivacyConfig": {"enableImprovedEmailPrivacy": True},
    "notification": {"sendEmail": {"callbackUri": CB}},
}


def test_patches_when_unset():
    c = Fake({})
    ic.ensure(c)
    mask, body = c.patches[0]
    assert set(mask.split(",")) == {"passwordPolicyConfig", "emailPrivacyConfig"}
    assert c.patches[1] == ("notification.sendEmail.callbackUri", {"notification": {"sendEmail": {"callbackUri": CB}}})
    assert body["passwordPolicyConfig"]["passwordPolicyVersions"][0]["customStrengthOptions"]["minPasswordLength"] == 8
    assert body["emailPrivacyConfig"]["enableImprovedEmailPrivacy"] is True


def test_idempotent_when_already_set():
    c = Fake(GOOD)
    ic.ensure(c)
    assert c.patches == []


def test_add_domains_unions_and_skips_when_present():
    c = Fake({"authorizedDomains": ["localhost", "a.web.app"]})
    ic.add_domains(c, ["b.web.app", "a.web.app"])
    assert c.patches == [("authorizedDomains", {"authorizedDomains": ["localhost", "a.web.app", "b.web.app"]})]
    c2 = Fake({"authorizedDomains": ["a.web.app"]})
    ic.add_domains(c2, ["a.web.app"])
    assert c2.patches == []


def test_callback_uri_patched_alone_when_default_hosted_handler():
    cfg = dict(GOOD, notification={"sendEmail": {"callbackUri": "https://onolys.firebaseapp.com/__/auth/action"}})
    c = Fake(cfg)
    ic.ensure(c)
    assert c.patches == [("notification.sendEmail.callbackUri", {"notification": {"sendEmail": {"callbackUri": CB}}})]


def test_callback_uri_is_configurable():
    c = Fake(GOOD)
    ic.ensure(c, callback_uri="https://x.example/auth/action")
    assert c.patches[0][1]["notification"]["sendEmail"]["callbackUri"] == "https://x.example/auth/action"


def test_callback_failure_does_not_fail_ensure():
    class Boom(Fake):
        def patch(self, mask, body):
            if mask == "notification.sendEmail.callbackUri":
                raise SystemExit("400 EMAIL_TEMPLATE_UPDATE_NOT_ALLOWED")
            super().patch(mask, body)

    c = Boom(dict(GOOD, notification={"sendEmail": {"callbackUri": "https://x/__/auth/action"}}))
    ic.ensure(c)
    assert c.patches == []


def test_check_passes_when_callback_matches(capsys):
    assert ic.check(Fake(GOOD)) == 0
    assert "ok" in capsys.readouterr().out


def test_check_fails_on_default_firebaseapp_url(capsys):
    cfg = dict(GOOD, notification={"sendEmail": {"callbackUri": "https://onolys.firebaseapp.com/__/auth/action"}})
    c = Fake(cfg)
    assert ic.check(c) == 1
    out = capsys.readouterr().err
    assert CB in out and "https://onolys.firebaseapp.com/__/auth/action" in out
    assert "python3 infra/scripts/identity-config.py" in out
    assert "EMAIL_TEMPLATE_UPDATE_NOT_ALLOWED" in out and "custom SMTP" in out
    assert c.patches == []  # read-only


def test_check_fails_when_notification_missing():
    assert ic.check(Fake({})) == 1


def test_main_check_is_read_only_and_exits_nonzero(monkeypatch):
    c = Fake({})
    monkeypatch.setattr(ic, "Client", lambda project=ic.PROJECT: c)
    try:
        ic.main(["--check"])
    except SystemExit as e:
        assert e.code == 1
    else:
        raise AssertionError("expected SystemExit(1)")
    assert c.patches == []


# --- retiring stale authorised domains ---------------------------------------------------------------------------
LIVE = [
    "localhost", "onolys.firebaseapp.com", "onolys.web.app", "app.onolys.com", "admin.onolys.com",
    "onolys-admin.web.app", "onolys.com",
]


def test_remove_domains_drops_only_retired():
    c = Fake({"authorizedDomains": LIVE})
    ic.sync_domains(c, [], ["admin.onolys.com", "onolys-admin.web.app"])
    assert c.patches == [("authorizedDomains", {"authorizedDomains": [
        "localhost", "onolys.firebaseapp.com", "onolys.web.app", "app.onolys.com", "onolys.com"]})]


def test_remove_never_drops_firebase_defaults():
    c = Fake({"authorizedDomains": LIVE})
    ic.sync_domains(c, [], ["localhost", "onolys.firebaseapp.com", "onolys.web.app", "admin.onolys.com"])
    kept = c.patches[0][1]["authorizedDomains"]
    assert {"localhost", "onolys.firebaseapp.com", "onolys.web.app"} <= set(kept)
    assert "admin.onolys.com" not in kept


def test_remove_keeps_unmanaged_domains():
    c = Fake({"authorizedDomains": LIVE})
    ic.sync_domains(c, [], ["admin.onolys.com"])
    assert "onolys.com" in c.patches[0][1]["authorizedDomains"]


def test_add_wins_over_remove_and_add_and_remove_in_one_patch():
    c = Fake({"authorizedDomains": LIVE})
    ic.sync_domains(c, ["onolys-eval-app.web.app", "admin.onolys.com"], ["admin.onolys.com", "onolys-admin.web.app"])
    assert len(c.patches) == 1
    got = c.patches[0][1]["authorizedDomains"]
    assert "admin.onolys.com" in got and "onolys-admin.web.app" not in got and got[-1] == "onolys-eval-app.web.app"


def test_remove_noop_when_absent():
    c = Fake({"authorizedDomains": ["localhost", "a.web.app"]})
    ic.sync_domains(c, [], ["gone.web.app"])
    assert c.patches == []


def test_dry_run_reports_without_patching(capsys):
    c = Fake({"authorizedDomains": LIVE})
    ic.main_with(ic.DryRun(c), add=[], remove=["admin.onolys.com"], domains_only=True)
    assert c.patches == []
    out = capsys.readouterr().out
    assert "dry-run" in out and "admin.onolys.com" in out


def test_protected_uses_project():
    assert ic.protected_domains("onolys-staging") == {
        "localhost", "onolys-staging.firebaseapp.com", "onolys-staging.web.app"}


@pytest.mark.parametrize("project", ["onolys", "onolys-staging"])
def test_client_targets_selected_project_and_quota(monkeypatch, project):
    creds = types.SimpleNamespace(token="offline-token", refresh=lambda request: None)
    google = types.ModuleType("google")
    auth = types.ModuleType("google.auth")
    transport = types.ModuleType("google.auth.transport")
    requests = types.ModuleType("google.auth.transport.requests")
    auth.default = lambda **kwargs: (creds, None)
    requests.Request = lambda: object()
    google.auth = auth
    auth.transport = transport
    transport.requests = requests
    for name, module in [("google", google), ("google.auth", auth),
                         ("google.auth.transport", transport), ("google.auth.transport.requests", requests)]:
        monkeypatch.setitem(sys.modules, name, module)
    calls = []

    def urlopen(request, timeout):
        calls.append(request)
        return io.BytesIO(b"{}")

    monkeypatch.setattr(ic.urllib.request, "urlopen", urlopen)
    client = ic.Client(project)
    client.get()
    client.patch("authorizedDomains", {"authorizedDomains": ["localhost"]})
    base = f"https://identitytoolkit.googleapis.com/admin/v2/projects/{project}/config"
    assert [(r.method, r.full_url) for r in calls] == [
        ("GET", base), ("PATCH", base + "?updateMask=authorizedDomains")]
    assert all(r.get_header("X-goog-user-project") == project for r in calls)
    assert json.loads(calls[1].data) == {"authorizedDomains": ["localhost"]}


@pytest.mark.parametrize("mode", ["ensure", "domains", "dry-run", "check"])
def test_staging_cli_uses_project_callback_and_protects_defaults(monkeypatch, mode):
    project = "onolys-staging"
    callback = "https://onolys-staging-app.web.app/auth/action"
    defaults = ["localhost", f"{project}.firebaseapp.com", f"{project}.web.app"]
    unlisted = "unlisted.example"
    client = Fake({"authorizedDomains": defaults + [unlisted, "retired.example"]})
    selected = []

    def factory(project=ic.PROJECT):
        selected.append(project)
        return client

    monkeypatch.setattr(ic, "Client", factory)
    argv = ["--project", project, "--callback-uri", callback, "--add-domain", "new.example"]
    for host in defaults + ["retired.example"]:
        argv += ["--remove-domain", host]
    if mode == "domains":
        argv += ["--domains-only"]
    elif mode == "dry-run":
        argv += ["--dry-run"]
    elif mode == "check":
        argv += ["--check"]
    if mode == "check":
        with pytest.raises(SystemExit) as exc:
            ic.main(argv)
        assert exc.value.code == 1
    else:
        ic.main(argv)
    assert selected == [project]
    if mode in {"dry-run", "check"}:
        assert client.patches == []
        return
    domains = next(body["authorizedDomains"] for mask, body in client.patches if mask == "authorizedDomains")
    assert domains == defaults + [unlisted, "new.example"]
    if mode == "ensure":
        assert (ic.CALLBACK_MASK, {"notification": {"sendEmail": {"callbackUri": callback}}}) in client.patches
        assert client.patches[0][1] == {"passwordPolicyConfig": ic.POLICY, "emailPrivacyConfig": ic.PRIVACY}
    else:
        assert len(client.patches) == 1


@pytest.mark.parametrize("mode", [[], ["--check"], ["--domains-only", "--check"]])
def test_nondefault_project_requires_explicit_callback_before_connecting(monkeypatch, mode):
    def unexpected_client(project):
        raise AssertionError("must reject missing callback before connecting")

    monkeypatch.setattr(ic, "Client", unexpected_client)
    with pytest.raises(SystemExit) as exc:
        ic.main(["--project", "onolys-staging", *mode])
    assert exc.value.code == 2


def test_nondefault_domains_only_does_not_require_callback(monkeypatch):
    client = Fake({})
    monkeypatch.setattr(ic, "Client", lambda project: client)
    ic.main(["--project", "onolys-staging", "--domains-only", "--add-domain", "custom.example"])
    assert client.patches == [("authorizedDomains", {"authorizedDomains": ["custom.example"]})]


def test_staging_check_remedy_targets_same_project_and_callback(monkeypatch, capsys):
    callback = "https://onolys-staging-app.web.app/auth/action"
    monkeypatch.setattr(ic, "Client", lambda project: Fake({}))
    with pytest.raises(SystemExit) as exc:
        ic.main(["--project", "onolys-staging", "--callback-uri", callback, "--check"])
    assert exc.value.code == 1
    assert f"--project onolys-staging --callback-uri {callback}" in capsys.readouterr().err


SECRET = "re_TESTSECRETVALUE123"
SMTP_LIVE = {
    "notification": {
        "sendEmail": {
            "method": "CUSTOM_SMTP",
            "callbackUri": CB,
            "smtp": {"senderEmail": "noreply@onolys.com", "host": "smtp.resend.com", "port": 587, "username": "resend", "securityMode": "START_TLS"},
        }
    }
}


def test_smtp_body_shape():
    assert ic.smtp_body("pw") == {
        "notification": {
            "sendEmail": {
                "method": "CUSTOM_SMTP",
                "smtp": {
                    "senderEmail": "noreply@onolys.com",
                    "host": "smtp.resend.com",
                    "port": 587,
                    "username": "resend",
                    "password": "pw",
                    "securityMode": "START_TLS",
                },
            }
        }
    }


def test_ensure_smtp_patches_when_default_and_never_prints_secret(capsys):
    c = Fake({"notification": {"sendEmail": {"method": "DEFAULT"}}})
    ic.ensure_smtp(c, lambda: SECRET)
    mask, body = c.patches[0]
    assert mask == "notification.sendEmail.method,notification.sendEmail.smtp"
    assert body["notification"]["sendEmail"]["smtp"]["password"] == SECRET
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err


def test_ensure_smtp_idempotent_and_skips_secret_read():
    c = Fake(SMTP_LIVE)

    def boom():
        raise AssertionError("secret must not be read when in sync")

    ic.ensure_smtp(c, boom)
    assert c.patches == []


def test_ensure_with_smtp_runs_sender_before_callback(capsys):
    c = Fake({})
    ic.ensure(c, read_secret=lambda: SECRET)
    masks = [m for m, _ in c.patches]
    assert masks.index("notification.sendEmail.method,notification.sendEmail.smtp") < masks.index(ic.CALLBACK_MASK)
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err


def test_dry_run_redacts_password(capsys):
    c = ic.DryRun(Fake({}))
    c.patch(ic.SMTP_MASK, ic.smtp_body(SECRET))
    out = capsys.readouterr().out
    assert SECRET not in out and "***" in out


def test_check_reports_sender_state(capsys):
    assert ic.check(Fake(SMTP_LIVE)) == 0
    assert "sender: CUSTOM_SMTP (smtp.resend.com:587, noreply@onolys.com)" in capsys.readouterr().out
    assert ic.check(Fake({})) == 1
    assert "sender: DEFAULT (no smtp config)" in capsys.readouterr().out
