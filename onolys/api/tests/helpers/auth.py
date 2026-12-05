"""Firebase Admin and REST helpers restricted to the local Auth emulator."""

import hashlib
import os
import uuid
from dataclasses import dataclass

import firebase_admin
import pytest
import requests
from firebase_admin import auth

from onolys_api.external.email.firebase_links import FirebaseAuthLinks
from onolys_api.external.firebase_auth.verify import firebase_app


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def email_for(uid: str) -> str:
    """The email `emulator_token` gives the user with this uid."""
    return hashlib.sha256(uid.encode()).hexdigest() + "@example.org"


def emulator_token(uid: str) -> str:
    """Sign in the given actual uid with the local vendor Auth emulator."""
    host = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "")
    if host not in {"127.0.0.1:9099", "localhost:9099"}:
        pytest.fail("Needs local Auth emulator on 127.0.0.1:9099")
    app = firebase_app("demo-onolys")
    try:
        user = auth.get_user(uid, app=app)
    except auth.UserNotFoundError:
        try:
            user = auth.create_user(
                uid=uid,
                email=email_for(uid),
                password="emulator-password",
                email_verified=True,
                app=app,
            )
        except (auth.UidAlreadyExistsError, auth.EmailAlreadyExistsError):
            # Another worker can create this exact identity after the initial read.
            user = auth.get_user(uid, app=app)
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
    users: dict[str, auth.UserRecord]

    def uid(self, name="u1"):
        return self.users[name].uid

    def email(self, name="u1"):
        return self.users[name].email

    def token(self, name="u1"):
        return emulator_token(self.uid(name))

    def oob_codes(self):
        response = requests.get(
            f"{self.base_url}/emulator/v1/projects/{self.project}/oobCodes", timeout=5
        )
        response.raise_for_status()
        emails = {user.email for user in self.users.values()}
        return [code for code in response.json()["oobCodes"] if code["email"] in emails]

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
    # REST sign-in uses the CLI project; each fixture owns only its unique accounts.
    links = FirebaseAuthLinks(project, "https://onolys-staging-app.web.app")
    links._auth()
    app = links._app
    users = {}
    suffix = uuid.uuid4().hex
    try:
        for name, email, verified, disabled in (
            ("u1", "phi.person", False, False),
            ("u2", "done", True, False),
            ("u3", "off", False, True),
        ):
            users[name] = auth.create_user(
                uid=f"{name}-{suffix}",
                email=f"{email}-{suffix}@example.org",
                password="emulator-password",
                email_verified=verified,
                disabled=disabled,
                app=app,
            )
        yield AuthEmulator(project, app, links, f"http://{host}", users)
    finally:
        for user in users.values():
            auth.delete_user(user.uid, app=app)
