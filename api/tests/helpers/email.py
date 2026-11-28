"""Auth-email route fixtures using the vendor emulators and recording sender."""

import httpx
from helpers.auth import emulator_token

from onolys_api.app import create_app
from onolys_api.config import Settings
from onolys_api.email.service import RecordingSender

BASE = "https://onolys-staging-app.web.app"
EMAIL = "phi.person@example.org"
VERIFY = "/v1/auth/email/verification"
RESET = "/v1/auth/email/password-reset"


def bearer(uid="u1"):
    return {"Authorization": "Bearer " + emulator_token(uid)}


class Env:
    def __init__(self, blobs, auth_emulator, sender=None, links=None, *, repo_factory):
        self.sender = sender or RecordingSender()
        self.links = links or auth_emulator.links
        settings = Settings(
            env="test", service_mode="api", auth_project=auth_emulator.project,
            app_base_url=BASE, uid_hmac_key="k", adapters="stub",
        )  # fmt: skip
        repo = repo_factory(blobs)
        self.app = create_app(
            settings,
            repo=repo,
            blobs=blobs,
            email_sender=self.sender,
            auth_links=self.links,
        )

    def client(self):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, raise_app_exceptions=False),
            base_url="http://t",
        )
