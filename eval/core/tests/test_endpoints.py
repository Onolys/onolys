"""ENDPOINTS: the single endpoint list, tied to engine evaluation folders and manifests."""
from collections import Counter
from typing import get_args

import pytest
import yaml
from helpers.contract_data import ROOT
from onolys_engine import Engine

from onolys_eval.constants import ENDPOINTS, EVALUATION_IDS, Endpoint
from onolys_eval.manifest import load_manifest

MANIFESTS = sorted((ROOT / "datasets").glob("*/manifest.yaml"))


def test_endpoints_is_miti_only():
    assert set(ENDPOINTS) == {"miti"}


def test_endpoint_literal_matches_endpoints_keys():
    assert set(get_args(Endpoint)) == set(ENDPOINTS)


def test_every_evaluation_is_in_exactly_one_endpoint():
    owners = Counter(e for evaluations in ENDPOINTS.values() for e in evaluations)
    assert set(owners) == set(EVALUATION_IDS)
    assert all(count == 1 for count in owners.values())


def test_evaluation_ids_match_engine_folders():
    assert set(EVALUATION_IDS) == set(Engine.evaluations())


def test_nine_committed_manifests_found():
    assert len(MANIFESTS) == 9


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.parent.name)
def test_every_manifest_carries_a_known_endpoint(path):
    assert yaml.safe_load(path.read_text())["endpoint"] in ENDPOINTS
    assert load_manifest(path).endpoint in ENDPOINTS
