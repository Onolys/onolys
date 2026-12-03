"""`python onolys/api/tools/gen_contracts.py`: write mode, --check mode, staleness detection."""

import json

import gen_contracts
import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(gen_contracts, "OUT_DIR", tmp_path)
    monkeypatch.setattr(gen_contracts, "DEFAULT_OUT", tmp_path / "openapi.json")
    return tmp_path


def test_write_mode_emits_one_schema_per_model(out):
    assert gen_contracts.main([]) == 0
    names = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    assert names == set(gen_contracts.render_all()) | {"openapi.json"}
    assert {f"{key}.schema.json" for key in gen_contracts.MODELS} <= names
    assert "rating/rating-card.schema.json" in names
    assert "errors/public-error-response.schema.json" not in names
    doc = json.loads((out / "runs/run-request.schema.json").read_text())
    assert doc["$id"] == "run-request.schema.json"
    assert doc["$schema"].endswith("2020-12/schema")


def test_check_passes_right_after_write(out):
    gen_contracts.main([])
    assert gen_contracts.main(["--check"]) == 0


def test_check_reports_missing_and_modified_files(out, capsys):
    gen_contracts.main([])
    (out / "openapi.json").write_text("{}\n")
    (out / "runs/run-view.schema.json").write_text("{}\n")
    (out / "rating/rating-view.schema.json").unlink()
    assert gen_contracts.main(["--check"]) == 1
    err = capsys.readouterr().err
    assert "runs/run-view.schema.json" in err and "rating/rating-view.schema.json" in err
    assert "openapi.json" in err
    assert "session-list.schema.json" not in err


def test_check_does_not_write(out):
    assert gen_contracts.main(["--check"]) == 1  # everything missing
    assert list(out.iterdir()) == []


def test_render_is_deterministic():
    assert gen_contracts.render_all() == gen_contracts.render_all()


@pytest.mark.filterwarnings("ignore:.*found in sys.modules:RuntimeWarning")
def test_module_entrypoint_exits_with_main_status(out, monkeypatch):
    import runpy
    import sys

    monkeypatch.setattr(sys, "argv", ["gen_contracts", "--check"])
    # runpy re-executes the module, so patching OUT_DIR on the old module does not apply;
    # the committed files must be fresh for this to exit 0 (also what CI asserts).
    with pytest.raises(SystemExit) as e:
        runpy.run_module("gen_contracts", run_name="__main__")
    assert e.value.code == 0
