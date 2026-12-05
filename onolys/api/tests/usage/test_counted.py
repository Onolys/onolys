"""`counted` is derived from the session charge: true iff `charge.state == "held"`."""

import pytest

from onolys_api.usage.charge import charge_counted, settle_failure_charge


@pytest.mark.parametrize(
    "charge,expected",
    [
        ({"month": "2026-11", "units": 2, "state": "held"}, True),
        ({"state": "refunded"}, False),
        ({}, False),
        (None, False),
    ],
)
def test_counted_is_true_only_for_a_held_charge(charge, expected):
    assert charge_counted(charge) is expected


def test_failure_without_a_charge_is_not_counted():
    class Err:
        code, kind = "internal_error", "permanent_internal"

    assert settle_failure_charge(None, None, {}, None, {}, Err()) is False
