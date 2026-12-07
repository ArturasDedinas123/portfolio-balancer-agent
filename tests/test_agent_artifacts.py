"""Per-turn artifacts must not leak between turns.

Regression test for a real defect: the checkpointer returns the whole thread, so
collecting artifacts from it re-rendered every previous turn's charts and tables beneath
each new answer. Reported from the UI — three consecutive answers each carried the same
stale comparison table and portfolio pie.

The v1 code reset a module-level sink before each turn. Removing that sink fixed a
concurrency defect but silently dropped the per-turn scoping, which had to be restored
explicitly.
"""

import pytest
from dataclasses import dataclass, field

from src.agent import _collect_artifacts, _turn_messages


@dataclass
class FakeMessage:
    """Stands in for a ToolMessage carrying an artifact."""

    artifact: dict | None = None
    content: str = ""


def tool_msg(tool: str, result: dict | None = None) -> FakeMessage:
    return FakeMessage(artifact={"kind": "tool_result", "tool": tool, "result": result or {}})


def source_msg(*names: str) -> FakeMessage:
    return FakeMessage(
        artifact={"kind": "sources", "sources": [{"source": n, "content": "", "snippet": ""} for n in names]}
    )


class TestTurnScoping:
    def test_returns_only_messages_after_the_prior_count(self):
        history = [FakeMessage(), FakeMessage(), FakeMessage()]
        current = [tool_msg("propose_allocation")]
        assert _turn_messages(history + current, len(history)) == current

    def test_first_turn_keeps_everything(self):
        msgs = [FakeMessage(), tool_msg("compare_funds")]
        assert _turn_messages(msgs, 0) == msgs

    def test_negative_prior_count_is_clamped(self):
        # A missing checkpoint must not silently drop this turn's output.
        msgs = [tool_msg("x")]
        assert _turn_messages(msgs, -5) == msgs


class TestNoLeakBetweenTurns:
    def test_previous_turn_tools_do_not_reappear(self):
        # The reported sequence: a tool-heavy turn, then a turn using a different tool.
        turn1 = [tool_msg("compare_funds"), tool_msg("analyze_portfolio")]
        turn2 = [tool_msg("propose_allocation")]
        scoped = _turn_messages(turn1 + turn2, len(turn1))
        assert [t["tool"] for t in _collect_artifacts(scoped)["tool_results"]] == ["propose_allocation"]

    def test_a_turn_with_no_tools_reports_none(self):
        # Turn 3 in the report: a sensible answer that still dragged the old charts along.
        turn1 = [tool_msg("analyze_portfolio")]
        turn2 = [FakeMessage(content="a plain answer")]
        scoped = _turn_messages(turn1 + turn2, len(turn1))
        assert _collect_artifacts(scoped)["tool_results"] == []

    def test_sources_are_scoped_too(self):
        turn1 = [source_msg("etf_primer.md")]
        turn2 = [source_msg("rebalancing.md")]
        out = _collect_artifacts(_turn_messages(turn1 + turn2, len(turn1)))
        assert [s["source"] for s in out["sources"]] == ["rebalancing.md"]

    def test_unscoped_collection_would_have_leaked(self):
        # Documents the bug: without scoping, both turns' artifacts come back. If this
        # ever stops being true the scoping has become redundant, not broken.
        turn1 = [tool_msg("compare_funds")]
        turn2 = [tool_msg("propose_allocation")]
        assert len(_collect_artifacts(turn1 + turn2)["tool_results"]) == 2


class TestModelViewKeepsWhatThePromptRequires:
    """Anything the model is REQUIRED to say must survive the trimming.

    This function exists to save tokens, and it has now twice removed the thing the system
    prompt orders the model to relay. BUG-12: `window` and `assumptions` were trimmed, so the
    model was told to disclose a shortened comparison window it had never been shown. Found
    again in a manual pass: `mandate` and `comparison_note` were trimmed, leaving the model
    two performance numbers per fund and an instruction to lead with what each fund tracks.
    It reported a global BOND fund as having "less favourable historical risk-return
    characteristics" than a global EQUITY fund — the only thing the data it held allowed.

    The first fix carried no test, which is why the same class came back.
    """

    ROWS = [
        {"ticker": "AGGU.L", "name": "iShares Core Global Aggregate Bond", "region": "Global",
         "sub_type": "Aggregate", "ter_pct": 0.10, "mandate": "iShares Core Global Aggregate Bond — Global, Aggregate, TER 0.1%",
         "annualized_return": 0.008, "annualized_volatility": 0.045, "sharpe_ratio": 0.18,
         "max_drawdown": -0.138, "n_months": 84},
        {"ticker": "VWCE.DE", "name": "Vanguard FTSE All-World", "region": "Global",
         "sub_type": "Large/Mid cap", "ter_pct": 0.19, "mandate": "Vanguard FTSE All-World — Global, Large/Mid cap, TER 0.19%",
         "annualized_return": 0.134, "annualized_volatility": 0.135, "sharpe_ratio": 0.99,
         "max_drawdown": -0.191, "n_months": 84},
    ]
    RESULT = {
        "period": "10y",
        "rows": ROWS,
        "comparison_note": "These funds track DIFFERENT mandates, so neither is a better version of the other.",
        "window": {"shortened": True, "months_used": 84, "limited_by": ["VWCE.DE"],
                   "requested_period": "10y", "note": "…not the full 10y requested"},
        "assumptions": "Historical, monthly data.",
    }

    def _view(self):
        from src.agent import _compare_model_view

        return _compare_model_view(self.RESULT)

    def test_the_mandate_line_reaches_the_model(self):
        """Without it the model has only returns and Sharpe, and can only rank them."""
        for row in self._view()["rows"]:
            assert row.get("mandate"), f"{row['ticker']} reached the model with no mandate"

    def test_the_comparison_note_reaches_the_model(self):
        # The prompt says to relay this whenever the user asks which fund is better.
        assert "DIFFERENT mandates" in (self._view().get("comparison_note") or "")

    def test_window_and_assumptions_survive(self):
        # BUG-12, previously fixed without a regression test.
        view = self._view()
        assert view.get("window", {}).get("shortened") is True
        assert view.get("assumptions")

    @pytest.mark.parametrize("field", [
        "annualized_volatility",   # "how the equities contrast with the bonds" needs it
        "max_drawdown",
        "n_months",                # so the model can see the rows really are aligned
    ])
    def test_figures_the_prompt_asks_about_reach_the_model(self, field):
        """Omitting these did not save a tool call, it caused two.

        The prompt asks for 2-3 sentences contrasting the funds; volatility is what that
        contrast is made of. Without it the model called get_fund_metrics per fund to fetch
        what it had been told to discuss, and the standalone tables then showed different
        figures from the aligned comparison for the same fund (BUG-19).
        """
        for row in self._view()["rows"]:
            assert row.get(field) is not None, f"{row['ticker']} reached the model without {field}"

    def test_error_rows_pass_through_untouched(self):
        from src.agent import _compare_model_view

        view = _compare_model_view({"rows": [{"ticker": "BAD.DE", "error": "No data"}]})
        assert view["rows"][0]["error"] == "No data"
