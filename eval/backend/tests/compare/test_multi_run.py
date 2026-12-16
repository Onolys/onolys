import pytest
from compare.data import load_scenario
from helpers.app import AUTH, client
from helpers.compare_edits import edit_report
from helpers.compare_seed import seed
from helpers.errors import assert_registry_error
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.compare.cache import CompareCache


def selections(services, count, *, omit_last=False):
    runs = []
    for i in range(count):
        scenario = load_scenario("lines")
        scenario["engines"] = ["miti"]
        scenario["combos"] = scenario["combos"][:1]
        if omit_last and i == 1:
            scenario["status"] = "partial"
            last = scenario["sessions"][-1]["dataset_session_id"]
            for cell in scenario["cells"]:
                if cell["session"] == last:
                    cell.update(status="failed", error="upstream_unavailable")
        run = seed(services, scenario, eval_run_id=f"compare-test-{i}", engine_version=i + 1)
        runs.append(run)
    return runs


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_compares_same_items_across_launch_settings(native_services, count):
    runs = selections(native_services, count, omit_last=True)
    assert all(run.sids == runs[0].sids for run in runs)
    ids = [run.eval_run_id for run in runs]
    http = client(services=native_services)
    params = {"runs": ",".join(reversed(ids))}
    report = http.get("/v1/compare/reports/overview", params=params, headers=AUTH)
    assert report.status_code == 200, report.text
    meta = report.json()["meta"]
    assert meta["run_ids"] == list(reversed(ids))
    assert [combo["combo_key"] for combo in meta["combos"]] == meta["run_ids"]
    assert meta["pairing"] == {"paired": 2 if count == 1 else 1, "of": 2}
    assert meta["header"]["pairing"] == meta["pairing"]
    assert len({combo["label"] for combo in meta["combos"]}) == count
    assert all(combo["engine"] == "miti" and "failed_units" in combo for combo in meta["combos"])
    if count > 1:
        assert all(f"(engine-v{combo['engine_version']})" in combo["label"] for combo in meta["combos"])
        assert next(combo for combo in meta["combos"] if combo["combo_key"] == ids[1])[
            "status"] == "partial"

    matches = http.get("/v1/compare/line-matches", params=params, headers=AUTH)
    assert matches.json()["sessions"] == meta["header"]["line_sessions"]
    table = http.get("/v1/compare/line-table", params=params, headers=AUTH)
    assert table.status_code == 200, table.text
    *session_rows, all_row = table.json()["rows"]
    assert [row["session_id"] for row in session_rows] == runs[0].items
    assert all_row["session_id"] == "all"
    for row, match in zip(session_rows, matches.json()["sessions"], strict=True):
        assert row["human"]["aligned"] == match["matched_lines"]
        assert list(row["runs"]) == list(reversed(ids))
    leaderboard = next(s for s in report.json()["sections"] if s["id"] == "leaderboard")
    overview_scores = {r["combo"]: r["value"] for r in leaderboard["rows"]
                       if r["metric"] == "line_accuracy"}
    assert {key: cell["value"] for key, cell in all_row["runs"].items()} == overview_scores
    if count > 1:
        assert all_row["human"] == session_rows[0]["human"]
        assert session_rows[-1]["runs"][ids[1]]["na"] == {"reason": "no result"}

    lines = http.get("/v1/compare/lines", params={**params, "session": "all"}, headers=AUTH)
    both = lines.json()["sessions"]
    assert [s["session_id"] for s in both] == runs[0].items
    last = both[-1]
    if count > 1:
        assert last["lanes"][ids[1]] == {
            "missing": "no result", "n": 0, "repeats": 0, "repeat_indices": [], "turns": {}, "reasons": {},
            "supports_reasons": True,
        }
    params["session"] = last["session_id"]
    one = http.get("/v1/compare/lines", params=params, headers=AUTH)
    assert one.json() == last
    params["turn_id"] = last["turns"][0]["id"]
    turn = http.get("/v1/compare/turn", params=params, headers=AUTH)
    assert turn.status_code == 200, turn.text
    assert set(turn.json()["combos"]) == set(ids)
    if count > 1:
        assert turn.json()["combos"][ids[1]]["missing"] == "no result"


