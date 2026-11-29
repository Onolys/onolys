"""`engine/tools/regen_goldens.py`: offline re-keying of the golden replies."""

import json
import shutil

import pytest
from helpers.tools import load_tool

regen = load_tool("regen_goldens")

pytestmark = pytest.mark.unit


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """The golden dir and report copied to a temp dir, so nothing real is touched."""
    gold = tmp_path / "golden"
    shutil.copytree(regen.GOLD, gold)
    report = tmp_path / "report_no_rating.json"
    shutil.copy(regen.REPORT, report)
    monkeypatch.setattr(regen, "GOLD", gold)
    monkeypatch.setattr(regen, "REPORT", report)
    return gold, report


def snapshot(*paths):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}


def test_no_op_after_pinning_provenance_leaves_bytes_and_mtimes(sandbox):
    gold, report = sandbox
    # Protocol source moves may change provenance without changing a golden payload.
    assert set(regen.regenerate()) <= {report}
    before = snapshot(*gold.glob("*.json"), report)
    assert regen.regenerate() == []
    assert before == snapshot(*gold.glob("*.json"), report)


def test_replies_under_stale_keys_are_rekeyed_with_their_bytes_kept(sandbox):
    gold, _ = sandbox
    bytes_before = sorted(p.read_bytes() for p in gold.glob("*.json"))
    for i, p in enumerate(gold.glob("*.json")):
        p.rename(gold / f"{i:064d}.json")
    changed = regen.regenerate()
    assert changed
    assert sorted(p.read_bytes() for p in gold.glob("*.json")) == bytes_before
    assert not any(p.stem.startswith("0000") for p in gold.glob("*.json"))
    assert regen.regenerate() == []


def test_changed_volley_ids_are_rejected_before_anything_is_written(sandbox, tmp_path):
    gold, report = sandbox
    override = tmp_path / "responses.json"
    override.write_text(json.dumps({"v1-v10": {"volleys": [{"volley_id": "v999", "utterances": []}]}}))
    before = {p: p.read_bytes() for p in [*gold.glob("*.json"), report]}
    with pytest.raises(ValueError, match="volley"):
        regen.regenerate(responses=override)
    assert before == {p: p.read_bytes() for p in [*gold.glob("*.json"), report]}


def test_a_changed_report_content_is_refused(sandbox):
    _, report = sandbox
    doc = json.loads(report.read_text())
    doc["header"]["change_goal"] = "something else"
    report.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    with pytest.raises(ValueError, match="rebaseline"):
        regen.regenerate()


def test_a_missing_reply_needs_a_hand_authored_stub(sandbox):
    gold, _ = sandbox
    for p in gold.glob("*.json"):
        p.unlink()
    with pytest.raises(ValueError, match="--responses"):
        regen.regenerate()


@pytest.mark.parametrize("evaluation,calls", [("oneshot-single", 1), ("oneshot-split", 3)])
def test_oneshot_records_replayable_requests_and_is_idempotent(tmp_path, evaluation, calls):
    output = tmp_path / evaluation
    changed = regen.regenerate_oneshot(evaluation, output=output)
    assert len(changed) == calls + 1
    assert len(list((output / "recorded").glob("*.json"))) == calls
    payload = json.loads((output / "good_practice.json").read_text())
    assert payload["report"]["header"]["n_runs"] == 1
    before = snapshot(*changed)
    assert regen.regenerate_oneshot(evaluation, output=output) == []
    assert before == snapshot(*changed)
