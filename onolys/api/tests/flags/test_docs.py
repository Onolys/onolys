"""FlagDoc reads whatever the console holds without failing."""

import pytest

from onolys_api.flags.docs import FlagDoc

pytestmark = pytest.mark.unit


def test_empty_doc_has_nothing_set():
    doc = FlagDoc.model_validate({})
    assert doc.enabled is None and doc.memberOf == []


def test_entries_are_lowercased_and_stripped():
    assert FlagDoc.model_validate({"memberOf": ["  Dr@X.org ", "B@Y.ORG"]}).memberOf == [
        "dr@x.org",
        "b@y.org",
    ]


def test_non_string_and_blank_entries_are_ignored():
    doc = FlagDoc.model_validate({"memberOf": ["a@x.org", 5, None, {"k": 1}, "  "]})
    assert doc.memberOf == ["a@x.org"]


@pytest.mark.parametrize("value", ["a@x.org", 5, {"a": 1}, True, None])
def test_non_list_member_of_reads_as_empty(value):
    assert FlagDoc.model_validate({"memberOf": value}).memberOf == []


def test_legacy_override_fields_are_not_part_of_the_model():
    doc = FlagDoc.model_validate({"users_on": ["a@x.org"], "users_off": ["b@x.org"]})
    assert not hasattr(doc, "users_on") and not hasattr(doc, "users_off")


@pytest.mark.parametrize("value", ["true", 1, 0, [], {}, None])
def test_non_bool_enabled_reads_as_unset(value):
    assert FlagDoc.model_validate({"enabled": value}).enabled is None


@pytest.mark.parametrize("value", [True, False])
def test_bool_enabled_is_kept(value):
    assert FlagDoc.model_validate({"enabled": value}).enabled is value
