"""Browser schema generation runs without a backend deployment or cloud credentials."""

import json
import runpy
from pathlib import Path

import google.auth
from onolys_api.utils.constants import MAX_UPLOAD_BYTES
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.constants import MAX_UNITS

GENERATOR = Path(__file__).resolve().parents[1] / "tools" / "gen_contract.py"


def test_offline_generator_writes_the_browser_contract(monkeypatch, capsys):
    def unexpected_credentials(*args, **kwargs):
        raise AssertionError("Schema generation must not look up cloud credentials")

    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setattr(google.auth, "default", unexpected_credentials)
    runpy.run_path(str(GENERATOR), run_name="__main__")
    schema = json.loads(capsys.readouterr().out)

    assert all(path.startswith("/v1/") for path in schema["paths"])
    for path, model in (
        ("/v1/runs", "RunHistory"),
        ("/v1/runs/{run_id}", "RunDetail"),
        ("/v1/compare/reasoning", "CompareReasoning"),
        ("/v1/compare/reports/{tab_id}", "Report"),
    ):
        response = schema["paths"][path]["get"]["responses"]["200"]["content"]
        assert response["application/json"]["schema"]["$ref"].endswith(f"/{model}")

    duplicate = schema["components"]["schemas"]["DuplicateMatch"]
    assert set(duplicate["required"]) == {"code", "message", "matches"}

    target = schema["paths"]["/v1/uploads/audio"]["post"]
    rejected = target["responses"]["413"]["content"]["application/json"]["schema"]
    assert rejected["$ref"].endswith("/ErrorResponse")
    assert set(schema["components"]["schemas"]["ErrorResponse"]["required"]) == {"error"}
    audio = target["requestBody"]["content"]
    assert audio["application/json"]["schema"]["properties"]["size"]["maximum"] == (
        MAX_UPLOAD_BYTES
    )
    assert schema["x-eval-web"]["MAX_UNITS"] == MAX_UNITS
    catalog = schema["x-eval-web"]["ERROR_CATALOG"]
    for wire_code, entry in catalog.items():
        code = ErrorCode.from_code(wire_code)
        if code is not None:
            assert entry["explanation"] == code.message
    for legacy, code in {
        "provider_unavailable": ErrorCode.UPSTREAM_UNAVAILABLE,
        "provider_error": ErrorCode.INTERNAL_ERROR,
        "timeout": ErrorCode.DEADLINE_EXCEEDED,
    }.items():
        assert catalog[legacy]["explanation"] == code.message
        assert catalog[legacy]["fix"]
