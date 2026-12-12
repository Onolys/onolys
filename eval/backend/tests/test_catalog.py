"""Catalog wire behavior against synthetic metadata and real Firestore and shared local storage."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers.app import AUTH, ENV, Verifier
from helpers.errors import assert_registry_error
from helpers.native import manifest
from helpers.paths import MODELS_YAML, PROD_ROUTES_YAML, ROUTES_YAML
from helpers.runs import configure_services
from helpers.uploads import gold
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import Engine, RouteRegistry
from onolys_engine.support import load_models, load_registry, resolve_preset

from onolys_eval_backend import create_app
from onolys_eval_backend.app import EvalServices
from onolys_eval_backend.catalog import read_dataset
from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.constants import (
    CODING_TASK,
    DATASET_PREVIEW_TURNS,
    DETECT_ENGINE,
    DETECTION_TASK,
    SIGNED_URL_TTL_S,
)
from onolys_eval_backend.uploads.common import write_json


@pytest.fixture
def services(native_services, eval_routes):
    selected = configure_services(native_services)
    for path in selected.datasets.list_keys("datasets/"):
        selected.datasets.delete(path)
    return selected


@pytest.fixture
def catalog_services(tmp_path):
    """Dataset-bucket-only services: no Firestore emulator needed."""
    return EvalServices(
        EvalConfig(**ENV), blobs=LocalBlobStore(tmp_path / "blobs"), repository=object(),
        datasets=LocalBlobStore(tmp_path / "datasets"),
    )


def client(services=None, **env):
    return TestClient(create_app(
        EvalConfig(**{**ENV, **env}),
        verifier=Verifier({"sub": "alice", "email": "alice@example.com", "email_verified": True}),
        services=services,
    ))


def test_options_exact_ids_and_miti_default(services):
    c = client(services)
    response = c.get("/v1/options?mode=dataset", headers=AUTH)
    assert response.status_code == 200
    data = response.json()
    assert [e["id"] for e in data["engines"]] == Engine.evaluations()
    tasks = {t["id"]: t for t in data["tasks"]}
    assert set(tasks) == {CODING_TASK, DETECTION_TASK}
    assert tasks[DETECTION_TASK]["engines"] == []
    assert tasks[DETECTION_TASK]["model_kinds"] == ["chat", "classifier"]
    assert tasks[CODING_TASK]["engines"] == [e["id"] for e in data["engines"]]
    assert DETECT_ENGINE not in tasks[CODING_TASK]["engines"]
    assert data["engines"][0]["id"] == "miti"
    by_id = {engine["id"]: engine for engine in data["engines"]}
    lean = by_id["miti"]
    oneshot = by_id["oneshot-single"]
    split = by_id["oneshot-split"]
    parts = by_id["miti-parts"]
    jev = by_id["miti-jev"]
    assert lean["prod"] is True and "(prod)" in lean["label"]
    assert oneshot["engine"] == "oneshot-single" and split["engine"] == "oneshot-split"
    assert parts["engine"] == "miti-parts" and parts["prod"] is False
    assert jev["engine"] == "miti-jev" and jev["prod"] is False
    assert oneshot["prod"] is False and "(prod)" not in oneshot["label"]
    assert jev["model_kind"] == "classifier"
    assert all(entry["model_kind"] == "chat" for entry in (lean, oneshot, split, parts))
    assert oneshot["version"]
    assert data["defaults"] == {
        "engines": ["miti"], "selection": SELECTION,
        "label": "Claude / claude-sonnet-5-5 / low (prod)",
    }


SELECTION = {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["low"]}


def test_options_models_match_models_yaml(services):
    data = client(services).get("/v1/options", headers=AUTH).json()
    expected = [
        {"id": m.id, "label": m.label, "kind": m.kind, "context_tokens": m.context_tokens,
         "max_output_tokens": m.max_output_tokens,
         "tiers": [{"id": t.id, "efforts": list(t.efforts), "default_effort": t.default_effort}
                   for t in m.tiers.values()]}
        for m in load_models(MODELS_YAML).values()
    ]
    assert data["models"] == expected
    assert {m["id"]: m["kind"] for m in data["models"]} == {
        "claude": "chat", "gemini": "chat", "openai": "chat", "typesafe": "classifier",
    }


def test_default_selection_equals_resolved_mid_route_of_prod_config(services):
    registry = load_registry(PROD_ROUTES_YAML, env={})
    mid = resolve_preset("default", registry, {})[0]["mid"]
    services.prod_routes = registry
    data = client(services, DEFAULT_PRESET="default").get("/v1/options", headers=AUTH).json()
    tier = mid.litellm_id.split("/", 1)[1]
    effort = mid.extra_params["reasoning_effort"]
    sel = data["defaults"]["selection"]
    assert sel == {"models": ["claude"], "tiers": [tier], "efforts": [effort]}
    assert data["defaults"]["label"].endswith(f"{tier} / {effort} (prod)")


def test_prod_label_ignores_staging_routes_that_execution_uses(services, tmp_path):
    staging_mid = resolve_preset("default", load_registry(ROUTES_YAML, env={}), {})[0]["mid"]
    assert staging_mid.litellm_id.startswith("anthropic/")
    prod = tmp_path / "synthetic-prod.yaml"   # prod and staging share Claude now; a Gemini prod tells them apart
    prod.write_text(
        "mid:\n  litellm_id: gemini/gemini-4-neon\n  extra_params: {reasoning_effort: low}\n"
        "presets:\n  configured-prod: {}\n"
    )
    services.prod_routes = load_registry(prod, env={})
    data = client(services).get("/v1/options", headers=AUTH).json()
    assert data["defaults"]["selection"]["models"] == ["gemini"]
    assert "claude" not in data["defaults"]["label"].lower()


def test_prod_label_follows_a_synthetic_prod_routes_file(services, tmp_path):
    prod = tmp_path / "synthetic-prod.yaml"
    prod.write_text(
        "mid:\n  litellm_id: openai/gpt-6.1-sol\n  extra_params: {reasoning_effort: high}\n"
        "presets:\n  configured-prod: {}\n"
    )
    services.prod_routes = load_registry(prod, env={})
    data = client(services).get("/v1/options", headers=AUTH).json()
    assert data["defaults"]["selection"] == {
        "models": ["openai"], "tiers": ["gpt-6.1-sol"], "efforts": ["high"]}
    assert data["defaults"]["label"] == "OpenAI / gpt-6.1-sol / high (prod)"


def test_default_selection_follows_a_preset_overriding_mid(services):
    services.prod_routes = RouteRegistry(services.prod_routes.raw_routes, {
        "configured-prod": replace(services.prod_routes.presets["configured-prod"], routes={"mid": {
            "litellm_id": "gemini/gemini-4-neon", "extra_params": {"reasoning_effort": "high"},
        }}),
    })
    data = client(services).get("/v1/options", headers=AUTH).json()
    assert data["defaults"]["selection"] == {
        "models": ["gemini"], "tiers": ["gemini-4-neon"], "efforts": ["high"],
    }


def test_mid_route_outside_models_yaml_makes_options_unavailable(services):
    services.prod_routes = RouteRegistry({"mid": {"litellm_id": "anthropic/unknown-tier"}}, {})
    response = client(services, DEFAULT_PRESET="default").get("/v1/options", headers=AUTH)
    assert_registry_error(response, ErrorCode.UPSTREAM_UNAVAILABLE)


@pytest.mark.parametrize("has_gold", [False, True])
def test_upload_gold_does_not_change_engine_choices(services, has_gold):
    services.repository.create_upload("saved", {"has_gold": has_gold, "owner_uid": "alice"})
    c = client(services)
    data = c.get("/v1/options?mode=upload&upload_id=saved&has_gold=true", headers=AUTH).json()
    assert [e["id"] for e in data["engines"]] == Engine.evaluations()
    assert data["defaults"]["engines"] == ["miti"]
    data = c.get("/v1/options?mode=upload&has_gold=true", headers=AUTH).json()
    assert "human" not in [e["id"] for e in data["engines"]]


def test_missing_upload_and_invalid_mode(services):
    c = client(services)
    assert c.get("/v1/options?mode=upload&upload_id=missing", headers=AUTH).status_code == 404
    assert c.get("/v1/options?mode=unknown", headers=AUTH).status_code == 422


def test_dataset_list_detail_and_gold_presence(services):
    source = manifest()
    write_json(services.datasets, "datasets/synthetic/manifest.json", source)
    write_json(services.datasets, "datasets/synthetic/one/gold.json", {})
    write_json(services.datasets, "datasets/synthetic/one/transcript.json", {})
    write_json(services.datasets, "datasets/ignored/nested/manifest.json", source)
    write_json(services.session_bucket, "eval-uploads/ignored/manifest.json", source)
    c = client(services)
    response = c.get("/v1/datasets", headers=AUTH)
    assert response.status_code == 200
    expected = {k: v for k, v in source.items() if k != "sessions"}
    assert response.json() == {"datasets": [{"label_scheme": None, "language": "en", **expected, "session_count": 1, "supported_tasks": [CODING_TASK, DETECTION_TASK]}], "errors": []}
    row = response.json()["datasets"][0]
    assert row["source_media"] == ["video", "transcript"] and row["transcript_origin"] == "human"
    assert row["labels_summary"] == "MITI counts" and row["miti_version"] == "4.2.1"
    detail = c.get("/v1/datasets/synthetic", headers=AUTH)
    assert detail.status_code == 200
    result = detail.json()
    assert result["source_media"] == ["video", "transcript"]
    assert result["dataset_id"] == "synthetic"
    session = result["sessions"][0]
    assert session["session_id"] == "one" and session["has_gold"] is True
    assert session["coded_span"] == source["sessions"][0]["coded_span"]
    assert session["change_goal"] == "Test goal"
    services.datasets.delete("datasets/synthetic/one/gold.json")
    assert c.get("/v1/datasets/synthetic", headers=AUTH).json()["sessions"][0]["has_gold"] is False
    assert c.get("/v1/datasets/missing", headers=AUTH).status_code == 404


@pytest.mark.parametrize("change", ["extra", "identity", "span", "format"])
def test_one_bad_manifest_keeps_list_and_reports_error(catalog_services, change, caplog):
    source = deepcopy(manifest())
    if change == "extra":
        source["private-secret"] = "must-never-leak"
    elif change == "identity":
        source["dataset_id"] = "different"
    elif change == "format":
        source["source_format"] = "must-never-leak"
    else:
        source["sessions"][0]["coded_span"] = {"start_turn": 10, "end_turn": 1}
    write_json(catalog_services.datasets, "datasets/good/manifest.json", {**manifest(), "dataset_id": "good"})
    write_json(catalog_services.datasets, "datasets/synthetic/manifest.json", source)
    c = client(catalog_services)
    with caplog.at_level("ERROR"):
        response = c.get("/v1/datasets", headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert [d["dataset_id"] for d in body["datasets"]] == ["good"]
    assert [e["dataset_id"] for e in body["errors"]] == ["synthetic"]
    assert set(body["errors"][0]) == {"dataset_id", "reason"} and body["errors"][0]["reason"]
    records = [r for r in caplog.records if r.getMessage() == "dataset_catalog_failed"]
    assert [r.fields["dataset_id"] for r in records] == ["synthetic"]
    assert records[0].fields["exc_class"] in {"ValidationError", "DatasetInvalid"}
    assert "must-never-leak" not in response.text
    assert "must-never-leak" not in caplog.text


@pytest.mark.parametrize("change", ["extra", "identity", "span", "format"])
def test_bad_manifest_detail_is_503_and_logged(catalog_services, change, caplog):
    source = deepcopy(manifest())
    if change == "extra":
        source["private-secret"] = "must-never-leak"
    elif change == "identity":
        source["dataset_id"] = "different"
    elif change == "format":
        source["source_format"] = "must-never-leak"
    else:
        source["sessions"][0]["coded_span"] = {"start_turn": 10, "end_turn": 1}
    write_json(catalog_services.datasets, "datasets/synthetic/manifest.json", source)
    with caplog.at_level("ERROR"):
        response = client(catalog_services).get("/v1/datasets/synthetic", headers=AUTH)
    assert_registry_error(response, ErrorCode.UPSTREAM_UNAVAILABLE)
    records = [r for r in caplog.records if r.getMessage() == "api_error"]
    (record,) = records
    assert record.fields["detail"] == "requested dataset could not be read"
    assert "synthetic" not in record.fields["detail"]
    assert "must-never-leak" not in response.text
    assert all("must-never-leak" not in r.fields["detail"] for r in records)


def test_list_without_bad_manifests_has_empty_errors_and_endpoint_still_filters(catalog_services):
    write_json(catalog_services.datasets, "datasets/synthetic/manifest.json", manifest())
    write_json(catalog_services.datasets, "datasets/broken/manifest.json", {"dataset_id": "broken"})
    c = client(catalog_services)
    body = c.get("/v1/datasets", headers=AUTH).json()
    assert [d["dataset_id"] for d in body["datasets"]] == ["synthetic"]
    assert [e["dataset_id"] for e in body["errors"]] == ["broken"]


def test_default_composition_is_lazy_but_usable_without_cloud(tmp_path, monkeypatch):
    from google.cloud import firestore, storage

    def forbidden(*args, **kwargs):
        raise AssertionError("ADC must remain lazy")

    monkeypatch.setattr(storage, "Client", forbidden)
    monkeypatch.setattr(firestore, "Client", forbidden)
    routes = tmp_path / "routes.yaml"
    routes.write_text(
        "oneshot:\n  litellm_id: synthetic/model\n"
        "mid:\n  litellm_id: anthropic/claude-sonnet-5-5\n  extra_params: {reasoning_effort: low}\n"
        "presets:\n  configured-prod: {}\n"
    )
    monkeypatch.setenv("MODELS_FILE", str(MODELS_YAML))
    c = client(ROUTES_FILE=str(routes), PROD_ROUTES_FILE=str(routes))
    assert c.app.state.services is not None
    assert c.get("/v1/datasets").status_code == 401
    response = c.get("/v1/options?mode=dataset", headers=AUTH)
    assert response.status_code == 200
    options = response.json()
    assert {"miti-parts", "miti-jev"} <= {engine["id"] for engine in options["engines"]}
    jev = next(model for model in options["models"] if model["id"] == "typesafe")
    assert jev["tiers"] == [{"id": "jev-1.14.0", "efforts": ["none"], "default_effort": "none"}]
    registry = c.app.state.services.prod_routes
    assert c.app.state.services.prod_routes is registry
    assert Engine.load("oneshot-single").output_schema()


def test_bucket_failures_never_expose_details(catalog_services, caplog):
    def fail(prefix):
        raise RuntimeError("private paths and credentials")

    catalog_services.datasets.list_keys = fail
    with caplog.at_level("ERROR"):
        response = client(catalog_services).get("/v1/datasets", headers=AUTH)
    assert_registry_error(response, ErrorCode.UPSTREAM_UNAVAILABLE)
    assert "private paths" not in response.text
    assert [r.getMessage() for r in caplog.records] == ["api_error"]
    assert "private paths" not in caplog.records[0].fields["detail"]


def test_all_shipped_engine_options_use_public_protocol_metadata(services):
    data = client(services).get("/v1/options", headers=AUTH).json()
    ai = [entry for entry in data["engines"] if entry["engine"] != "human"]
    assert [entry["id"] for entry in ai] == Engine.evaluations()
    for entry in ai:
        assert entry["version"] == Engine.load(entry["id"]).protocol().version
        assert entry["engine"] == entry["id"]
    [jev] = [entry for entry in ai if entry["id"] == "miti-jev"]
    assert "without reasons or evidence" in jev["note"]
    assert "omits global rating caps and tips" in jev["note"]
    assert all("note" not in entry for entry in ai if entry["id"] != "miti-jev")


def test_native_repository_and_blob_composition_use_explicit_project(services):
    assert services.repository.client.project == services.config.project == "demo-test"
    assert services.repository.db.blobs is services.blobs
    assert services.session_bucket is services.blobs
    assert services.repository is services.repository
    assert services.session_bucket is services.session_bucket


def test_options_storage_failure_and_unavailable_production_choices_are_safe(services):
    def fail(upload_id):
        raise RuntimeError("private diagnostic")

    services.repository.get_upload = fail
    response = client(services).get("/v1/options?mode=upload&upload_id=saved", headers=AUTH)
    assert_registry_error(response, ErrorCode.UPSTREAM_UNAVAILABLE)
    response = client(services, DEFAULT_PRESET="test-failure").get("/v1/options", headers=AUTH)
    assert_registry_error(response, ErrorCode.UPSTREAM_UNAVAILABLE)


def test_catalog_lists_wider_label_schemes(services):
    for dataset_id, version, scheme in (
        ("miti-four", "4.0", "MITI 4.0 (questions/reflections only)"),
        ("not-miti", None, "MISC 2.5 mapped to MITI"),
    ):
        data = {**manifest(), "dataset_id": dataset_id, "miti_version": version,
                "label_scheme": scheme}
        write_json(services.datasets, f"datasets/{dataset_id}/manifest.json", data)
    rows = {r["dataset_id"]: r for r in client(services).get("/v1/datasets", headers=AUTH).json()["datasets"]}
    assert rows["miti-four"]["miti_version"] == "4.0"
    assert rows["not-miti"]["miti_version"] is None
    assert rows["not-miti"]["label_scheme"] == "MISC 2.5 mapped to MITI"


def test_catalog_lists_committed_public_datasets(services):
    from onolys_eval.manifest import load_manifest
    root = Path(__file__).resolve().parents[2] / "datasets"
    for ident in ("casaa-miti-practice", "mi-tags-sample", "annomi", "hlqc", "automisc-human", "welivita-mi", "phac-en"):
        manifest = load_manifest(root / ident / "manifest.yaml")
        data = manifest.model_dump(mode="json")
        if manifest.sessions_from_source:
            # The committed YAML omits sessions; the bucket manifest.json lists all of them.
            data["sessions"] = [{
                "session_id": f"counsel-chat-{n}", "title": f"CounselChat thread {n}",
                "clinician_labels": ["helper"], "code_header": None, "change_goal": "x",
                "change_goal_source": "curated", "coded_span": None, "notes": ""}
                for n in range(2000)]
        write_json(services.datasets, f"datasets/{ident}/manifest.json", data)
    c = client(services)
    rows = {r["dataset_id"]: r for r in c.get("/v1/datasets", headers=AUTH).json()["datasets"]}
    assert rows["casaa-miti-practice"]["session_count"] == 12
    assert rows["casaa-miti-practice"]["miti_version"] == "4.0"
    assert rows["mi-tags-sample"]["session_count"] == 2 and rows["mi-tags-sample"]["miti_version"] == "4.2"
    assert "Structure Statement" in rows["mi-tags-sample"]["label_scheme"]
    detail = c.get("/v1/datasets/mi-tags-sample", headers=AUTH)
    assert detail.status_code == 200 and detail.json()["sessions"][0]["session_id"] == "type-1-diabetes-counseling"
    assert rows["annomi"]["session_count"] == 133 and rows["annomi"]["miti_version"] is None
    assert rows["annomi"]["source_media"] == ["video", "transcript"]
    assert rows["annomi"]["label_scheme"] == "AnnoMI codes mapped to MITI counts (partial)"
    assert rows["hlqc"]["session_count"] == 258 and rows["hlqc"]["transcript_origin"] == "auto_captions"
    assert rows["hlqc"]["label_scheme"] == "Session quality label (high/low) only"
    assert rows["automisc-human"]["session_count"] == 20 and rows["automisc-human"]["miti_version"] is None
    assert rows["automisc-human"]["label_scheme"] == "MISC 2.5 (human) mapped to MITI counts"
    assert rows["welivita-mi"]["session_count"] == 2000 and rows["welivita-mi"]["transcript_origin"] == "human"
    assert rows["welivita-mi"]["source_media"] == ["transcript"] and "CC BY-NC-SA" in rows["welivita-mi"]["license_note"]
    assert rows["phac-en"]["session_count"] == 4 and rows["phac-en"]["miti_version"] is None
    assert rows["phac-en"]["label_scheme"] == "none" and rows["phac-en"]["source_media"] == ["video", "transcript"]
    assert rows["phac-en"]["labels_summary"] == "No human labels (transcript only)"
    assert rows["phac-en"]["language"] == "en" and "Government of Canada" in rows["phac-en"]["license_note"]


def test_options_return_one_default_selection_for_all_inputs(services):
    c = client(services)
    dataset = c.get("/v1/options", headers=AUTH)
    upload = c.get("/v1/options?mode=upload", headers=AUTH)
    assert dataset.status_code == upload.status_code == 200
    defaults = dataset.json()["defaults"]
    assert defaults["engines"] == ["miti"]
    assert defaults["selection"] == SELECTION
    assert upload.json()["defaults"] == defaults


@pytest.mark.parametrize(("found", "status", "code"), [
    (None, 404, "not_found"), (RuntimeError("store down"), 503, "upstream_unavailable"),
])
def test_unavailable_upload_returns_registry_code_and_logs_detail_with_exception(
    catalog_services, monkeypatch, caplog, found, status, code
):
    def lookup(*args):
        if found is None:
            return None
        raise found

    monkeypatch.setattr("onolys_eval_backend.catalog.owned_upload", lookup)
    with caplog.at_level("WARNING"):
        response = client(catalog_services).get(
            "/v1/options?mode=upload&upload_id=missing", headers=AUTH)
    assert response.status_code == status
    expected = ErrorCode(code)
    assert response.json() == {"error": {"code": code, "message": expected.message}}
    (record,) = [r for r in caplog.records if r.getMessage() == "api_error"]
    assert record.fields["error_code"] == expected and "upload" in record.fields["detail"]
    assert "missing" not in record.fields["detail"]
    assert "store down" not in response.text and "store down" not in record.fields["detail"]


def test_published_fields_are_read_but_not_served_by_the_catalog(catalog_services):
    published = {**manifest(), "label_coverage": {"counts": ["question"], "globals": [], "line_labels": True},
                 "dataset_notes": ["A note."], "gold_sha256": {"one": "a" * 64}}
    write_json(catalog_services.datasets, "datasets/synthetic/manifest.json", published)
    read = read_dataset(catalog_services.datasets, "synthetic")
    assert read.label_coverage.counts == ["question"] and read.dataset_notes == ["A note."]
    detail = client(catalog_services).get("/v1/datasets/synthetic", headers=AUTH).json()
    assert detail["sessions"][0]["has_gold"] is True
    assert not {"label_coverage", "dataset_notes", "gold_sha256"} & detail.keys()


def test_dataset_info_comes_from_the_published_manifest(catalog_services):
    from types import SimpleNamespace

    from onolys_eval_backend.compare.source import ServiceEvalRunSource
    write_json(catalog_services.datasets, "datasets/synthetic/manifest.json", {
        **manifest(), "label_coverage": {"counts": ["gi"], "globals": ["empathy"], "line_labels": False},
        "dataset_notes": ["A note."]})
    write_json(catalog_services.datasets, "datasets/older/manifest.json",
               {**manifest(), "dataset_id": "older"})
    source = ServiceEvalRunSource(SimpleNamespace(datasets=catalog_services.datasets))
    assert source.dataset_info("synthetic") == {
        "label_coverage": {"counts": ["gi"], "globals": ["empathy"], "line_labels": False},
        "dataset_notes": ["A note."]}
    unknown = {"label_coverage": None, "dataset_notes": []}
    assert source.dataset_info("older") == unknown   # published before coverage was recorded
    assert source.dataset_info("absent") == unknown
    assert source.dataset_info(None) == unknown



def test_task_support_uses_published_inputs_and_legacy_transcript_presence(catalog_services):
    bucket = catalog_services.datasets
    source = manifest()
    source["sessions"].append({**source["sessions"][0], "session_id": "two"})
    source["session_inputs"] = {
        "one": {"tasks": [DETECTION_TASK], "words": 80, "speakers": 2, "has_line_labels": False},
        "two": {"tasks": [CODING_TASK, DETECTION_TASK], "words": 12, "speakers": 2, "has_line_labels": False},
    }
    write_json(bucket, "datasets/synthetic/manifest.json", source)
    for session_id in ("one", "two"):
        # Catalog enumeration needs object names, and never opens these transcripts.
        bucket.put_bytes(f"datasets/synthetic/{session_id}/transcript.json", b"unread", "application/json")

    legacy = manifest()
    legacy["dataset_id"] = "legacy"
    write_json(bucket, "datasets/legacy/manifest.json", legacy)
    c = client(catalog_services)
    rows = {row["dataset_id"]: row for row in c.get("/v1/datasets", headers=AUTH).json()["datasets"]}
    assert rows["synthetic"]["supported_tasks"] == [DETECTION_TASK]
    assert rows["legacy"]["supported_tasks"] == []
    write_json(bucket, "datasets/legacy/one/transcript.json", {})
    detail = c.get("/v1/datasets/legacy", headers=AUTH).json()
    assert detail["sessions"][0]["supported_tasks"] == [CODING_TASK, DETECTION_TASK]
    sessions = c.get("/v1/datasets/synthetic", headers=AUTH).json()["sessions"]
    assert [session["supported_tasks"] for session in sessions] == [[DETECTION_TASK], []]


def test_preview_requires_auth_and_joins_real_gold_by_turn_id(catalog_services, monkeypatch):
    bucket = catalog_services.datasets
    source = manifest()
    source["sessions"][0]["audio_url"] = "https://example.org/recording.mp3"
    source["sessions"].append({**source["sessions"][0], "session_id": "two", "title": "Two", "audio_url": None})
    write_json(bucket, "datasets/synthetic/manifest.json", source)
    for session_id in ("one", "two"):
        bucket.put_bytes(f"datasets/synthetic/{session_id}/raw/audio.mp3", b"test", "audio/mpeg")
    write_json(bucket, "datasets/synthetic/one/transcript.json", {
        "turns": [
            {"id": f"t{index}", "speaker": "I", "role": "clinician", "text": "Actual sample."}
            for index in range(30)
        ],
    })
    reference = gold()
    reference["coded_span"] = source["sessions"][0]["coded_span"]
    reference["utterance_codes"] = [{"turn_id": "t2", "codes": ["question"]}]
    write_json(bucket, "datasets/synthetic/one/gold.json", reference)
    signed = []

    def sign(key, expires_in):
        signed.append((key, expires_in))
        return "https://storage.googleapis.com/signed"

    monkeypatch.setattr(bucket, "signed_read_url", sign)
    c = client(catalog_services)
    path = "/v1/datasets/synthetic/preview"
    assert c.get(path).status_code == 401
    assert signed == []
    response = c.get(path, headers=AUTH)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json()["recording"] == {"title": "One", "url": "https://storage.googleapis.com/signed"}
    turns = response.json()["transcript"]["turns"]
    assert len(turns) == DATASET_PREVIEW_TURNS
    assert turns[2]["id"] == "t2" and turns[2]["codes"] == ["question"]
    assert turns[0]["codes"] is None
    assert signed == [("datasets/synthetic/one/raw/audio.mp3", SIGNED_URL_TTL_S)]
    bucket.delete("datasets/synthetic/one/raw/audio.mp3")
    response = c.get(path, headers=AUTH).json()
    assert response["recording"]["title"] == "Two"
    assert signed[-1] == ("datasets/synthetic/two/raw/audio.mp3", SIGNED_URL_TTL_S)
    bucket.delete("datasets/synthetic/two/raw/audio.mp3")
    assert c.get(path, headers=AUTH).json()["recording"] is None
    assert len(signed) == 2


def test_preview_prefers_the_transcript_sessions_published_audio(catalog_services, monkeypatch):
    bucket = catalog_services.datasets
    source = manifest()
    source["sessions"].append({**source["sessions"][0], "session_id": "two", "title": "Two"})
    write_json(bucket, "datasets/synthetic/manifest.json", source)
    write_json(bucket, "datasets/synthetic/two/transcript.json", {
        "turns": [{"id": "t1", "speaker": "I", "role": "clinician", "text": "Sample."}],
    })
    one = "datasets/synthetic/one/raw/audio.mp3"
    two = "datasets/synthetic/two/raw/audio.mp3"
    for key in (one, two):
        bucket.put_bytes(key, b"test", "audio/mpeg")
    signed = []

    def sign(key, expires_in):
        signed.append((key, expires_in))
        return "https://storage.googleapis.com/signed"

    monkeypatch.setattr(bucket, "signed_read_url", sign)
    c = client(catalog_services)
    path = "/v1/datasets/synthetic/preview"
    response = c.get(path, headers=AUTH).json()
    assert response["recording"]["title"] == response["transcript"]["title"] == "Two"
    bucket.delete(two)
    assert c.get(path, headers=AUTH).json()["recording"]["title"] == "One"
    assert signed == [(two, SIGNED_URL_TTL_S), (one, SIGNED_URL_TTL_S)]
