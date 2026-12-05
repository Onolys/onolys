"""effective_cap override resolution and the usage models."""

import json
import logging

import pytest
from helpers.logging import render

from onolys_api.usage.docs import UsageDoc
from onolys_api.usage.limits import LimitDefaults, effective_cap
from onolys_api.utils import constants as c
from onolys_api.utils.config import Settings

D = LimitDefaults.from_settings(Settings())


def test_defaults_from_settings():
    assert LimitDefaults.from_settings(Settings()) == D


def test_no_overrides_uses_defaults():
    assert effective_cap(None, "eval", D) == 10
    assert effective_cap({}, "interview", D) == 5


def test_partial_limits():
    u = {"limits": {"eval": {"month": 25}}}
    assert effective_cap(u, "eval", D) == 25
    assert effective_cap(u, "interview", D) == 5


def test_zero_is_valid_override():
    assert effective_cap({"limits": {"interview": {"month": 0}}}, "interview", D) == 0


@pytest.mark.parametrize("bad", ["12", -1, 1.5, True, False, [], {}, "secret-value"])
def test_malformed_leaf_falls_back_without_logging_value(bad, caplog):
    caplog.set_level(logging.DEBUG)
    u = {"limits": {"eval": {"month": bad}}}
    assert effective_cap(u, "eval", D) == 10
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    for r in caplog.records:
        if not r.name.startswith("onolys_api"):
            # The Cloud Logging handler's one-time diagnostic record is not ours.
            continue
        # The revision and source line may legitimately contain "12".
        payload = json.loads(render(r))
        payload.pop("code_version", None)
        payload.pop("logging.googleapis.com/sourceLocation", None)
        dumped = json.dumps(payload)
        assert "secret-value" not in dumped and "12" not in dumped


@pytest.mark.parametrize("limits", ["x", 5, ["a"], {"eval": "x"}, {"eval": 3}])
def test_malformed_structure_never_raises(limits):
    assert effective_cap({"limits": limits}, "eval", D) == 10


def test_models():
    assert c.KIND_FIELD == {"eval": "runs", "interview": "interviews"}
    assert UsageDoc().interviews == 0


# ---- unit-cost cap decisions and the per-user override branches ------------------


def _d():
    from onolys_api.usage.limits import LimitDefaults

    return LimitDefaults.from_settings(Settings())


def test_at_active_limit_obeys_only_the_active_limit():
    from onolys_api.usage.limits import at_active_limit

    # user=None means no active runs; a real user at the limit is full
    assert at_active_limit(None, 1) is False
    assert at_active_limit({"active_runs": 1}, 1) is True
    assert at_active_limit({"active_runs": 1, "max_active_runs": 5}, 1) is False
    assert at_active_limit({"active_runs": 0}, 0) is True


def test_effective_cap_override_branches():
    from onolys_api.usage.limits import effective_cap

    d = _d()
    assert effective_cap(None, "eval", d) == 10  # no user, no limits
    assert effective_cap({}, "eval", d) == 10
    assert effective_cap({"limits": {"eval": {"month": 25}}}, "eval", d) == 25
    # partial override: the other kind falls back to the default
    partial = {"limits": {"eval": {"month": 25}}}
    assert effective_cap(partial, "interview", d) == 5
    assert effective_cap({"limits": {"eval": {"month": 0}}}, "eval", d) == 0  # 0 is valid
    # malformed shapes are ignored, never raise
    assert effective_cap({"limits": "x"}, "eval", d) == 10
    assert effective_cap({"limits": {"eval": 5}}, "eval", d) == 10
    assert effective_cap({"limits": {"eval": {"month": True}}}, "eval", d) == 10


# ---- monthly window (SP04) --------------------------------------------------------

M = LimitDefaults(eval_month=10, interview_month=5)


def test_month_defaults_from_settings():
    s = Settings()
    assert (s.session_cap_month, s.ai_cap_month) == (10, 5)
    assert (LimitDefaults.from_settings(s).eval_month, LimitDefaults.from_settings(s).interview_month) == (10, 5)


def test_decide_charge_11th_upload_and_6th_interview_refused():
    from onolys_api.usage.limits import decide_charge

    assert decide_charge(None, {"runs": 9}, "eval", M) == "ok"
    assert decide_charge(None, {"runs": 10}, "eval", M) == "month_cap"
    assert decide_charge(None, {"runs": 8}, "eval", M, units=3) == "month_cap"
    assert decide_charge(None, {"interviews": 4}, "interview", M) == "ok"
    assert decide_charge(None, {"interviews": 5}, "interview", M) == "month_cap"
    assert decide_charge(None, None, "eval", M) == "ok"


def test_month_override_honoured():
    from onolys_api.usage.limits import decide_charge

    u = {"limits": {"eval": {"month": 25}, "interview": {"month": 0}}}
    assert effective_cap(u, "eval", M) == 25
    assert decide_charge(u, {"runs": 10}, "eval", M) == "ok"
    assert decide_charge(u, {"interviews": 0}, "interview", M) == "month_cap"


@pytest.mark.parametrize("bad", ["12", -1, 1.5, True, [], {}])
def test_malformed_month_override_ignored_with_warning(bad, caplog):
    caplog.set_level(logging.DEBUG)
    assert effective_cap({"limits": {"eval": {"month": bad}}}, "eval", M) == 10
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_utc_month_and_resets_at():
    from datetime import UTC, datetime

    from onolys_api.usage.limits import resets_at, utc_month

    now = datetime(2026, 11, 20, 13, 5, tzinfo=UTC)
    assert utc_month(now) == "2026-11"
    assert resets_at(now) == datetime(2026, 12, 1, tzinfo=UTC)


def test_december_rolls_to_january():
    from datetime import UTC, datetime

    from onolys_api.usage.limits import resets_at, utc_month

    now = datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC)
    assert utc_month(now) == "2026-12"
    assert resets_at(now) == datetime(2027, 1, 1, tzinfo=UTC)
    assert utc_month(resets_at(now)) == "2027-01"
