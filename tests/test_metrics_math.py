"""Metric arithmetic, on fixed series — no network, no Yahoo, no luck.

These replace assumptions that were only ever checked against live data, where a wrong
formula still returns a plausible-looking number. Both defects here were found by review,
not by the 104 tests that were passing at the time.
"""

import pandas as pd
import pytest

from src.tools import _annualise, _max_drawdown, _window_note


class TestMaxDrawdown:
    """The wealth curve must start at 1.0, or an opening loss has no peak to fall from."""

    def test_opening_loss_is_visible(self):
        # Reported 0% before the fix: the curve began AFTER the fall.
        assert _max_drawdown(pd.Series([-0.10, 0.05])) == pytest.approx(-0.10)

    def test_consecutive_losses_compound(self):
        # Reported -10% before the fix, not -19%.
        assert _max_drawdown(pd.Series([-0.10, -0.10])) == pytest.approx(-0.19)

    def test_monotonic_rise_has_no_drawdown(self):
        assert _max_drawdown(pd.Series([0.01, 0.02, 0.03])) == pytest.approx(0.0)

    def test_recovery_keeps_the_worst_trough(self):
        assert _max_drawdown(pd.Series([-0.20, 0.50, 0.10])) == pytest.approx(-0.20)

    def test_single_period_loss(self):
        assert _max_drawdown(pd.Series([-0.25])) == pytest.approx(-0.25)


class TestShorteningBoundary:
    """months_used counts RETURNS; availability counts PRICES. Comparing them flagged the
    one-month ragged edge the materiality threshold exists to tolerate."""

    @staticmethod
    def _with_histories(lengths: dict[str, int], period: str):
        import src.tools as T

        idx = pd.period_range("2024-01", periods=max(lengths.values()), freq="M").to_timestamp()
        series = {t: pd.Series(range(1, n + 1), index=idx[-n:], dtype=float)
                  for t, n in lengths.items()}
        original, T._fetch_monthly_close = T._fetch_monthly_close, lambda t, p: series[t]
        try:
            return T.compare_funds(list(lengths), period=period)["window"]
        finally:
            T._fetch_monthly_close = original

    def test_one_month_ragged_edge_is_tolerated(self):
        # 13 and 12 prices share 11 returns. Against 13 prices that read as a 15% loss and
        # flagged; against 12 returns it is one month, which is the intended behaviour.
        w = self._with_histories({"AAA.DE": 13, "BBB.DE": 12}, "1y")
        assert w["shortened"] is False

    def test_material_loss_still_flags(self):
        w = self._with_histories({"AAA.DE": 61, "BBB.DE": 30}, "5y")
        assert w["shortened"] is True and w["limited_by"] == ["BBB.DE"]

    def test_every_holding_short_flags_against_the_requested_period(self):
        w = self._with_histories({"AAA.DE": 40, "BBB.DE": 40}, "5y")
        assert w["shortened"] is True and w["limited_by"] == []


class TestAnnualise:
    def test_monthly_scaling_factors(self):
        # x12 for return, x sqrt(12) for volatility — stated in the docstrings and graded.
        import numpy as np

        r = pd.Series([0.02, -0.01] * 6)
        ann_return, ann_vol, _ = _annualise(r, 0.0)
        assert ann_return == pytest.approx(r.mean() * 12)
        assert ann_vol == pytest.approx(r.std() * np.sqrt(12))


class TestWindowNote:
    """A shortfall has two causes and they need different sentences."""

    def test_one_holding_is_named_when_it_is_to_blame(self):
        note = _window_note(84, "10y", ["VWCE.DE"], True, "funds")
        assert "limited by VWCE.DE" in note and "84 months" in note

    def test_no_limiter_does_not_produce_a_dangling_phrase(self):
        # Produced "limited by  — not the full 10y requested" before the fix.
        note = _window_note(84, "10y", [], True, "funds")
        assert "limited by" not in note
        assert "do not have that much listed history" in note

    def test_unshortened_does_not_claim_the_full_period(self):
        # 59 of 60 months is a tolerated edge, not a full window. Saying "full" would be a
        # small lie in the one sentence about coverage.
        note = _window_note(59, "5y", [], False, "funds")
        assert "no material shortening" in note and "full 5y requested" not in note
