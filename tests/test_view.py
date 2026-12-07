"""The turn view-model.

Two properties here are load-bearing and the rest is detail.

**Coverage is derived, not enumerated.** The AST test this replaces iterates a hardcoded
tuple of three tool names, so it guards the branches that exist rather than the ones that
should. The test below names no tool at all: for every result in the corpus, if the window
was shortened then that result's own card must carry that window's own sentence.

**Nothing serialises loosely.** Every view must survive `json.dumps(..., allow_nan=False)`.
Default `json.dumps` accepts NaN and emits a bare `NaN` token — invalid JSON that throws in a
browser — so a test that merely calls `json.dumps` proves nothing.
"""

import json

import pytest

from src.disclosure import render_window, window_facts
from src.view import (
    MISSING,
    UNDEFINED,
    UNDEFINED_VARIANCE,
    UNDEFINED_VOLATILITY,
    Card,
    build_card,
    build_view,
    dedupe_sources,
    to_json,
    turn_cost_line,
)


def _metrics(**over):
    base = {
        "ticker": "VGEA.DE", "period": "10y",
        "annualized_return": -0.0063, "annualized_volatility": 0.0595,
        "sharpe_ratio": -0.11, "max_drawdown": -0.2146, "n_months": 89,
        "window": {"shortened": True, "months_used": 89, "requested_period": "10y",
                   "note": "89 months, not the full 10y requested"},
        "assumptions": "Monthly data; historical, not predictive.",
    }
    base.update(over)
    return {"tool": "get_fund_metrics", "result": base}


def _portfolio(correlation=None, **over):
    base = {
        "tickers": ["A", "B"], "weights": [0.5, 0.5], "period": "10y",
        "annualized_return": 0.0531, "annualized_volatility": 0.0873,
        "sharpe_ratio": 0.61, "max_drawdown": -0.1701, "n_months": 89,
        "correlation": correlation if correlation is not None else [[1.0, 0.39], [0.39, 1.0]],
        "window": {"shortened": False},
        "assumptions": "historical",
    }
    base.update(over)
    return {"tool": "analyze_portfolio", "result": base}


class TestDisclosureIsBoundToItsOwnCard:
    def test_every_shortened_result_carries_its_own_sentence(self):
        """The derived property. **No tool name appears in this test.**

        A tenth window-bearing tool is covered the moment one fixture exercises it, and a
        tool with no card branch is covered by the fallback rather than vanishing.
        """
        results = [
            _metrics(),
            _portfolio(window={"shortened": True, "months_used": 89, "requested_period": "10y",
                               "note": "89 shared months"}),
            {"tool": "compare_funds", "result": {
                "period": "10y", "rows": [],
                "window": {"shortened": True, "months_used": 89, "note": "89 common months"}}},
            {"tool": "a_tool_invented_next_year", "result": {
                "whatever": 1, "window": {"shortened": True, "months_used": 12,
                                          "note": "12 months only"}}},
        ]
        for tr in results:
            card, _ = build_card(tr, show_provenance=False)
            facts = window_facts(tr["result"])
            assert facts is not None, "fixture must exercise a shortened window"
            assert card.disclosure == render_window(facts), (
                f"{tr['tool']}: card must carry its own window's sentence"
            )

    def test_an_unshortened_result_carries_no_sentence(self):
        card, _ = build_card(_portfolio(), show_provenance=False)
        assert card.disclosure is None

    def test_a_card_cannot_be_built_without_deciding(self):
        """No default. A TypedDict would let a missing key through; the repo runs no checker."""
        with pytest.raises(TypeError):
            Card(tool="x", title="x", policy_version=None,  # type: ignore[call-arg]
                 body=(), footnote=None, detail=None)


class TestUnknownToolsAreLoudNotSilent:
    def test_an_unrecognised_tool_still_produces_a_card(self):
        """`app.py`'s branch chain has no terminal `else`, so this rendered nothing at all."""
        card, _ = build_card({"tool": "brand_new_tool", "result": {"a": 1}},
                             show_provenance=False)
        assert card.tool == "brand_new_tool"
        assert "Unrendered" in card.title
        assert card.body, "the fallback must show something"

    def test_the_fallback_still_discloses(self):
        card, _ = build_card(
            {"tool": "brand_new_tool",
             "result": {"window": {"shortened": True, "note": "8 months only"}}},
            show_provenance=False,
        )
        assert card.disclosure == "8 months only"

    def test_an_errored_result_becomes_a_visible_card(self):
        card, _ = build_card({"tool": "get_fund_metrics", "result": {"error": "no data"}},
                             show_provenance=False)
        assert "no data" in card.body[0].text


