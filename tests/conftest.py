"""Shared fixtures.

The window and comparison tests used to call Yahoo Finance directly, which made them
integration tests wearing unit-test clothing: they needed a network, took seconds instead
of milliseconds, and — worse — asserted against whatever history a live fund happened to
have. `VWCE.DE has 85 months` is true today and will not be next year, so a passing test
proved the network was up rather than the code was right.
"""

from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture
def prices():
    """Build a monthly close series of `n` points ending at a fixed date."""

    def _make(n: int, start: float = 100.0, step: float = 1.0) -> pd.Series:
        idx = pd.period_range(end="2026-08", periods=n, freq="M").to_timestamp()
        return pd.Series([start + step * i for i in range(n)], index=idx, dtype=float)

    return _make


@pytest.fixture
def fake_market(monkeypatch, prices):
    """Serve fixed histories in place of Yahoo.

    Usage: `fake_market({"AAA.DE": 120, "BBB.DE": 85})` — a ticker maps to how many months
    of history it has, so a test states the situation it is testing rather than depending
    on a fund's real listing date.
    """

    def _install(lengths: dict[str, int]):
        series = {t: prices(n) for t, n in lengths.items()}

        def _fetch(ticker, period):
            try:
                return series[ticker]
            except KeyError:
                from src.tools import _DataError

                raise _DataError(f"No data for '{ticker}'.") from None

        monkeypatch.setattr("src.tools._fetch_monthly_close", _fetch)
        return series

    return _install
