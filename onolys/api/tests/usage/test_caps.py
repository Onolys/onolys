"""Daily run cap + concurrent-run limit; GET /usage lives in test_routes.py.

Db-level and API tests use the isolated local Firestore emulator.
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from helpers.settings import settings_from_env

from onolys_api.data import docs as data_docs
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.utils.config import Settings
from onolys_api.utils.errors import ApiError

DAY = "2026-11-20"
NOON = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def repo(tmp_path, *, db_factory):
    blobs = LocalBlobStore(tmp_path / "blobs", bucket="test-bucket")
    return db_factory(blobs)


def uid() -> str:
    return f"u-{uuid.uuid4().hex[:10]}"


def settings(**kw) -> Settings:
    return Settings(env="test", **kw)


def set_user_fields(repo, u: str, **fields) -> None:
    """Write fields onto users/{uid} (the per-user override) on either repo."""
    repo.client.collection("users").document(u).set(fields, merge=True)


def code_of(exc: ApiError) -> str:
    return exc.details[0]["code"]


def test_21st_run_of_the_day_is_429_daily_cap_reached(repo):
    u, s = uid(), settings(session_cap_day=20, max_active_runs=1000)
    for _ in range(20):
        caps.reserve(repo, s, u, "eval", NOON)
    with pytest.raises(ApiError) as e:
        caps.reserve(repo, s, u, "eval", NOON)
    assert e.value.status == 429 and code_of(e.value) == "daily_cap_reached"
    assert usage_docs.get_usage(repo, u, DAY).runs == 20  # the refused attempt is not counted


def test_new_utc_day_starts_a_fresh_count(repo):
    u, s = uid(), settings(session_cap_day=1, max_active_runs=1000)
    caps.reserve(repo, s, u, "eval", NOON)
    with pytest.raises(ApiError):
        caps.reserve(repo, s, u, "eval", NOON)
    caps.reserve(repo, s, u, "eval", NOON + timedelta(days=1))


def test_per_user_override_beats_the_config_default(repo):
    u, s = uid(), settings(session_cap_day=20, max_active_runs=1000)
    set_user_fields(repo, u, limits={"eval": {"day": 2}})
    caps.reserve(repo, s, u, "eval", NOON)
    caps.reserve(repo, s, u, "eval", NOON)
    with pytest.raises(ApiError) as e:
        caps.reserve(repo, s, u, "eval", NOON)
    assert code_of(e.value) == "daily_cap_reached"


def test_concurrent_reservations_never_exceed_the_cap(repo):
    u, s = uid(), settings(session_cap_day=3, max_active_runs=1000)

    barrier = threading.Barrier(2)

    def attempt(_):
        barrier.wait(timeout=30)
        try:
            caps.reserve(repo, s, u, "eval", NOON)
            return "ok"
        except ApiError as e:
            return code_of(e)

    # Race the final available slot, keeping the cap-of-three boundary.
    caps.reserve(repo, s, u, "eval", NOON)
    caps.reserve(repo, s, u, "eval", NOON)
    with ThreadPoolExecutor(2) as ex:
        outs = list(ex.map(attempt, range(2)))
    assert outs.count("ok") == 1 and outs.count("daily_cap_reached") == 1
    assert usage_docs.get_usage(repo, u, DAY).runs == 3


def test_refund_before_any_llm_call_frees_the_slot_and_the_count(repo):
    u, s = uid(), settings(session_cap_day=1, max_active_runs=1000)
    reservation = caps.reserve(repo, s, u, "eval", NOON)
    assert reservation.date == DAY
    with pytest.raises(ApiError):
        caps.reserve(repo, s, u, "eval", NOON)
    caps.release(repo, u, reservation, refund=True)
    assert usage_docs.get_usage(repo, u, DAY).runs == 0
    caps.reserve(repo, s, u, "eval", NOON)  # the user can run again


def test_release_without_refund_keeps_the_daily_count(repo):
    u, s = uid(), settings(session_cap_day=1, max_active_runs=1)
    reservation = caps.reserve(repo, s, u, "eval", NOON)
    caps.release(repo, u, reservation, refund=False)  # run finished after spending LLM calls
    assert usage_docs.get_usage(repo, u, DAY).runs == 1
    with pytest.raises(ApiError) as e:
        caps.reserve(repo, s, u, "eval", NOON)
    assert code_of(e.value) == "daily_cap_reached"


def test_release_never_goes_below_zero(repo):
    u = uid()
    caps.release(repo, u, caps.Reservation("eval", DAY), refund=True)
    caps.release(repo, u, caps.Reservation("eval", DAY), refund=True)
    assert usage_docs.get_usage(repo, u, DAY).runs == 0
    s = settings(session_cap_day=5, max_active_runs=1)
    caps.reserve(repo, s, u, "eval", NOON)
    with pytest.raises(ApiError):  # the stray releases did not create extra slots
        caps.reserve(repo, s, u, "eval", NOON)


def test_third_concurrent_active_run_is_429_and_a_finished_run_frees_a_slot(repo):
    u, s = uid(), settings(session_cap_day=20, max_active_runs=2)
    first = caps.reserve(repo, s, u, "eval", NOON)
    caps.reserve(repo, s, u, "eval", NOON)
    with pytest.raises(ApiError) as e:
        caps.reserve(repo, s, u, "eval", NOON)
    assert e.value.status == 429 and code_of(e.value) == "concurrent_runs"
    assert "period" not in e.value.details[0]  # not a daily-period refusal
    assert usage_docs.get_usage(repo, u, DAY).runs == 2  # the refused attempt is not counted
    caps.release(repo, u, first, refund=False)
    caps.reserve(repo, s, u, "eval", NOON)


def test_concurrent_attempts_cannot_exceed_the_active_run_limit(repo):
    u, s = uid(), settings(session_cap_day=20, max_active_runs=2)

    barrier = threading.Barrier(2)

    def attempt(_):
        barrier.wait(timeout=30)
        try:
            caps.reserve(repo, s, u, "eval", NOON)
            return "ok"
        except ApiError as e:
            return code_of(e)

    caps.reserve(repo, s, u, "eval", NOON)
    with ThreadPoolExecutor(2) as ex:
        outs = list(ex.map(attempt, range(2)))
    assert outs.count("ok") == 1 and outs.count("concurrent_runs") == 1
    assert data_docs.get_user(repo, u).active_runs == usage_docs.get_usage(repo, u, DAY).runs == 2


def test_per_user_active_limit_override(repo):
    u, s = uid(), settings(session_cap_day=20, max_active_runs=2)
    set_user_fields(repo, u, max_active_runs=1)
    caps.reserve(repo, s, u, "eval", NOON)
    with pytest.raises(ApiError):
        caps.reserve(repo, s, u, "eval", NOON)


def test_usage_view_and_reset_time(repo):
    u, s = uid(), settings(session_cap_day=20)
    v = caps.usage_view(repo, s, u, NOON)
    assert (v.eval.day.used, v.eval.day.cap) == (0, 20)
    assert v.eval.day.resets_at == datetime(2026, 11, 21, tzinfo=UTC)
    caps.reserve(repo, s, u, "eval", NOON)
    set_user_fields(repo, u, limits={"eval": {"day": 7}})
    v = caps.usage_view(repo, s, u, NOON)
    assert (v.eval.day.used, v.eval.day.cap) == (1, 7)


# ---- reserve/release/usage_view (kinds) ----


def fill(repo, s, u, kind, n, now=NOON):
    for _ in range(n):
        caps.reserve(repo, s, u, kind, now)


def refused(repo, s, u, kind, now=NOON) -> ApiError:
    with pytest.raises(ApiError) as e:
        caps.reserve(repo, s, u, kind, now)
    assert e.value.status == 429
    return e.value


def period_of(exc: ApiError):
    return exc.details[0].get("period")


def test_11th_eval_is_daily_cap_period_day(repo):
    u, s = uid(), settings(max_active_runs=1000)
    fill(repo, s, u, "eval", 10)
    e = refused(repo, s, u, "eval")
    assert code_of(e) == "daily_cap_reached" and period_of(e) == "day"
    assert usage_docs.get_usage(repo, u, DAY).runs == 10  # refused attempt counted nothing


def test_kinds_are_independent(repo):
    u, s = uid(), settings(session_cap_day=1, ai_cap_day=1, max_active_runs=1000)
    caps.reserve(repo, s, u, "eval", NOON)
    caps.reserve(repo, s, u, "interview", NOON)
    refused(repo, s, u, "eval")
    refused(repo, s, u, "interview")
    day = usage_docs.get_usage(repo, u, DAY)
    assert (day.runs, day.interviews) == (1, 1)


def test_interview_ignores_concurrent_limit_and_active_runs(repo):
    u, s = uid(), settings(max_active_runs=1)
    caps.reserve(repo, s, u, "eval", NOON)
    caps.reserve(repo, s, u, "interview", NOON)  # not blocked by the eval slot
    assert data_docs.get_user(repo, u).active_runs == 1


def test_refund_decrements_day_and_frees_active_slot(repo):
    u, s = uid(), settings(max_active_runs=1)
    r = caps.reserve(repo, s, u, "eval", NOON)
    assert data_docs.get_user(repo, u).active_runs == 1
    caps.release(repo, u, r, refund=True)
    assert (usage_docs.get_usage(repo, u, DAY).runs, data_docs.get_user(repo, u).active_runs) == (0, 0)


def test_refund_interview_decrements_day(repo):
    u, s = uid(), settings()
    r = caps.reserve(repo, s, u, "interview", NOON)
    caps.release(repo, u, r, refund=True)
    assert usage_docs.get_usage(repo, u, DAY).interviews == 0


def test_no_refund_keeps_counts_but_frees_active_runs(repo):
    u, s = uid(), settings(max_active_runs=1)
    r = caps.reserve(repo, s, u, "eval", NOON)
    caps.release(repo, u, r, refund=False)
    assert (usage_docs.get_usage(repo, u, DAY).runs, data_docs.get_user(repo, u).active_runs) == (1, 0)
    caps.reserve(repo, s, u, "eval", NOON)  # slot is free again


def test_refund_after_day_rollover_hits_the_reserved_docs(repo):
    u, s = uid(), settings(max_active_runs=1000)
    r = caps.reserve(repo, s, u, "eval", NOON)
    caps.reserve(repo, s, u, "eval", NOON + timedelta(days=1))
    caps.release(repo, u, r, refund=True)  # released "tomorrow"
    d1, d2 = usage_docs.get_usage(repo, u, DAY), usage_docs.get_usage(repo, u, "2026-11-21")
    assert (d1.runs, d2.runs) == (0, 1)


def test_interview_release_floor_zero(repo):
    u = uid()
    caps.release(repo, u, caps.Reservation("interview", DAY), refund=True)
    assert usage_docs.get_usage(repo, u, DAY).interviews == 0


def test_user_limits_override_applies_per_kind_period(repo):
    u, s = uid(), settings()
    set_user_fields(repo, u, limits={"interview": {"day": 1}})
    caps.reserve(repo, s, u, "interview", NOON)
    assert period_of(refused(repo, s, u, "interview")) == "day"


def test_usage_view_interview_fields(repo):
    u, s = uid(), settings()
    caps.reserve(repo, s, u, "interview", NOON)
    v = caps.usage_view(repo, s, u, NOON)
    assert (v.interview.day.used, v.interview.day.cap) == (1, 5)
    assert (v.eval.day.used, v.eval.day.cap) == (0, 10)


def _parallel(repo, s, u, kinds, now=NOON):
    barrier = threading.Barrier(len(kinds))

    def attempt(kind):
        barrier.wait(timeout=30)
        try:
            caps.reserve(repo, s, u, kind, now)
            return "ok"
        except ApiError as e:
            return code_of(e)

    with ThreadPoolExecutor(len(kinds)) as ex:
        return list(ex.map(attempt, kinds))


@pytest.mark.parametrize(
    "kind,code", [("eval", "daily_cap_reached"), ("interview", "interview_cap_reached")]
)
def test_parallel_reserve_day_cap_3(repo, kind, code):
    u = uid()
    s = settings(session_cap_day=3, ai_cap_day=3, max_active_runs=1000)
    fill(repo, s, u, kind, 2)
    outs = _parallel(repo, s, u, [kind] * 2)
    assert outs.count("ok") == 1 and outs.count(code) == 1
    day = usage_docs.get_usage(repo, u, DAY)
    assert day.runs + day.interviews == 3


def test_parallel_reserve_mixed_kinds_each_capped_independently(repo):
    u = uid()
    s = settings(session_cap_day=1, ai_cap_day=1, max_active_runs=1000)
    outs = _parallel(repo, s, u, ["eval", "interview"] * 2)
    assert sorted(outs) == ["daily_cap_reached", "interview_cap_reached", "ok", "ok"]
    day = usage_docs.get_usage(repo, u, DAY)
    assert (day.runs, day.interviews) == (1, 1)
    assert data_docs.get_user(repo, u).active_runs == 1


def test_max_active_runs_setting(monkeypatch):
    assert settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "local"}).max_active_runs == 1
    assert settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "local", "MAX_ACTIVE_RUNS": "3"}).max_active_runs == 3
