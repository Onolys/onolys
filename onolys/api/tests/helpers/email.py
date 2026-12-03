"""Auth-email route fixtures using the vendor emulators and recording sender."""

import httpx

from helpers.auth import bearer
from onolys_api.app import create_app
from onolys_api.external.email.resend import RecordingSender
from onolys_api.utils.config import Settings

BASE = "https://onolys-staging-app.web.app"
EMAIL = "phi.person@example.org"
VERIFY = "/v1/auth/email/verification"
RESET = "/v1/auth/email/password-reset"


class Env:
    def __init__(self, blobs, auth_emulator, sender=None, links=None, *, db_factory):
        self.auth = auth_emulator
        self.email = auth_emulator.email()
        self.sender = sender or RecordingSender()
        self.links = links or auth_emulator.links
        settings = Settings(
            env="test", service_mode="api", auth_project=auth_emulator.project,
            app_base_url=BASE, uid_hmac_key="k", adapters="stub",
        )  # fmt: skip
        repo = db_factory(blobs)
        self.app = create_app(
            settings,
            db=repo,
            blobs=blobs,
            email_sender=self.sender,
            auth_links=self.links,
        )

    def bearer(self, name="u1"):
        return bearer(self.auth.token(name))

    def client(self):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, raise_app_exceptions=False),
            base_url="http://t",
        )