class TestNumbersCarryAReason:
    def test_a_missing_value_is_distinguished_from_undefined_arithmetic(self):
        card, _ = build_card(_metrics(sharpe_ratio=None), show_provenance=False)
        sharpe = card.body[0].rows[2][1]
        assert sharpe.display == "n/a" and sharpe.reason == MISSING

        card, _ = build_card(_metrics(sharpe_ratio=float("nan")), show_provenance=False)
        sharpe = card.body[0].rows[2][1]
        assert sharpe.display == "n/a" and sharpe.reason == UNDEFINED_VOLATILITY

    def test_matrix_cells_are_sanitised_too(self):
        """Verified upstream: two constant-price holdings give an ALL-NaN correlation matrix,
        not merely a NaN Sharpe. Sanitising scalars alone leaves the larger surface."""
        nan = float("nan")
        card, _ = build_card(_portfolio(correlation=[[nan, nan], [nan, nan]]),
                             show_provenance=False)
        matrix = card.body[1]
        for row in matrix.values:
            for cell in row:
                assert cell.value is None and cell.reason == UNDEFINED_VARIANCE

    def test_a_failed_comparison_row_says_which_fund_failed(self):
        card, alerts = build_card({"tool": "compare_funds", "result": {"period": "10y", "rows": [
            {"ticker": "GOOD.DE", "annualized_return": 0.1, "annualized_volatility": 0.2,
             "sharpe_ratio": 0.5, "max_drawdown": -0.1, "n_months": 60},
            {"ticker": "BAD.DE", "error": "no price history"},
        ]}}, show_provenance=False)
        bad = card.body[0].rows[1]
        assert bad[1].display == "—" and bad[1].reason == "fund_error"
        assert any("BAD.DE" in a.text for a in alerts)


class TestChartsCannotSilentlyDisagree:
    """The defect this class exists for: a two-holding result with one unusable weight used
    to produce a one-slice donut beside a matrix still labelled with both holdings, and a
    reader had no way to tell. Silent omission inside the boundary built to prevent it.
    """

    def test_an_unusable_weight_keeps_its_holding_and_says_why(self):
        card, alerts = build_card(_portfolio(weights=[0.5, float("nan")]),
                                  show_provenance=False)
        donut = card.body[0]
        assert donut.labels == ("A", "B"), "no holding may be dropped from the chart"
        assert donut.values[1].value is None and donut.values[1].reason
        assert any("B" in a.text for a in alerts)

    def test_more_labels_than_weights_alerts_rather_than_truncating(self):
        """`zip` silently truncated unequal sequences — the mismatch vanished with the data."""
        card, alerts = build_card(_portfolio(tickers=["A", "B", "C"], weights=[0.5, 0.5]),
                                  show_provenance=False)
        assert card.body[0].labels == ("A", "B", "C")
        assert len(card.body[0].values) == 3
        assert any("malformed" in a.text.lower() for a in alerts)

    def test_a_non_square_matrix_is_withheld_loudly(self):
        card, alerts = build_card(_portfolio(correlation=[[1.0]]), show_provenance=False)
        assert not any(b.kind == "matrix" for b in card.body)
        assert any("correlation matrix" in a.text for a in alerts)

    def test_a_well_formed_portfolio_raises_nothing(self):
        card, alerts = build_card(_portfolio(), show_provenance=False)
        assert alerts == ()
        assert [c.display for c in card.body[0].values] == ["50.00%", "50.00%"]
        assert any(b.kind == "matrix" for b in card.body)


class TestReasonsAreNotGuesses:
    def test_only_sharpe_blames_volatility(self):
        """Claiming "undefined because volatility is zero" for a NaN return or drawdown is a
        guess dressed as an explanation, which is worse than saying "undefined"."""
        nan = float("nan")
        card, _ = build_card(
            _metrics(annualized_return=nan, max_drawdown=nan, sharpe_ratio=nan),
            show_provenance=False,
        )
        rows = card.body[0].rows
        assert rows[0][1].reason == UNDEFINED          # return
        assert rows[3][1].reason == UNDEFINED          # drawdown
        assert rows[2][1].reason == UNDEFINED_VOLATILITY  # sharpe


class TestProseFieldsCannotBreakSerialisation:
    @pytest.mark.parametrize("field", ["policy_version", "assumptions"])
    def test_a_non_finite_prose_field_is_coerced(self, field):
        """These are copied straight from an untyped result and are not thought of as
        numeric, so a float NaN here would defeat strict serialisation through the back door."""
        card, _ = build_card(_metrics(**{field: float("nan")}), show_provenance=False)
        json.dumps(to_json(build_view({"tool_results": [_metrics(**{field: float("nan")})]})),
                   allow_nan=False)
        assert getattr(card, "policy_version" if field == "policy_version" else "footnote") is None


