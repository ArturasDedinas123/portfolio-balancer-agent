"""Send limits and basket weight arithmetic.

Both were inline in `app.py` and untested. They matter now because two frontends will consume
them, and the failure mode is quiet: a second implementation that rounds differently makes the
weights a user *sees* disagree with the weights actually analysed.
"""

import pathlib

import pytest

from src.basket import WEIGHT_MAX, WEIGHT_MIN, clamp_weight, equal_weights, normalise
from src.limits import MAX_MESSAGES_PER_SESSION, RATE_LIMIT_SECONDS, send_block_reason


class TestSendBlocking:
    def test_a_fresh_session_may_send(self):
        assert send_block_reason(count=0, last_ts=0.0, now=1000.0) is None

    def test_the_quota_is_reported_before_the_rate_limit(self):
        """A user who has exhausted the session should be told that, not asked to wait three
        seconds for a message that will be refused anyway."""
        reason = send_block_reason(
            count=MAX_MESSAGES_PER_SESSION, last_ts=1000.0, now=1000.0
        )
        assert "limit for this session" in reason

    def test_messages_sent_too_quickly_are_refused(self):
        reason = send_block_reason(count=1, last_ts=1000.0, now=1000.0 + RATE_LIMIT_SECONDS - 0.1)
        assert "quickly" in reason

    def test_the_gap_is_inclusive_at_the_threshold(self):
        assert send_block_reason(
            count=1, last_ts=1000.0, now=1000.0 + RATE_LIMIT_SECONDS
        ) is None

    def test_one_below_the_quota_still_sends(self):
        assert send_block_reason(
            count=MAX_MESSAGES_PER_SESSION - 1, last_ts=0.0, now=1000.0
        ) is None


class TestBasketWeights:
    @pytest.mark.parametrize("n,each", [(1, 100.0), (2, 50.0), (4, 25.0), (3, 33.3), (7, 14.3)])
    def test_an_even_split_rounds_to_one_decimal(self, n, each):
        assert equal_weights(n) == each

    def test_an_empty_basket_does_not_divide_by_zero(self):
        assert equal_weights(0) == 0.0

    def test_normalise_returns_fractions_in_the_given_order(self):
        out = normalise({"A": 50.0, "B": 50.0}, ["B", "A"])
        assert out == [0.5, 0.5]

    def test_normalise_rescues_a_basket_that_does_not_total_100(self):
        out = normalise({"A": 33.3, "B": 33.3, "C": 33.3}, ["A", "B", "C"])
        assert out == [0.3333, 0.3333, 0.3333]
        assert abs(sum(out) - 1.0) < 0.001

    def test_an_all_zero_basket_yields_zeros_rather_than_raising(self):
        assert normalise({"A": 0.0, "B": 0.0}, ["A", "B"]) == [0.0, 0.0]

    def test_the_display_analysis_gap_is_preserved_not_fixed(self):
        """Documented, deliberate: 3 holdings display 33.3% each but analyse at 33.33%.

        This is current Streamlit behaviour. The extraction must not change it — parity means
        both frontends showing the same thing, and closing the gap is a separate decision with
        a visible effect on a graded UI.
        """
        each = equal_weights(3)
        analysed = normalise({t: each for t in "ABC"}, list("ABC"))
        assert each == 33.3
        assert analysed[0] == 0.3333  # i.e. 33.33%, not 33.3%


class TestWeightClamping:
    """The bound has one definition now. It used to have two, enforced differently.

    Streamlit's `number_input` clamps; React's `min`/`max` attributes are validity hints that
    enforce nothing, so `-5` and `150` reached the agent as real allocations from one frontend
    and not the other (BUG-23).
    """

    @pytest.mark.parametrize("raw,want", [(-5.0, 0.0), (150.0, 100.0), (0.0, 0.0),
                                          (100.0, 100.0), (37.5, 37.5)])
    def test_a_weight_is_forced_into_range(self, raw, want):
        assert clamp_weight(raw) == want

    def test_nan_clamps_low_rather_than_escaping_both_comparisons(self):
        """`min`/`max` on NaN return NaN — every comparison with it is False — so a NaN weight
        would pass straight through a naive clamp and reach `normalise`."""
        assert clamp_weight(float("nan")) == WEIGHT_MIN

    def test_streamlit_takes_all_three_bounds_from_here(self):
        """Parsed, not pattern-matched, because the pattern-matched version failed OPEN.

        The first version searched the call text for the two names and passed if both
        appeared — so swapping `min_value=WEIGHT_MAX, max_value=WEIGHT_MIN` still passed, and
        `step` was not checked at all. A guard against a decision drifting has to know which
        argument received which name.
        """
        import ast

        source = (pathlib.Path(__file__).resolve().parent.parent / "app.py").read_text("utf-8")
        calls = [
            node for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "number_input"
        ]
        assert calls, "the weight input is gone or renamed; this guard needs updating"

        expected = {"min_value": "WEIGHT_MIN", "max_value": "WEIGHT_MAX", "step": "WEIGHT_STEP"}
        for call in calls:
            supplied = {kw.arg: kw.value for kw in call.keywords if kw.arg in expected}
            assert set(supplied) == set(expected), (
                f"number_input must pass all of {sorted(expected)}; got {sorted(supplied)}"
            )
            for arg, name in expected.items():
                value = supplied[arg]
                assert isinstance(value, ast.Name) and value.id == name, (
                    f"app.py passes {arg}={ast.unparse(value)}, not the shared {name} — "
                    "src/basket.py owns the weight bounds"
                )

    def test_the_shared_bounds_are_the_values_the_tool_expects(self):
        assert (WEIGHT_MIN, WEIGHT_MAX) == (0.0, 100.0)


class TestTheBasketFixtureIsNotStale:
    """`tests/fixtures/basket.json` is a generated artifact, so it needs a freshness gate.

    The TypeScript suite asserts its arithmetic and its prompts against this file. Change
    `src/basket.py` or `src/ui_prompts.py` without regenerating and the web tests keep passing
    against yesterday's answers — silently, which is exactly the hole `schema.ts` had before
    `make test-schema` existed.

    Verified by mutation: altering the rounding in `src/basket.py` leaves all 162 web tests
    green without this.
    """

    def test_the_committed_fixture_matches_what_python_produces_now(self):
        import json
        import pathlib

        from scripts.harvest_view_fixtures import build_basket_fixture

        committed = pathlib.Path(__file__).resolve().parent / "fixtures" / "basket.json"
        assert committed.exists(), "run: make goldens"
        assert json.loads(committed.read_text(encoding="utf-8")) == build_basket_fixture(), (
            "tests/fixtures/basket.json is stale — run `make goldens`, and check the "
            "TypeScript in web/src/basket.ts and web/src/prompts.ts still agrees"
        )
