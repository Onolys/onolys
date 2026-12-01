import subprocess
import sys

import pytest

from onolys_eval.cli import main


@pytest.mark.parametrize("command", [[], ["fetch"], ["convert"], ["upload"]])
def test_module_help(command):
    result = subprocess.run(
        [sys.executable, "-m", "onolys_eval", *command, "--help"],
        check=False, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout
    if not command:
        assert "{fetch,convert,upload}" in result.stdout


def test_console_entry_point_help():
    result = subprocess.run(["onolys-eval", "--help"], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "fetch" in result.stdout


def test_convert_dispatches_the_cache_session_and_warning_policy(monkeypatch, tmp_path):
    from onolys_eval import convert

    calls = []

    def convert_fixture(dataset, cache, session, **options):
        calls.append((dataset, cache, session, options))
        return 0

    monkeypatch.setattr(convert, "convert_dataset", convert_fixture)
    assert main([
        "convert", "synthetic", "--cache", str(tmp_path), "--session", "sample",
        "--dump", "--allow-warnings",
    ]) == 0
    assert calls == [("synthetic", tmp_path, "sample", {"dump": True, "allow_warnings": True})]


@pytest.mark.parametrize("operation", ["fetch", "upload"])
def test_dataset_transfer_dispatches_the_validated_manifest(monkeypatch, tmp_path, capsys, operation):
    from onolys_eval import fetch, manifest, upload

    dataset = object()
    calls = []

    def load_fixture(path):
        assert path.parts[-3:] == ("datasets", "synthetic", "manifest.yaml")
        return dataset

    def transfer_fixture(value, cache):
        calls.append((value, cache))
        return tmp_path / "raw" if operation == "fetch" else 3

    monkeypatch.setattr(manifest, "load_manifest", load_fixture)
    module = fetch if operation == "fetch" else upload
    monkeypatch.setattr(module, f"{operation}_dataset", transfer_fixture)
    assert main([operation, "synthetic", "--cache", str(tmp_path)]) == 0
    assert calls == [(dataset, tmp_path)]
    expected = "reference assets cached" if operation == "fetch" else "uploaded 3 objects"
    assert expected in capsys.readouterr().out


def test_cli_ids_use_the_contract_pattern_and_manifest_path(monkeypatch):
    import onolys_eval.manifest as manifest_module
    from onolys_eval.convert import manifest_path_for

    seen = []
    monkeypatch.setattr(manifest_module, "load_manifest", lambda path: seen.append(path) or 1 / 0)
    with pytest.raises(SystemExit):
        main(["fetch", "Bad_ID"])
    with pytest.raises(ZeroDivisionError):
        main(["fetch", "good-id"])
    assert seen == [manifest_path_for("good-id")]
