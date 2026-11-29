"""Direct transcript upload follows the existing speaker and first-run gates."""


import pytest

from helpers.auth import emulator_token


def auth_headers():
    return {"Authorization": "Bearer " + emulator_token('upload-user')}


WORDS = " ".join(["word"] * 30)


class Queue:
    def __init__(self):
        self.calls = []

    def enqueue(self, payload, delay_s=0):
        self.calls.append(payload)


@pytest.fixture
def queue(app):
    app.state.queue = Queue()
    return app.state.queue


async def create(client, **body):
    r = await client.post("/v1/sessions", headers=auth_headers(), json=body)
    assert r.status_code == 202, r.text
    return r.json()["session"]["id"]


def document(roles=True):
    return {
        "turns": [
            {
                "id": "t1",
                "speaker": "Therapist",
                "text": WORDS,
                **({"role": "clinician"} if roles else {}),
            },
            {
                "id": "t2",
                "speaker": "Client",
                "text": WORDS,
                **({"role": "client"} if roles else {}),
            },
        ]
    }


async def upload(client, sid, body, media="application/json", headers=None):
    return await client.put(
        f"/v1/sessions/{sid}/transcript",
        headers={**(headers or auth_headers()), "Content-Type": media},
        content=body,
    )
