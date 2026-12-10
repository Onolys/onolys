import json

import gen_contracts
import pytest

pytestmark = pytest.mark.unit


def test_openapi_deterministic_and_has_contract_components():
    a, b = gen_contracts.render(), gen_contracts.render()
    assert a == b and a.endswith("\n")
    doc = json.loads(a)
    assert doc["paths"]["/v1/healthz"]["get"]["operationId"] == "getHealthz"
    assert {"ErrorResponse", "Healthz"} <= set(doc["components"]["schemas"])
    assert a == json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def test_cli_stdout(capsys):
    assert gen_contracts.main(["--out", "-"]) == 0
    assert capsys.readouterr().out == gen_contracts.render()


def test_cli_writes_file(tmp_path):
    out = tmp_path / "o.json"
    gen_contracts.main(["--out", str(out)])
    assert out.read_text() == gen_contracts.render()


def test_authenticated_operations_document_auth_failures():
    doc = json.loads(gen_contracts.render())
    accepts_unverified = {"getMe", "sendVerificationEmail"}
    authenticated = {
        operation["operationId"]: operation["responses"]
        for item in doc["paths"].values()
        for operation in item.values()
        if operation.get("security")
    }
    assert accepts_unverified <= authenticated.keys()
    for operation_id, responses in authenticated.items():
        assert {"401", "503"} <= responses.keys(), operation_id
        assert ("403" in responses) == (operation_id not in accepts_unverified), operation_id


def test_schema_inspection_needs_no_network_or_adc(monkeypatch):
    import socket

    import google.auth

    def unavailable(*args, **kwargs):
        pytest.fail("schema inspection requested credentials or network")

    monkeypatch.setattr(google.auth, "default", unavailable)
    monkeypatch.setattr(socket.socket, "connect", unavailable)
    monkeypatch.delenv("FIRESTORE_EMULATOR_HOST", raising=False)
    monkeypatch.delenv("FIREBASE_AUTH_EMULATOR_HOST", raising=False)
    assert json.loads(gen_contracts.render())["openapi"].startswith("3.")


def test_explicit_openapi_output_does_not_write_public_schemas(tmp_path, monkeypatch):
    contracts = tmp_path / "contracts"
    monkeypatch.setattr(gen_contracts, "OUT_DIR", contracts)
    assert gen_contracts.main(["--out", str(tmp_path / "openapi.json")]) == 0
    assert not contracts.exists()
