import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from helpers.auth import emulator_token

pytestmark = pytest.mark.integration


def test_combined_mode_serves_healthz(firestore_project, firestore_client):  # firestore_client seeds the flags
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {
        **os.environ,
        "ENV": "local",
        "GCP_PROJECT": firestore_project,
        "SERVICE_MODE": "combined",
        "GIT_SHA": "itest",
    }
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "--factory",
            "onolys_api.app:create_app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 20
        while True:
            try:
                r = httpx.get(f"http://127.0.0.1:{port}/v1/healthz", timeout=2)
                break
            except httpx.TransportError:
                assert time.time() < deadline and proc.poll() is None, "server did not start"
                time.sleep(0.05)
        assert r.status_code == 200
        assert r.json() == {"status": "ok", "service_mode": "combined", "code_version": "itest"}
        assert httpx.get(f"http://127.0.0.1:{port}/v1/openapi.json").status_code == 200
        authenticated = httpx.get(
            f"http://127.0.0.1:{port}/v1/sessions",
            headers={"Authorization": "Bearer " + emulator_token("combined-user")},
        )
        assert authenticated.status_code == 200 and authenticated.json()["items"] == []
    finally:
        proc.terminate()
        proc.wait(10)
