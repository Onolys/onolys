"""Caller span survives API storage and rejects errors before the first run is reserved."""

import json

import pytest
from helpers.cards import valid_card
from helpers.transcript_upload import Queue, auth_headers, create, document, upload

from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs

pytestmark = pytest.mark.unit
SPANS = [{"start_turn": 0, "end_turn": 1}, {"start_ms": 0, "end_ms": 1000}]


def timed_document():
    doc = document()
    for i, turn in enumerate(doc["turns"]):
        turn.update(start_ms=i * 1000, end_ms=(i + 1) * 1000)
    return doc


@pytest.mark.parametrize("span", SPANS + [None])
async def test_create_span_survives_rating_and_first_run(client, app, span):
    app.state.queue = Queue()
    sid = await create(client, coded_span=span)
    assert (await upload(client, sid, json.dumps(timed_document()))).status_code == 202
    r = await client.put(f"/v1/sessions/{sid}/rating", headers=auth_headers(),
                         json={"final": True, "card": valid_card()})
    assert r.status_code == 202, r.text
    session = sessions_docs.get_session(app.state.db, "upload-user", sid)
    run = run_docs.get_run(app.state.db, "upload-user", sid, session.first_run_id)
    assert (run.coded_span.model_dump(exclude_none=True) if run.coded_span else None) == span


@pytest.mark.parametrize("span", [{}, {"start_turn": 0}, {"start_turn": 0, "end_turn": 0},
    {"start_turn": True, "end_turn": 2}, {"start_ms": 0.5, "end_ms": 1000},
    {"start_turn": 0, "end_turn": 1, "start_ms": 0, "end_ms": 1000}])
async def test_bad_shape_returns_specific_422(client, app, span):
    app.state.queue = Queue()
    r = await client.post("/v1/sessions", headers=auth_headers(), json={"coded_span": span})
    assert r.status_code == 422, r.text
    assert r.json()["details"][0]["code"] == "invalid_coded_span"


@pytest.mark.parametrize("span", [{"start_turn": 0, "end_turn": 3}, SPANS[1],
                                   {"start_ms": 9999, "end_ms": 10000}])
async def test_content_error_rejected_before_usage(client, app, span):
    app.state.queue = Queue()
    sid = await create(client, coded_span=span)
    r = await upload(client, sid, json.dumps(document()))
    assert r.status_code == 422, r.text
    assert r.json()["details"][0]["code"] == "invalid_coded_span"
    assert not app.state.queue.calls


async def test_over_limit_upload_requests_narrower_span(client, app):
    sid = await create(client)
    doc = document()
    doc["duration_ms"] = 1500001
    r = await upload(client, sid, json.dumps(doc))
    assert r.status_code == 422, r.text
    assert r.json()["details"][0]["code"] == "session_too_long"
    assert "narrower coded_span" in r.text
