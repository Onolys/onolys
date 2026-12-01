#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["google-cloud-secret-manager>=2.20"]
# ///
"""Write secret VALUES into Secret Manager shells created by Terraform (values never enter Terraform state).

Usage (staging or eval; keys from the environment, never from argv or files in the repo):
  set -a; . ~/.config/onolys/keys.env; set +a
  uv run infra/scripts/seed-secrets.py --env staging        # also: --env prod, --env eval
  # other provider keys: --map ENVVAR=base-secret-id (repeatable; replaces the default map; written to <base>-{env})
  # eval allowlist:      ALLOWED_EMAILS="a@x.com,b@y.com" uv run infra/scripts/seed-secrets.py --env eval --allowlist
  #                      (eval only; writes eval-allowed-emails-eval, same idempotent rule, fails if unset and never seeded)

Provider keys are per environment: base id `gemini-api-key` is written to `gemini-api-key-{env}` (default map:
GEMINI_API_KEY, the evaluation LLM, and ANTHROPIC_API_KEY, kept for the `claude` routes preset).
Idempotent: a new secret version is added only when (a) the secret has no version yet, or
(b) the supplied value differs from the latest version. Otherwise nothing is written.
Special case: `uid-hmac-key-{env}` is random and generated only when it has no version
(never rotated by re-running). A provider key whose env var is unset keeps its existing
version; if it has none, the run fails (exit 1). Values are never printed.
Project: derived from --env (prod -> onolys, staging -> onolys-staging, eval -> onolys-eval); --project overrides
prod and staging, but eval is pinned to onolys-eval.
Auth: Application Default Credentials; the Secret Manager client library does the calls.
"""
import argparse
import hmac
import os
import secrets
import sys

PROJECTS = {"prod": "onolys", "staging": "onolys-staging", "eval": "onolys-eval"}  # per <env>/terraform.tfvars
EVAL_ENV = "eval"  # the only env with an allowlist secret; its project cannot be overridden
DEFAULT_MAP = {"GEMINI_API_KEY": "gemini-api-key", "ANTHROPIC_API_KEY": "anthropic-api-key"}


class Report:
    def __init__(self):
        self.lines = []
        self.ok = True

    def add(self, sid, status, fail=False):
        self.lines.append(f"{sid}: {status}")
        if fail:
            self.ok = False


def _put(client, rep, sid, value: bytes):
    cur = client.latest_value(sid)
    if cur is not None and hmac.compare_digest(cur, value):
        rep.add(sid, "unchanged")
    else:
        client.add_version(sid, value)
        rep.add(sid, "created" if cur is None else "new version")


def seed(client, *, env, provider_maps, environ, allowlist=False):
    rep = Report()
    hmac_id = f"uid-hmac-key-{env}"
    if client.latest_value(hmac_id) is None:
        client.add_version(hmac_id, secrets.token_hex(32).encode())
        rep.add(hmac_id, "created (random)")
    else:
        rep.add(hmac_id, "unchanged")
    wanted = {name: f"{base}-{env}" for name, base in provider_maps.items()}  # per-env secret ids
    for name, sid in sorted(wanted.items()):
        val = environ.get(name)
        if val:
            _put(client, rep, sid, val.encode())
        elif client.latest_value(sid) is not None:
            rep.add(sid, f"unchanged ({name} not set)")
        else:
            rep.add(sid, f"MISSING: set {name}", fail=True)
    if allowlist:
        sid = f"eval-allowed-emails-{env}"
        val = environ.get("ALLOWED_EMAILS")
        if val:
            _put(client, rep, sid, val.encode())
        elif client.latest_value(sid) is None:
            rep.add(sid, "MISSING: set ALLOWED_EMAILS", fail=True)
        else:
            rep.add(sid, "unchanged (ALLOWED_EMAILS not set)")
    return rep


class SecretManager:
    """Thin wrapper over google-cloud-secret-manager; pass `client` to inject a stub in tests."""

    def __init__(self, project, client=None):
        from google.cloud import secretmanager

        self.project = project
        self._client = client or secretmanager.SecretManagerServiceClient(
            client_options={"quota_project_id": project})

    def _name(self, sid):
        return f"projects/{self.project}/secrets/{sid}"

    def latest_value(self, sid):
        from google.api_core import exceptions

        try:
            return self._client.access_secret_version(name=f"{self._name(sid)}/versions/latest").payload.data
        except (exceptions.NotFound, exceptions.FailedPrecondition):
            # NotFound is ambiguous: no version yet, or no secret at all.
            try:
                self._client.get_secret(name=self._name(sid))
            except exceptions.NotFound:
                sys.exit(f"{sid}: secret shell does not exist; run terraform apply first")
            return None

    def add_version(self, sid, value):
        self._client.add_secret_version(parent=self._name(sid), payload={"data": value})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", required=True, choices=sorted(PROJECTS))
    ap.add_argument("--project", default=None, help="GCP project; default derived from --env")
    ap.add_argument("--map", action="append", default=[], metavar="ENVVAR=secret-id",
                    help="provider key (repeatable); default GEMINI_API_KEY=gemini-api-key and ANTHROPIC_API_KEY=anthropic-api-key (base id; --env suffix is added)")
    ap.add_argument("--allowlist", action="store_true", help="eval only: also seed eval-allowed-emails-eval from ALLOWED_EMAILS")
    a = ap.parse_args(argv)
    if a.allowlist and a.env != EVAL_ENV:
        ap.error("--allowlist applies to --env eval only")
    if a.env == EVAL_ENV and a.project not in (None, PROJECTS[EVAL_ENV]):
        ap.error(f"--env eval is restricted to project {PROJECTS[EVAL_ENV]}")
    maps = dict(m.split("=", 1) for m in a.map) if a.map else dict(DEFAULT_MAP)
    rep = seed(SecretManager(a.project or PROJECTS[a.env]), env=a.env, provider_maps=maps, environ=os.environ,
                allowlist=a.allowlist)
    print("\n".join(rep.lines))
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