def test_line_comparison_distinguishes_same_version_runs(native_services):
    first, second = selections(native_services, 2)
    repository = native_services.repository
    repository.update_run(second.eval_run_id, {"engine_version": 1})
    ids = [first.eval_run_id, second.eval_run_id]
    http = client(services=native_services)
    response = http.get("/v1/compare/lines", params={
        "runs": ",".join(ids), "session": first.items[0],
    }, headers=AUTH)
    assert response.status_code == 200, response.text
    payload = response.json()
    spec = first.scenario["sessions"][0]
    span = spec["coded_span"]
    expected = spec["transcript"]["turns"][span["start_turn"]:span["end_turn"]]
    assert [turn["id"] for turn in payload["turns"]] == [turn["id"] for turn in expected]
    assert len({combo["label"] for combo in payload["combos"]}) == 2
    labels = {combo["combo_key"]: combo["label"] for combo in payload["combos"]}
    assert labels[ids[0]].endswith("(engine-v1) · Run 1")
    assert labels[ids[1]].endswith("(engine-v1) · Run 2")
    assert not any(rid in label for rid in ids for label in labels.values())
    assert set(payload["lanes"]) == {"human", *ids}
    report = http.get("/v1/compare/reports/overview", params={
        "runs": ",".join(reversed(ids)),
    }, headers=AUTH)
    assert report.status_code == 200, report.text
    overview = report.json()
    assert overview["meta"]["run_ids"] == list(reversed(ids))
    assert {combo["combo_key"]: combo["label"] for combo in overview["meta"]["combos"]} == labels
    leaderboard = next(section for section in overview["sections"] if section["id"] == "leaderboard")
    accuracy = [row for row in leaderboard["rows"] if row["metric"] == "line_accuracy"]
    assert sorted(row["combo"] for row in accuracy) == sorted(ids)
    assert all(row["value"] is not None for row in accuracy)


@pytest.mark.parametrize("status", ["partial", "cancelled"])
def test_compare_exposes_repeat_shortfall_even_when_all_interviews_pair(native_services, status):
    scenario = load_scenario("lines")
    scenario["engines"] = ["miti"]
    scenario["combos"] = scenario["combos"][:1]
    scenario["status"] = status
    if status == "cancelled":
        scenario["cancelled_at"] = "2026-11-25T01:00:00Z"
    for cell in scenario["cells"]:
        if cell["repeat"] >= 1:
            cell.update(status="failed" if status == "partial" else "cancelled",
                        error="invalid_parameters" if status == "partial" else None)
    incomplete = seed(native_services, scenario, eval_run_id="compare-incomplete")
    complete = selections(native_services, 1)[0]
    report = client(services=native_services).get("/v1/compare/reports/overview", params={
        "runs": f"{incomplete.eval_run_id},{complete.eval_run_id}",
    }, headers=AUTH)
    assert report.status_code == 200, report.text
    meta = report.json()["meta"]
    assert meta["pairing"] == {"paired": 2, "of": 2}
    assert meta["coverage"]["eval_status"] == "partial"
    assert meta["coverage"]["cancelled_at"] == scenario["cancelled_at"]
    assert meta["header"]["progress"] == {"done_units": 8, "total_units": 12}


def test_interview_can_be_opened_by_same_id_after_dropping_anchor_run(native_services):
    first, second = selections(native_services, 2)
    http = client(services=native_services)
    params = {"runs": f"{first.eval_run_id},{second.eval_run_id}"}
    report = http.get("/v1/compare/reports/overview", params=params, headers=AUTH)
    assert report.status_code == 200, report.text
    matches = report.json()["meta"]["header"]["line_sessions"]
    focused = min(matches, key=lambda item: item["matched_lines"])
    assert focused["matched_lines"] < max(item["matched_lines"] for item in matches)
    params["session"] = focused["session_id"]
    original = http.get("/v1/compare/lines", params=params, headers=AUTH)
    assert original.status_code == 200, original.text
    narrowed = http.get("/v1/compare/lines", params={**params, "runs": second.eval_run_id},
                        headers=AUTH)
    assert narrowed.status_code == 200, narrowed.text
    assert narrowed.json()["session_id"] == original.json()["session_id"]
    assert narrowed.json()["turns"] == original.json()["turns"]


