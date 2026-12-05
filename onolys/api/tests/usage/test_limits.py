"""effective_cap override resolution and the usage models."""

import json
import logging

import pytest
from helpers.logging import render

from onolys_api.runs.docs import RunDoc
from onolys_api.usage.docs import UsageDoc
from onolys_api.usage.limits import LimitDefaults, effective_cap
from onolys_api.utils import constants as c
from onolys_api.utils.config import Settings

D = LimitDefaults(eval_day=10, interview_day=5)


def test_defaults_from_settings():
    assert LimitDefaults.from_settings(Settings()) == D


def test_no_overrides_uses_defaults():
    assert effective_cap(None, "eval", "day", D) == 10
    assert effective_cap({}, "interview", "day", D) == 5


def test_partial_limits():
    u = {"limits": {"eval": {"day": 25}}}
    assert effective_cap(u, "eval", "day", D) == 25
    assert effective_cap(u, "interview", "day", D) == 5


def test_zero_is_valid_override():
    assert effective_cap({"limits": {"interview": {"day": 0}}}, "interview", "day", D) == 0


@pytest.mark.parametrize("bad", ["12", -1, 1.5, True, False, [], {}, "secret-value"])
def test_malformed_leaf_falls_back_without_logging_value(bad, caplog):
    caplog.set_level(logging.DEBUG)
    u = {"limits": {"eval": {"day": bad}}}
    assert effective_cap(u, "eval", "day", D) == 10
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    for r in caplog.records:
        # The revision and source line may legitimately contain "12".
        payload = json.loads(render(r))
        payload.pop("code_version", None)
        payload.pop("logging.googleapis.com/sourceLocation", None)
        dumped = json.dumps(payload)
        assert "secret-value" not in dumped and "12" not in dumped


@pytest.mark.parametrize("limits", ["x", 5, ["a"], {"eval": "x"}, {"eval": 3}])
def test_malformed_structure_never_raises(limits):
    assert effective_cap({"limits": limits}, "eval", "day", D) == 10


def test_models():
    assert c.KIND_FIELD == {"eval": "runs", "interview": "interviews"}
    assert UsageDoc().interviews == 0
    assert (
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid="u",
            session_id="s",
            run_id="r",
        ).counted
        is True
    )


# ---- unit-cost cap decisions and the per-user override branches ------------------


def _d():
    from onolys_api.usage.limits import LimitDefaults

    return LimitDefaults(eval_day=10, interview_day=5)


def test_decide_reserve_units_must_all_fit():
    from onolys_api.usage.limits import decide_reserve

    d = _d()
    day = {"runs": 7}
    assert decide_reserve(None, day, "eval", d, 2, units=3) == "ok"  # 7 + 3 == cap
    assert decide_reserve(None, day, "eval", d, 2, units=4) == "day_cap"
    assert decide_reserve(None, {"runs": 10}, "eval", d, 2) == "day_cap"  # default 1 unit


def test_decide_start_units_exempt_and_active_limit():
    from onolys_api.usage.limits import decide_start

    d = _d()
    assert decide_start(None, {"runs": 8}, d, 2, False, 3) == "day_cap"
    assert decide_start(None, {"runs": 8}, d, 2, False, 2) == "ok"
    assert decide_start(None, {"runs": 99}, d, 2, True, 5) == "ok"  # exempt
    # user=None means no active runs; a real user at the limit is refused
    assert decide_start(None, None, d, 1, True) == "ok"
    assert decide_start({"active_runs": 1}, None, d, 1, True) == "concurrent"
    assert decide_start({"active_runs": 1, "max_active_runs": 5}, None, d, 1, False) == "ok"
    assert decide_start({"active_runs": 0}, None, d, 0, True) == "concurrent"


def test_effective_cap_override_branches():
    from onolys_api.usage.limits import effective_cap

    d = _d()
    assert effective_cap(None, "eval", "day", d) == 10  # no user, no limits
    assert effective_cap({}, "eval", "day", d) == 10
    assert effective_cap({"limits": {"eval": {"day": 25}}}, "eval", "day", d) == 25
    # partial override: the other kind falls back to the default
    partial = {"limits": {"eval": {"day": 25}}}
    assert effective_cap(partial, "interview", "day", d) == 5
    assert effective_cap({"limits": {"eval": {"day": 0}}}, "eval", "day", d) == 0  # 0 is valid
    # malformed shapes are ignored, never raise
    assert effective_cap({"limits": "x"}, "eval", "day", d) == 10
    assert effective_cap({"limits": {"eval": 5}}, "eval", "day", d) == 10
    assert effective_cap({"limits": {"eval": {"day": True}}}, "eval", "day", d) == 10


# ---- monthly window (SP04) --------------------------------------------------------

M = LimitDefaults(eval_day=10, interview_day=5, eval_month=10, interview_month=5)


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
    assert effective_cap(u, "eval", "month", M) == 25
    assert decide_charge(u, {"runs": 10}, "eval", M) == "ok"
    assert decide_charge(u, {"interviews": 0}, "interview", M) == "month_cap"


@pytest.mark.parametrize("bad", ["12", -1, 1.5, True, [], {}])
def test_malformed_month_override_ignored_with_warning(bad, caplog):
    caplog.set_level(logging.DEBUG)
    assert effective_cap({"limits": {"eval": {"month": bad}}}, "eval", "month", M) == 10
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
