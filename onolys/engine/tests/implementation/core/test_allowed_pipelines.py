"""Loading and validating the allowed pipelines table."""

import pytest
import yaml

from onolys_engine.implementation.core.allowed_pipelines import (
    AllowedPipeline,
    load_allowed_pipelines,
)
from onolys_engine.implementation.utils.errors import ConfigError, InputError

pytestmark = pytest.mark.unit


def test_real_table_has_chat_and_classifier_rows():
    assert load_allowed_pipelines() == [
        AllowedPipeline("volley", "llm.code_batches", "chat"),
        AllowedPipeline("volley", "llm.oneshot", "chat"),
        AllowedPipeline("parts", "llm.code_batches", "chat"),
        AllowedPipeline("parts", "code.jev", "classifier"),
    ]


def test_load_from_a_given_folder(tmp_path):
    rows = [{"segment": "parts", "coder": "code.x", "model_kind": "classifier"}]
    (tmp_path / "allowed_pipelines.yaml").write_text(yaml.safe_dump(rows))
    assert load_allowed_pipelines(tmp_path) == [AllowedPipeline("parts", "code.x", "classifier")]


def test_check_kind_accepts_the_expected_kind():
    allowed_pipeline = AllowedPipeline("parts", "code.x", "classifier")
    allowed_pipeline.check_kind("classifier")


@pytest.mark.parametrize("kind", ["chat", "unknown", None])
def test_check_kind_rejects_a_different_kind(kind):
    allowed_pipeline = AllowedPipeline("parts", "code.x", "classifier")
    with pytest.raises(InputError, match="classifier"):
        allowed_pipeline.check_kind(kind)


@pytest.mark.parametrize("kind_fields", [{}, {"model_kind": "unknown"}, {"model_kind": None}])
def test_row_requires_a_known_model_kind(tmp_path, kind_fields):
    rows = [{"segment": "parts", "coder": "code.x", **kind_fields}]
    (tmp_path / "allowed_pipelines.yaml").write_text(yaml.safe_dump(rows))
    with pytest.raises(ConfigError, match="model_kind"):
        load_allowed_pipelines(tmp_path)


def test_bad_segment_raises(tmp_path):
    (tmp_path / "allowed_pipelines.yaml").write_text(
        yaml.safe_dump([{"segment": "x", "coder": "c", "model_kind": "chat"}])
    )
    with pytest.raises(ConfigError, match="segment"):
        load_allowed_pipelines(tmp_path)