def test_compare_rejects_invalid_selection(native_services):
    first, second = selections(native_services, 2)
    ids = f"{first.eval_run_id},{second.eval_run_id}"
    http = client(services=native_services)
    path = "/v1/compare/reports"

    def error(params, code):
        assert_registry_error(http.get(path, params=params, headers=AUTH), code)

    error({"runs": "a,b,c,d,e"}, ErrorCode.INVALID_PARAMETERS)
    error({"runs": ""}, ErrorCode.INVALID_PARAMETERS)
    error({"runs": "a,a"}, ErrorCode.INVALID_PARAMETERS)
    error({"runs": "a,,b"}, ErrorCode.INVALID_PARAMETERS)
    error({"runs": "missing"}, ErrorCode.NOT_FOUND)
    repository = native_services.repository
    saved_hash = repository.get_run(second.eval_run_id)["session_set_hash"]
    repository.update_run(second.eval_run_id, {"session_set_hash": "different"})
    error({"runs": ids}, ErrorCode.INVALID_PARAMETERS)
    for status in ("queued", "running", "deleting"):
        repository.update_run(second.eval_run_id, {"status": status, "session_set_hash": saved_hash})
        error({"runs": ids}, ErrorCode.INVALID_STATE)
    for endpoint in ("reports", "reports/overview", "line-matches", "lines", "turn", "reasoning"):
        response = http.get(f"/v1/compare/{endpoint}",
                            params={"runs": ids, "combos": ""}, headers=AUTH)
        assert response.status_code == 422, response.text


@pytest.mark.parametrize("run_id", [".", "..", "__reserved__", "a/b", "a b", "é", "a\x00", "a" * 1024])
def test_compare_rejects_malformed_ids_before_repository_lookup(native_services, monkeypatch, run_id):
    def unexpected_lookup(run_id):
        pytest.fail(f"Unexpected repository lookup for {run_id!r}")

    monkeypatch.setattr(native_services.repository, "get_run", unexpected_lookup)
    http = client(services=native_services)
    response = http.get("/v1/compare/reports", params={"runs": f"a,{run_id}"}, headers=AUTH)
    assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)


def test_cache_uses_unordered_run_ids_and_expires_if_any_run_is_active():
    clock = [0.0]
    cache = CompareCache(clock=lambda: clock[0])
    cells = [{"run_id": "cell-a", "combo_key": "a", "sid": "item", "repeat": 0,
              "attempt": 0, "status": "done"}]
    active = {"b": "running", "a": "done"}
    cache.put(active, cells, "active projection")
    assert cache.get({"a": "done", "b": "running"}, cells) == "active projection"
    clock[0] = 10.0
    assert cache.get(active, cells) is None
    finished = {"b": "partial", "a": "done"}
    cache.put(finished, cells, "terminal projection")
    clock[0] = 1000.0
    assert cache.get(finished, cells) == "terminal projection"
    assert cache.get({"a": "partial", "b": "done"}, cells) is None


def test_compare_excludes_unreadable_cell_when_a_report_tip_is_invalid(native_services, caplog):
    scenario = load_scenario("lines")
    scenario["engines"] = ["miti"]
    scenario["combos"] = scenario["combos"][:1]
    saved = seed(native_services, scenario, eval_run_id="compare-malformed-tip")
    cell_id = saved.cell_id(0, "miti", "A")
    edit_report(saved, cell_id, lambda report: report.update(tips=[{"rank": 1}]))

    response = client(services=native_services).get(
        "/v1/compare/reports/overview", params={"runs": saved.eval_run_id}, headers=AUTH,
    )

    assert response.status_code == 200, response.text
    assert {
        "combo_key": saved.eval_run_id,
        "session_id": saved.items[0],
        "repeat": 0,
        "reason": "unparseable",
    } in response.json()["meta"]["excluded"]
    (record,) = (r for r in caplog.records if r.message == "report_tip_invalid")
    assert record.fields == {"run_id": cell_id, "exc_class": "InvalidReportTip"}


@pytest.mark.parametrize("change", ["change_goal", "language", "coded_span", "gold", "transcript"])
def test_compare_only_matches_unchanged_session_inputs(native_services, change):
    scenario = load_scenario("lines")
    scenario["engines"] = ["miti"]
    scenario["combos"] = scenario["combos"][:1]
    if change == "coded_span":
        first = seed(native_services, scenario, eval_run_id="compare-original", with_gold=False)
        scenario["sessions"][0]["coded_span"] = {"start_turn": 2, "end_turn": 11}
    elif change in {"gold", "transcript"}:
        first = selections(native_services, 1)[0]
        entry = scenario["sessions"][0]
        if change == "gold":
            entry["gold"]["source"]["sha256"] = "b" * 64
        else:
            entry["transcript"]["turns"][-1]["text"] += " An edited last turn."
    else:
        first = selections(native_services, 1)[0]
        scenario[change] = "a different goal" if change == "change_goal" else "fr"
    other = seed(native_services, scenario, eval_run_id="compare-variant",
                 with_gold=change != "coded_span")
    response = client(services=native_services).get(
        "/v1/compare/reports/overview",
        params={"runs": f"{first.eval_run_id},{other.eval_run_id}"}, headers=AUTH)
    if change in {"coded_span", "gold", "transcript"}:
        assert response.status_code == 200, response.text
        assert list(response.json()["meta"]["session_labels"]) == first.items[1:]
    else:
        assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)


