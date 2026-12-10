"""The public contract: docs endpoints, path rules, error models,
rating issue details, committed contract files."""

import json
import re
from http import HTTPStatus
from pathlib import Path

import gen_contracts
import jsonschema
import pytest
from helpers.audio import alice_headers

from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ERROR_CODES, ErrorResponse

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]
ALLOWED_PATH_PARAMS = {"id", "run_id", "report_id", "version"}


@pytest.fixture
def doc(firestore_client) -> dict:
    return json.loads(gen_contracts.render())


def _ops(doc):
    for path, item in doc["paths"].items():
        for method, op in item.items():
            yield path, method, op


async def test_openapi_and_docs_answer_200_without_auth(client):
    r = await client.get("/v1/openapi.json")
    assert r.status_code == 200 and r.json()["openapi"].startswith("3.")
    d = await client.get("/v1/docs")
    assert d.status_code == 200 and d.headers["content-type"].startswith("text/html")
    js = await client.get("/v1/docs/redoc.standalone.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
    assert len(js.content) > 500_000


async def test_docs_page_references_no_other_host(client):
    html = (await client.get("/v1/docs")).text
    assert "<script" in html
    assert not re.findall(r"https?://", html), "docs page must not name any host"
    for src in re.findall(r'(?:src|href)=["\']([^"\']+)', html):
        assert src.startswith("/v1/"), src
    assert "/v1/openapi.json" in html and "cdn" not in html.lower()


def test_openapi_is_the_committed_file(doc, firestore_client):
    assert (ROOT / "onolys/api/openapi.json").read_text() == gen_contracts.render()


def test_forbidden_paths_absent_and_path_params_named(doc):
    for path in doc["paths"]:
        assert not re.match(r"^/v1/(presets|dashboard|reports)(/|$)", path), path
        for name in re.findall(r"{(\w+)}", path):
            assert name in ALLOWED_PATH_PARAMS, (path, name)
    assert "/v1/sessions/{id}/reports/{version}" in doc["paths"]
    assert "/v1/runs/{run_id}" in doc["paths"]


def test_operation_ids_unique_and_stable(doc):
    ids = [op["operationId"] for _, _, op in _ops(doc)]
    assert len(ids) == len(set(ids)) and all(re.fullmatch(r"[a-z][A-Za-z]+", i) for i in ids)


def _err_ref(op, status):
    r = op["responses"].get(status)
    assert r is not None, (op["operationId"], status, sorted(op["responses"]))
    ref = r["content"]["application/json"]["schema"]["$ref"]
    assert ref == "#/components/schemas/ErrorResponse"


def test_documented_errors_use_the_response_model(doc):
    for _, _, op in _ops(doc):
        assert "default" not in op["responses"], op["operationId"]
        for status, response in op["responses"].items():
            if int(status) >= 400:
                _err_ref(op, status)
                assert response["description"] == HTTPStatus(int(status)).phrase


def test_route_specific_error_statuses_match_the_requests(doc):
    paths = doc["paths"]
    _err_ref(paths["/v1/sessions"]["post"], "404")
    _err_ref(paths["/v1/sessions"]["get"], "422")
    _err_ref(paths["/v1/sessions/{id}"]["get"], "503")
    _err_ref(paths["/v1/sessions"]["post"], "413")
    _err_ref(paths["/v1/sessions/{id}/rating"]["put"], "409")
    complete_audio = paths["/v1/sessions/{id}/audio/complete"]["post"]
    _err_ref(complete_audio, "429")
    _err_ref(complete_audio, "409")
    assert "`change_goal_required`" in complete_audio["description"]
    _err_ref(paths["/v1/interviews"]["post"], "429")
    _err_ref(paths["/v1/auth/email/verification"]["post"], "503")
    _err_ref(paths["/v1/auth/email/password-reset"]["post"], "422")
    assert "429" not in paths["/v1/sessions/{id}/cancel"]["post"]["responses"]
    assert "401" not in paths["/v1/auth/email/password-reset"]["post"]["responses"]


def test_error_catalogues_are_global_and_come_from_the_registry(doc):
    description = doc["info"]["description"]
    request_catalogue, background_catalogue = description.split("## Background errors")
    for member in ErrorCode:
        if member.eval_error or member.log_only:
            assert f"`{member.code}`" not in description
        elif member.job_only:
            assert f"- `{member.code}`: {member.message}" in background_catalogue
            assert f"- `{member.code}`:" not in request_catalogue
        else:
            entry = f"- `{member.code}` ({member.http_status}): {member.message}"
            assert entry in request_catalogue
    assert "`items[].error_code`" in background_catalogue
    assert "`error.code`" in background_catalogue
    assert "`upload_failed`" in background_catalogue
    assert "`run_failed` is recorded on the run" in background_catalogue
    for _, _, op in _ops(doc):
        assert "## Background errors" not in op.get("description", "")


def test_idempotency_key_documented(doc):
    op = doc["paths"]["/v1/sessions"]["post"]
    (h,) = [p for p in op["parameters"] if p["name"] == "Idempotency-Key"]
    assert h["in"] == "header" and h["description"]


async def test_rating_invalid_details_carry_issue_codes(client, schema):
    sid = (await client.post("/v1/sessions", json={}, headers=alice_headers())).json()["session"]["id"]
    card = {
        "change_goal": "x",
        "globals": {"cct": {"score": 3, "reason": "y" * 1001}},
        "extra_key": 1,
    }
    r = await client.put(
        f"/v1/sessions/{sid}/rating", json={"final": True, "card": card}, headers=alice_headers()
    )
    assert r.status_code == 422
    body = r.json()
    jsonschema.validate(body, schema)
    assert {d["issue"] for d in body["details"]} == {"too_long", "unknown_key"}
    assert {d["code"] for d in body["details"]} == {"rating_invalid"}
    assert all("field" not in d for d in body["details"])
    assert "y" * 10 not in json.dumps(body)  # never card text
    # draft autosave too
    r = await client.put(
        f"/v1/sessions/{sid}/rating", json={"final": False, "card": card}, headers=alice_headers()
    )
    assert r.status_code == 422
    assert r.json()["details"][0]["issue"] == "unknown_key"


def test_error_schema_matches_model(schema):
    item = schema["properties"]["details"]["items"]["properties"]
    assert set(item) == {"code", "message", "issue", "period"}
    model = ErrorResponse.model_json_schema()["$defs"]["ErrorDetailModel"]["properties"]
    assert set(model) == set(item)
    assert item["code"]["enum"] == model["code"]["enum"] == list(ERROR_CODES)


def test_contract_files_committed_and_current():
    rendered = gen_contracts.render_all()
    for name, text in rendered.items():
        assert (ROOT / "docs/contracts/public" / name).read_text() == text, name
    assert {
        "sessions/session-detail.schema.json",
        "sessions/create-session-request.schema.json",
        "runs/report-view.schema.json",
    } <= rendered.keys()
