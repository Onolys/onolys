"""Run directory ordering, provenance and lazy prices."""

import pytest
from helpers.app import AUTH, client
from helpers.read_runs import detail, make_run

pytestmark = pytest.mark.emulator


def test_history_provenance_and_private_snapshot_paths(services):
    c = client(services=services)
    rid, _ = make_run(c)
    services.repository.update_run(
        rid,
        {
            "usage": {"input_tokens": 25, "output_tokens": 5, "calls": 2, "cost_usd": None},
            "cost_usd_est": 0.125,
            "unpriced_units": 1,
        },
    )
    saved = services.repository.get_run(rid)
    summary = c.get("/v1/runs", headers=AUTH).json()["runs"][0]
    assert summary["run_id"] == rid
    for field in ["input", "protocol_version", "engine_version", "engine_git_sha", "created_at", "usage",
                  "cost_usd_est", "unpriced_units", "total_units", "done_units"]:
        assert summary[field] == saved[field]
    body = detail(c, rid)
    for private in ("input_ref", "sessions", "cells_wait"):
        assert private not in summary and private not in body
    assert "gold/" not in str(body)


def test_history_lists_all_runs_with_stable_ordering(services):
    repository = services.repository
    c = client(services=services)
    source_id, _ = make_run(c)
    source = repository.get_run(source_id)
    repository.delete_run(source_id)
    for i in range(101):
        run_id = f"r{i:03}"
        repository.create_group(run_id, {
            **source,
            "eval_run_id": run_id,
            "created_at": "2026-01-01T00:00:00+00:00" if i else "2026-01-02T00:00:00+00:00",
        })
    response = c.get("/v1/runs", headers=AUTH)
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"runs"}
    assert [row["run_id"] for row in response.json()["runs"]] == [
        "r000", *(f"r{i:03}" for i in range(100, 0, -1)),
    ]


def test_factory_prices_are_lazy_without_cloud(services):
    from helpers.app import ENV
    from onolys_engine import PriceBook

    from onolys_eval_backend.app import EvalServices
    from onolys_eval_backend.config import EvalConfig

    factory = EvalServices(EvalConfig(**ENV))
    assert "prices" not in factory.__dict__
    assert isinstance(factory.prices, PriceBook)
    assert "session_bucket" not in factory.__dict__ and "repository" not in factory.__dict__
