"""FlagDoc reads whatever the console holds without failing."""

import pytest

from onolys_api.flags.docs import FlagDoc

pytestmark = pytest.mark.unit


def test_empty_doc_has_nothing_set():
    doc = FlagDoc.model_validate({})
    assert doc.enabled is None and doc.users_on == [] and doc.users_off == []


def test_entries_are_lowercased_and_stripped():
    doc = FlagDoc.model_validate({"users_on": ["  Dr@X.org "], "users_off": ["B@Y.ORG"]})
    assert doc.users_on == ["dr@x.org"] and doc.users_off == ["b@y.org"]


def test_non_string_and_blank_entries_are_ignored():
    doc = FlagDoc.model_validate({"users_on": ["a@x.org", 5, None, {"k": 1}, "  "]})
    assert doc.users_on == ["a@x.org"]


@pytest.mark.parametrize("value", ["a@x.org", 5, {"a": 1}, True, None])
def test_non_list_user_fields_read_as_empty(value):
    doc = FlagDoc.model_validate({"users_on": value, "users_off": value})
    assert doc.users_on == [] and doc.users_off == []


@pytest.mark.parametrize("value", ["true", 1, 0, [], {}, None])
def test_non_bool_enabled_reads_as_unset(value):
    assert FlagDoc.model_validate({"enabled": value}).enabled is None


@pytest.mark.parametrize("value", [True, False])
def test_bool_enabled_is_kept(value):
    assert FlagDoc.model_validate({"enabled": value}).enabled is value
