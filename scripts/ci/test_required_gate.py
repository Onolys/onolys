"""The required gate fails closed for selected checks and the PR time budget."""
import datetime as dt

import pytest

from required_gate import elapsed_from_jobs, validate


def needs():
    return {
        "changes": {"result": "success", "outputs": {
            "engine": "true", "api": "true", "web": "true", "infra": "true",
        }},
        **{name: {"result": "success"} for name in (
            "guards", "engine", "api-unit", "api-emulator", "api-coverage", "api-rules",
            "api-image", "web", "web-e2e", "infra",
        )},
    }


def test_selected_api_checks_must_succeed():
    checks = needs()
    assert validate(checks, "workflow_dispatch", 0) == []
    for name in ("api-unit", "api-emulator", "api-coverage", "api-rules", "api-image"):
        broken = {**checks, name: {"result": "skipped"}}
        assert any(name in error for error in validate(broken, "workflow_dispatch", 0))


def test_pr_runtime_image_can_skip_but_auth_emulator_cannot():
    checks = needs()
    checks["api-image"]["result"] = "skipped"
    assert validate(checks, "pull_request", 290) == []
    checks["api-emulator"]["result"] = "skipped"
    assert any("api-emulator" in error for error in validate(checks, "pull_request", 290))


@pytest.mark.parametrize("result", [None, "skipped", "failure", "cancelled"])
def test_api_only_pr_requires_browser_success(result):
    checks = needs()
    checks["changes"]["outputs"]["web"] = "false"
    checks["web"]["result"] = "skipped"
    checks["api-image"]["result"] = "skipped"
    assert validate(checks, "pull_request", 290) == []
    if result is None:
        del checks["web-e2e"]
    else:
        checks["web-e2e"]["result"] = result
    assert any("web-e2e" in error for error in validate(checks, "pull_request", 290))


def test_pr_budget_reserves_ten_seconds():
    assert validate(needs(), "pull_request", 290) == []
    assert any("budget exceeded" in error for error in validate(needs(), "pull_request", 290.1))


def test_pr_path_starts_at_first_running_job_and_rejects_partial_data():
    now = dt.datetime(2026, 11, 29, tzinfo=dt.UTC)
    jobs = [{"status": "completed", "conclusion": "success", "started_at":
             (now - dt.timedelta(seconds=42)).isoformat()}]
    assert elapsed_from_jobs({"total_count": 1, "jobs": jobs}, now) == 42
    with pytest.raises(RuntimeError, match="incomplete job list"):
        elapsed_from_jobs({"total_count": 2, "jobs": jobs}, now)
