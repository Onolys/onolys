"""Firebase Admin and REST helpers restricted to the local Auth emulator."""

import hashlib
import os
from dataclasses import dataclass

import firebase_admin
import pytest
import requests
from firebase_admin import auth

from onolys_api.auth.verify import firebase_app
from onolys_api.email.service import FirebaseAuthLinks


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def emulator_token(uid: str) -> str:
    """Sign in the given actual uid with the local vendor Auth emulator."""
    host = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "")
    if host not in {"127.0.0.1:9099", "localhost:9099"}:
        pytest.fail("Needs local Auth emulator on 127.0.0.1:9099")
    app = firebase_app("demo-onolys")
    try:
        user = auth.get_user(uid, app=app)
    except auth.UserNotFoundError:
        user = auth.create_user(
            uid=uid,
            email=hashlib.sha256(uid.encode()).hexdigest() + "@example.org",
            password="emulator-password",
            email_verified=True,
            app=app,
        )
    response = requests.post(
        f"http://{host}/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=demo-key",
        json={"email": user.email, "password": "emulator-password", "returnSecureToken": True},
        timeout=5,
    )
    response.raise_for_status()
    return response.json()["idToken"]


@dataclass
class AuthEmulator:
    project: str
    app: firebase_admin.App
    links: FirebaseAuthLinks
    base_url: str

    def token(self, uid):
        return emulator_token(uid)

    def oob_codes(self):
        response = requests.get(
            f"{self.base_url}/emulator/v1/projects/{self.project}/oobCodes", timeout=5
        )
        response.raise_for_status()
        return response.json()["oobCodes"]

    def request(self, method: str, **payload):
        response = requests.post(
            f"{self.base_url}/identitytoolkit.googleapis.com/v1/accounts:{method}?key=demo-key",
            json=payload,
            timeout=5,
        )
        response.raise_for_status()
        return response.json()


@pytest.fixture
def auth_emulator():
    host = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "")
    if host not in {"127.0.0.1:9099", "localhost:9099"}:
        pytest.fail(
            "Needs emulator: set FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 "
            "and start the local Auth emulator"
        )
    project = "demo-onolys"
    # Client REST endpoints use the CLI project; this serial CI lane clears it per test.
    response = requests.delete(f"http://{host}/emulator/v1/projects/{project}/accounts", timeout=5)
    response.raise_for_status()
    links = FirebaseAuthLinks(project, "https://onolys-staging-app.web.app")
    links._auth()
    app = links._app
    for uid, email, verified, disabled in (
        ("u1", "phi.person@example.org", False, False),
        ("u2", "done@example.org", True, False),
        ("u3", "off@example.org", False, True),
    ):
        auth.create_user(
            uid=uid,
            email=email,
            password="emulator-password",
            email_verified=verified,
            disabled=disabled,
            app=app,
        )
    yield AuthEmulator(project, app, links, f"http://{host}")
    response = requests.delete(f"http://{host}/emulator/v1/projects/{project}/accounts", timeout=5)
    response.raise_for_status()
    firebase_admin.delete_app(app)
