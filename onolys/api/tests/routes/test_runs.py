"""Caller span survives API storage and rejects errors before reserving a run."""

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


@pytest.mark.parametrize("span", SPANS + [None])
async def test_failed_run_retry_preserves_span(client, app, span):
    """`POST /retry` re-runs the SAME submission (the failed run's span, even a null one)."""
    sid = await create(client, coded_span=span)
    assert (await upload(client, sid, json.dumps(timed_document()))).status_code == 202
    app.state.queue = None  # A dispatch failure creates and refunds a failed run snapshot.
    await client.put(f"/v1/sessions/{sid}/rating", headers=auth_headers(),
                     json={"final": True, "card": valid_card()})
    repo = app.state.db
    (prior,) = run_docs.list_runs(repo, "upload-user", sid)
    assert prior.status == "failed"
    snapshot = prior.model_dump()

    app.state.queue = Queue()
    retry = await client.post(f"/v1/sessions/{sid}/retry", headers=auth_headers())
    assert retry.status_code == 202, retry.text
    run = run_docs.get_run(repo, "upload-user", sid, retry.json()["run_id"])
    assert (run.coded_span.model_dump(exclude_none=True) if run.coded_span else None) == span
    assert run_docs.get_run(repo, "upload-user", sid, prior.run_id).model_dump() == snapshot


@pytest.mark.parametrize("span", [{}, {"start_turn": 0}, {"start_turn": 0, "end_turn": 0},
    {"start_turn": True, "end_turn": 2}, {"start_ms": 0.5, "end_ms": 1000},
    {"start_turn": 0, "end_turn": 1, "start_ms": 0, "end_ms": 1000}])
async def test_bad_shape_returns_specific_422(client, app, span):
    app.state.queue = Queue()
    r = await client.post("/v1/sessions", headers=auth_headers(), json={"coded_span": span})
    assert r.status_code == 422, r.text
    assert r.json()["details"][0]["code"] == "invalid_coded_span"


async def test_over_limit_upload_requests_narrower_span(client, app):
    sid = await create(client)
    doc = document()
    doc["duration_ms"] = 1500001
    r = await upload(client, sid, json.dumps(doc))
    assert r.status_code == 422, r.text
    assert r.json()["details"][0]["code"] == "session_too_long"
    assert "narrower coded_span" in r.text


async def test_manual_start_route_is_gone(client, app):
    """Runs start only from the rating (or the queue/retry): `POST /sessions/{id}/runs` is gone."""
    app.state.queue = Queue()
    sid = await create(client)
    await upload(client, sid, json.dumps(document()))
    r = await client.post(f"/v1/sessions/{sid}/runs", headers=auth_headers(), json={})
    assert r.status_code in (404, 405), r.text
    assert not app.state.queue.calls
    assert "/v1/sessions/{id}/runs" not in {
        p for p, ops in app.openapi()["paths"].items() if "post" in ops
    }
