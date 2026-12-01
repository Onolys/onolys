"""The eval catalog matches the engine and can load the tracked MITI datasets."""

import pytest
from helpers.contract_data import ROOT
from onolys_engine import Engine

from onolys_eval.constants import EVALUATION_IDS
from onolys_eval.manifest import load_manifest

MANIFESTS = sorted((ROOT / "datasets").glob("*/manifest.yaml"))


def test_evaluation_ids_match_engine_folders():
    assert set(EVALUATION_IDS) == set(Engine.evaluations())


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.parent.name)
def test_tracked_manifest_loads(path):
    assert load_manifest(path).dataset_id == path.parent.name