def test_compare_discloses_experiment_differences(native_services):
    scenario = load_scenario("lines")
    scenario["engines"] = ["oneshot-single"]
    scenario["combos"] = scenario["combos"][:1]
    first = selections(native_services, 1)[0]
    other = seed(native_services, scenario, eval_run_id="compare-experiment")
    response = client(services=native_services).get(
        "/v1/compare/reports/overview",
        params={"runs": f"{first.eval_run_id},{other.eval_run_id}"}, headers=AUTH)
    assert response.status_code == 200, response.text
    assert {c["engine"] for c in response.json()["meta"]["combos"]} == {"miti", "oneshot-single"}


def test_coding_views_only_expose_shared_sessions(native_services):
    scenario = load_scenario("lines")
    scenario["engines"] = ["miti"]
    scenario["combos"] = scenario["combos"][:1]
    failed_item = scenario["sessions"][0]["dataset_session_id"]
    full = seed(native_services, {
        **scenario,
        "status": "partial",
        "cells": [dict(cell, status="failed", error="upstream_unavailable")
                  if cell["session"] == failed_item else cell for cell in scenario["cells"]],
    }, eval_run_id="compare-full")
    scenario["sessions"] = scenario["sessions"][1:]
    item = scenario["sessions"][0]["dataset_session_id"]
    scenario["cells"] = [cell for cell in scenario["cells"] if cell["session"] == item]
    subset = seed(native_services, scenario, eval_run_id="compare-subset", engine_version=2)
    http = client(services=native_services)
    params = {"runs": f"{subset.eval_run_id},{full.eval_run_id}"}
    overview = http.get("/v1/compare/reports/overview", params=params, headers=AUTH)
    assert overview.status_code == 200, overview.text
    report = overview.json()
    meta = report["meta"]
    assert list(meta["session_labels"]) == subset.items
    assert meta["header"]["sessions"] == 1
    assert meta["header"]["progress"] == {"done_units": 6, "total_units": 6}
    assert meta["pairing"] == {"paired": 1, "of": 1}
    assert meta["coverage"] == {
        "eval_status": "done", "cancelled_at": None, "runs_done": 6, "runs_total": 6,
    }
    assert all(combo["failed_units"] == 0 for combo in meta["combos"])
    assert all(excluded["session_id"] == subset.items[0] for excluded in meta["excluded"])
    leaderboard = next(section for section in report["sections"] if section["id"] == "leaderboard")
    costs = [row for row in leaderboard["rows"] if row["metric"] == "ops_cost"]
    assert len(costs) == 2
    assert all(row["n"] == 3 and row["value"] > 0 for row in costs)
    assert costs[0]["value"] == pytest.approx(costs[1]["value"])
    # The terminal cache reuses the shared projection across requests and reversed run order.
    reversed_runs = {"runs": f"{full.eval_run_id},{subset.eval_run_id}"}
    reverse = http.get("/v1/compare/reports/overview", params=reversed_runs, headers=AUTH)
    assert reverse.status_code == 200, reverse.text
    assert reverse.json()["meta"]["header"] == meta["header"]
    for view in ("line-matches", "lines", "globals"):
        response = http.get(f"/v1/compare/{view}", params=params, headers=AUTH)
        assert response.status_code == 200, response.text
        assert [row["session_id"] for row in response.json()["sessions"]] == subset.items
    table = http.get("/v1/compare/line-table", params=params, headers=AUTH)
    assert table.status_code == 200, table.text
    assert [row["session_id"] for row in table.json()["rows"]] == [*subset.items, "all"]
    unavailable = http.get("/v1/compare/lines", params={**params, "session": full.items[0]},
                           headers=AUTH)
    assert_registry_error(unavailable, ErrorCode.NOT_FOUND)