class TestTheFallbackShowsValuesNotJustKeys:
    def test_values_are_rendered(self):
        """"Shown unformatted" while showing only key names is not showing the result. A
        reader who cannot see the values cannot check the numbers."""
        card, _ = build_card({"tool": "new_tool", "result": {"alpha": 42, "beta": "x"}},
                             show_provenance=False)
        table = next(b for b in card.body if b.kind == "table")
        rendered = {r[0].display: r[1].display for r in table.rows}
        assert rendered == {"alpha": "42", "beta": "x"}


class TestMatrixKeepsItsEncoding:
    def test_the_colour_domain_travels_with_the_data(self):
        """Without a fixed domain a frontend ships `zauto` and 0.95 stops being
        distinguishable from 0.62 — the exact reading BUGS.md LIMIT-2 depends on."""
        card, _ = build_card(_portfolio(), show_provenance=False)
        m = card.body[1]
        assert (m.scale_min, m.scale_max, m.scale_mid) == (-1.0, 1.0, 0.0)
        assert m.diverging and m.cell_labels and m.decimals == 2


class TestTurnOrderAndComposition:
    def test_the_grounding_alert_comes_first(self):
        view = build_view({"tool_results": [_metrics()], "ungrounded_tickers": ["FAKE.DE"]})
        assert "FAKE.DE" in view.alerts[0].text

    def test_provenance_renders_once_and_on_the_longest(self):
        short, long_ = "policy v1.", "policy v1. Plus the even-split and 5% rules."
        view = build_view({"tool_results": [
            {"tool": "propose_allocation", "result": {"assumptions_detail": short,
                                                      "target_weights_pct": {"Equity": 85.0}}},
            {"tool": "build_portfolio", "result": {"assumptions_detail": long_, "holdings": []}},
        ]})
        details = [c.detail for c in view.cards if c.detail]
        assert len(details) == 1 and details[0].text == long_

    def test_sources_dedupe_on_file_and_opening_text(self):
        out = dedupe_sources([
            {"source": "a.md", "snippet": "x" * 80},
            {"source": "a.md", "snippet": "x" * 80 + " different tail"},
            {"source": "b.md", "snippet": "y"},
            "not a dict",
        ])
        assert [s.source for s in out] == ["a.md", "b.md"]

    @pytest.mark.parametrize("artifacts", [None, {}, {"tool_results": []}])
    def test_an_empty_turn_is_empty_not_broken(self, artifacts):
        view = build_view(artifacts)
        assert view.cards == () and view.alerts == ()

    def test_cost_is_absent_without_usage_or_elapsed_time(self):
        assert turn_cost_line(None) is None
        assert turn_cost_line({"model_calls": 2}) is None
        assert "2 model calls" in turn_cost_line(
            {"total_tokens": 10, "input_tokens": 8, "output_tokens": 2, "model_calls": 2})
        assert "1 model call" in turn_cost_line(
            {"total_tokens": 10, "input_tokens": 8, "output_tokens": 2, "model_calls": 1})

    def test_elapsed_time_is_visible_without_token_counts(self):
        assert build_view({"elapsed_s": 12.34}).cost == "12.3 s elapsed"


class TestStrictSerialisation:
    @pytest.mark.parametrize("artifacts", [
        {"tool_results": [_metrics()]},
        {"tool_results": [_portfolio()]},
        {"tool_results": [_portfolio(correlation=[[float("nan")] * 2] * 2,
                                     sharpe_ratio=float("nan"))]},
        {"tool_results": [_metrics(annualized_return=float("inf"))]},
        {"tool_results": [{"tool": "unknown_tool", "result": {"x": float("nan")}}]},
        {"tool_results": [_metrics()], "ungrounded_tickers": ["FAKE.DE"],
         "sources": [{"source": "a.md", "snippet": "s"}],
         "usage": {"total_tokens": 1, "input_tokens": 1, "output_tokens": 0, "model_calls": 1}},
    ])
    def test_every_view_survives_strict_json(self, artifacts):
        """`allow_nan=False` is the point. Default `json.dumps` accepts NaN and emits invalid
        JSON, so asserting "it does not raise" without the flag asserts nothing."""
        json.dumps(to_json(build_view(artifacts)), allow_nan=False)


class TestAMissingMatrixIsNotSilence:
    def test_a_portfolio_with_no_correlation_matrix_alerts(self):
        """`if matrix and not square` let the emptiest case through: holdings but no matrix at
        all produced no heatmap and no explanation. A 1x1 wrong matrix alerted; 0x0 did not."""
        card, alerts = build_card(_portfolio(correlation=[]), show_provenance=False)
        assert not any(b.kind == "matrix" for b in card.body)
        assert any("correlation matrix" in a.text for a in alerts)
