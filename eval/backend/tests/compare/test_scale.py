"""Largest-run payload and cold-compute regression over the real stores (emulator and local blobs)."""
from time import perf_counter

from compare import builder
from helpers.app import AUTH, client
from helpers.compare_edits import RecordingSource
from helpers.compare_seed import seed_scale

from onolys_eval_backend.compare import request as compare_request
from onolys_eval_backend.compare.source import ServiceEvalRunSource


def test_499_runs_payload_cache_and_cold_timing(native_services, monkeypatch):
    setup_started = perf_counter()
    scenario = builder.scale(n_sessions=499, combos=("A",)).to_dict()
    assert len(scenario["cells"]) == 499
    seed_started = perf_counter()
    run_id = seed_scale(native_services, scenario)
    source = RecordingSource(ServiceEvalRunSource(native_services, "alice"))
    monkeypatch.setattr(compare_request, "ServiceEvalRunSource", lambda services, uid: source)
    c = client(services=native_services)
    path = f"/v1/compare/reports/overview?runs={run_id}"
    started = perf_counter()
    response = c.get(path, headers=AUTH)
    elapsed = perf_counter() - started
    assert response.status_code == 200
    assert len(response.content) < 1_500_000
    assert '"rationale"' not in response.text
    assert response.json()["meta"]["coverage"]["runs_done"] == 499
    choices = response.json()["meta"]["header"]["line_sessions"]
    assert len(choices) == 499
    assert all(set(row) == {"session_id", "matched_lines"} for row in choices)
    before = len(source.calls)
    repository = native_services.repository
    get_sessions = repository.get_sessions
    batches = []

    def record_batch(sids):
        batches.append(tuple(sids))
        return get_sessions(sids)

    def unexpected_session_read(sid):
        raise AssertionError(f"Unexpected individual session read: {sid}")

    monkeypatch.setattr(repository, "get_sessions", record_batch)
    monkeypatch.setattr(repository, "get_session", unexpected_session_read)
    warm_started = perf_counter()
    cached = c.get(path, headers=AUTH)
    warm_elapsed = perf_counter() - warm_started
    assert cached.json() == response.json()
    assert [call[0] for call in source.calls[before:]] == [
        "authorize_runs", "eval_run", "cells", "dataset_info",
    ]
    assert len(batches) == 1
    assert len(batches[0]) == len(set(batches[0])) == 499
    print(f"499-run setup: {seed_started - setup_started:.3f}s; seed: {started - seed_started:.3f}s; "
          f"cold: {elapsed:.3f}s; warm: {warm_elapsed:.3f}s; overview: {len(response.content):,} bytes")
    # Every document is read from the emulator here, so this budget is a sanity bound; real
    # cold loading after deployment remains an owner measurement.
    assert elapsed < 120, f"Cold compute over the emulator took {elapsed:.3f}s"
