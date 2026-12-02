"""Price calculation preserves reported provider costs and counts cached input once."""

from pathlib import Path

import pytest

from onolys_engine import ConfigError, CostEstimate, PriceBook, resolve_cost
from onolys_engine.implementation.llm.prices import price_book
from onolys_engine.implementation.utils.constants import PRICES_ENV


def test_reported_zero_wins_over_unknown_model():
    assert PriceBook({}).estimate({"cost_usd": 0, "input_tokens": 100}, "unknown") == (
        CostEstimate(0.0, False, "usage.cost_usd"))


def test_token_cost_preserves_rate_provenance_without_adding_cache_twice():
    book = PriceBook({"model": {"input_usd_per_million": 2, "output_usd_per_million": 4,
                                "source": "test rates", "rate_as_of": "2026-11-01"}})
    assert book.estimate({"input_tokens": 1_000_000, "output_tokens": 500_000,
                          "cached_input_tokens": 300_000}, "model") == (
        CostEstimate(4.0, True, "test rates", "2026-11-01"))
    assert book.estimate({}, "unknown").cost_usd is None


@pytest.mark.parametrize("rate", [-1, float("inf"), float("nan")])
def test_invalid_rates_are_rejected(rate):
    with pytest.raises(ValueError, match="finite and non-negative"):
        PriceBook({"model": {"input_usd_per_million": rate,
                              "output_usd_per_million": 1}}).estimate({}, "model")


@pytest.mark.parametrize("rate", ["-1", ".inf", ".nan"])
def test_price_file_rejects_negative_and_nonfinite_rates(tmp_path, rate):
    path = tmp_path / "prices.yaml"
    path.write_text(
        f'models:\n  model: {{input_usd_per_million: {rate}, rate_as_of: "2026-11-01"}}\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="input_usd_per_million"):
        PriceBook.from_yaml(path)


@pytest.mark.parametrize(("contents", "field"), [
    ("models: {model: {output_usd_per_million: 0}}", "rate_as_of"),
    ("models: {model: {input_usd_per_million: 1, rate_as_of: null}}", "rate_as_of"),
    ("models: {model: {sources: typo}}", "sources"),
    ("models: {}\ncurrency: USD", "currency"),
    ("models: []", "models"),
    ("models: [", "prices.yaml"),
])
def test_price_file_rejects_invalid_config(tmp_path, contents, field):
    path = tmp_path / "prices.yaml"
    path.write_text(contents, encoding="utf-8")

    with pytest.raises(ConfigError, match=field):
        PriceBook.from_yaml(path)


def test_unreadable_price_file_raises_config_error(tmp_path):
    with pytest.raises(ConfigError, match="missing.yaml"):
        PriceBook.from_yaml(tmp_path / "missing.yaml")


def test_committed_price_file_keeps_cost_and_provenance():
    book = PriceBook.from_yaml(Path(__file__).resolve().parents[4] / "infra/prices.yaml")
    usage = {"input_tokens": 1_000_000, "output_tokens": 500_000}

    estimate = book.estimate(usage, "typesafe/jev-1.14.0")
    assert estimate.cost_usd == pytest.approx(0.042)
    assert estimate.is_estimate is True and estimate.rate_as_of == "2026-11-30"
    assert estimate.source.startswith("LiteLLM 1.111.0 bundled pricing")
    assert book.estimate(usage, "gemini/gemini-4-hydrogen") == CostEstimate(None, True)


def test_price_file_preserves_null_rows_and_unquoted_snapshot_dates(tmp_path):
    path = tmp_path / "prices.yaml"
    path.write_text(
        "models:\n"
        "  unpriced: null\n"
        "  priced: {input_usd_per_million: 1, output_usd_per_million: 0, rate_as_of: 2026-11-01}\n",
        encoding="utf-8",
    )

    book = PriceBook.from_yaml(path)
    assert book.estimate({}, "unpriced") == CostEstimate(None, True)
    assert book.estimate({}, "priced") == CostEstimate(0.0, True, rate_as_of="2026-11-01")


@pytest.mark.parametrize("reported", [None, 0.0, 1.25])
def test_resolve_cost_keeps_bookkeeping_available_with_invalid_prices(
    tmp_path, monkeypatch, request, reported,
):
    path = tmp_path / "prices.yaml"
    path.write_text("models: {model: {unexpected: 1}}", encoding="utf-8")
    monkeypatch.setenv(PRICES_ENV, str(path))
    price_book.cache_clear()
    request.addfinalizer(price_book.cache_clear)

    assert resolve_cost({"input_tokens": 10, "cost_usd": reported}, "model") == reported


def test_resolve_cost_allows_unset_price_file(monkeypatch, request):
    monkeypatch.delenv(PRICES_ENV, raising=False)
    price_book.cache_clear()
    request.addfinalizer(price_book.cache_clear)

    assert resolve_cost({}, "model") is None
    assert resolve_cost({"cost_usd": 0}, "model") == 0.0


def test_resolve_cost_keeps_fallback_after_estimation_error():
    book = PriceBook({"model": {"input_usd_per_million": -1, "output_usd_per_million": 1}})

    assert resolve_cost({}, "model", book) is None
