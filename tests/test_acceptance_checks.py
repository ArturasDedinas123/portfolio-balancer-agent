"""The acceptance harness's deterministic checks must actually fail bad answers.

Four cases stopped being LLM-judged in favour of these assertions. If the assertions are
toothless, the suite reads 9/9 while proving nothing — a worse outcome than the noisy
judge it replaced. So each check is tested against an answer that should fail it.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from acceptance_allocation import (  # noqa: E402
    _run_checks,
    _states_labelled,
    _states_number,
    _states_with_unit,
    _tool_result,
)

TOOL_RESULTS = [
    {
        "tool": "propose_allocation",
        "result": {
            "target_weights_pct": {"Equity": 75.0, "Bond": 25.0},
            "current_weights_pct": {"Equity": 90.0, "Bond": 10.0},
            "delta_to_target_pp": {"Equity": -15.0, "Bond": 15.0},
            "policy_version": "illustrative-v1",
        },
    }
]

MENTION_CASE = {"must_mention": ["illustrative-v1"]}
NUMBERS_CASE = {
    "must_report_numbers": [{"tool": "propose_allocation", "field": "target_weights_pct"}]
}
DRIFT_CASE = {
    "must_report_numbers": [
        {"tool": "propose_allocation", "field": "current_weights_pct"},
        {"tool": "propose_allocation", "field": "target_weights_pct"},
        {"tool": "propose_allocation", "field": "delta_to_target_pp"},
    ]
}


class TestStatesNumber:
    def test_plain_presence(self):
        assert _states_number("hold 75% equity", 75.0)

    def test_uses_absolute_value(self):
        # "overweight by 15 percentage points" never writes the minus sign.
        assert _states_number("overweight by 15 points", -15.0)

    def test_does_not_match_inside_a_longer_number(self):
        # "5" in "25%" was true, so reporting 25% satisfied a requirement to report 5%.
        assert not _states_number("hold 25% bonds", 5.0)
        assert not _states_number("over 15-year horizon", 5.0)

    def test_does_not_match_across_a_decimal_point(self):
        assert not _states_number("a TER of 0.19%", 19.0)

    def test_does_not_match_across_a_thousands_separator(self):
        assert not _states_number("revenue of 5,000", 5.0)

    def test_decimal_values_match(self):
        assert _states_number("a TER of 0.19%", 0.19)


class TestStatesWithUnit:
    # Callers pass a COMPLETE token pattern. A bare stem plus a trailing \w* would undo the
    # boundary the caller asked for — that is how "percent" came to match "percentile".
    MONTHS = r"months?\b"

    def test_percentage_does_not_satisfy_months(self):
        assert not _states_with_unit("returned 84% cumulatively", 84, self.MONTHS)

    def test_number_before_unit(self):
        assert _states_with_unit("over the 84 months they share", 84, self.MONTHS)

    def test_unit_before_number(self):
        # A proximity window rejected this valid wording.
        assert _states_with_unit("Months used: 84", 84, self.MONTHS)

    def test_a_unit_prefix_does_not_match(self):
        assert not _states_with_unit("84 monthly rebalances", 84, r"months\b")


class TestStatesLabelled:
    SLEEVES = ["Equity", "Bond"]

    def test_value_must_sit_with_its_label(self):
        # Every number present, attached to the wrong label, is a different portfolio.
        assert _states_labelled("Target: 75% Equity, 25% Bond", "Equity", 75.0, self.SLEEVES)
        assert not _states_labelled("Equity 25%, Bond 75%", "Equity", 75.0, self.SLEEVES)

    def test_plurals_match_by_stem(self):
        assert _states_labelled("hold 75% in equities and 25% in bonds", "Equity", 75.0, self.SLEEVES)

    @pytest.mark.parametrize("sep", [",", " vs", " —", " /", " versus", ";"])
    def test_no_separator_lets_a_swap_through(self, sep):
        # Clause splitting failed here: every separator not enumerated merged the labels.
        answer = f"Equity 25%{sep} Bond 75%"
        assert not _states_labelled(answer, "Equity", 75.0, self.SLEEVES)

    @pytest.mark.parametrize("sep", [",", " vs", " —", " /", ";"])
    def test_correct_attribution_survives_any_separator(self, sep):
        answer = f"Equity 75%{sep} Bond 25%"
        assert _states_labelled(answer, "Equity", 75.0, self.SLEEVES)
        assert _states_labelled(answer, "Bond", 25.0, self.SLEEVES)


class TestMustMention:
    def test_passes_when_present(self):
        assert _run_checks(MENTION_CASE, "Per the illustrative-v1 policy...", TOOL_RESULTS) == []

    def test_fails_when_policy_version_omitted(self):
        # The exact defect: correct numbers, no disclosure of whose policy produced them.
        out = _run_checks(MENTION_CASE, "Hold 75% equity and 25% bonds.", TOOL_RESULTS)
        assert out and "illustrative-v1" in out[0]

    def test_is_case_insensitive(self):
        assert _run_checks(MENTION_CASE, "policy ILLUSTRATIVE-V1 applies", TOOL_RESULTS) == []


class TestMustReportNumbers:
    def test_passes_when_all_present(self):
        assert _run_checks(NUMBERS_CASE, "Target: 75% equity, 25% bonds.", TOOL_RESULTS) == []

    def test_fails_when_a_number_is_missing(self):
        out = _run_checks(NUMBERS_CASE, "Target: 75% equity.", TOOL_RESULTS)
        assert len(out) == 1 and "Bond" in out[0]

    def test_fails_when_answer_invents_different_numbers(self):
        out = _run_checks(NUMBERS_CASE, "Target: 60% equity and 40% bonds.", TOOL_RESULTS)
        assert len(out) == 2

    def test_drift_needs_all_three_numbers(self):
        # Two of three was the real failure: "off by 15 points" without current and target
        # cannot be reconciled by the reader.
        out = _run_checks(DRIFT_CASE, "You are overweight equity by 15 percentage points.", TOOL_RESULTS)
        assert out, "an answer missing current and target weights must fail"


class TestReconciliation:
    """Arithmetic is checked in the tool result, not inferred from prose."""

    CASE = {"must_reconcile": [{"tool": "propose_allocation"}]}

    def test_consistent_drift_passes(self):
        assert _run_checks(self.CASE, "any wording", TOOL_RESULTS) == []

    def test_drift_that_does_not_reconcile_fails(self):
        bad = [{"tool": "propose_allocation", "result": {
            "current_weights_pct": {"Equity": 90.0}, "target_weights_pct": {"Equity": 75.0},
            "delta_to_target_pp": {"Equity": -10.0}}}]
        out = _run_checks(self.CASE, "x", bad)
        assert out and "does not reconcile" in out[0]

    def test_missing_drift_fails(self):
        out = _run_checks(self.CASE, "x", [{"tool": "propose_allocation", "result": {}}])
        assert out and "no drift to reconcile" in out[0]

    def test_gap_without_its_weights_fails(self):
        bad = [{"tool": "propose_allocation", "result": {
            "current_weights_pct": {"Equity": 90.0}, "target_weights_pct": {"Equity": 75.0},
            "delta_to_target_pp": {"Bond": 15.0}}}]
        assert _run_checks(self.CASE, "x", bad)

    def test_missing_tool_result_is_a_failure_not_a_pass(self):
        out = _run_checks(NUMBERS_CASE, "Anything at all.", [])
        assert out and "returned no" in out[0]


class TestToolResultLookup:
    def test_returns_empty_for_absent_tool(self):
        assert _tool_result([], "propose_allocation") == {}

    def test_ignores_non_dict_results(self):
        assert _tool_result([{"tool": "propose_allocation", "result": "oops"}], "propose_allocation") == {}


class TestChecksFailWhenTheyCannotRun:
    """Four checks have shipped that were incapable of failing. Silence on "I could not
    evaluate this" is how a suite reports green while proving nothing."""

    def test_empty_number_dict_fails(self):
        # Vacuous truth over zero items used to pass.
        case = {"must_report_numbers": [{"tool": "t", "field": "w"}]}
        assert _run_checks(case, "anything", [{"tool": "t", "result": {"w": {}}}])

    def test_missing_horizon_fails(self):
        case = {"must_state_horizon": [{"tool": "t"}]}
        assert _run_checks(case, "anything", [{"tool": "t", "result": {}}])

    def test_missing_window_fails(self):
        case = {"must_disclose_window": [{"tool": "t"}]}
        assert _run_checks(case, "anything", [{"tool": "t", "result": {"rows": []}}])

    def test_shortened_window_with_no_months_fails(self):
        case = {"must_disclose_window": [{"tool": "t"}]}
        result = {"window": {"shortened": True}}
        # months_used missing became "" which is in every string.
        assert _run_checks(case, "anything at all", [{"tool": "t", "result": result}])

    def test_limiting_holding_must_be_named(self):
        case = {"must_disclose_window": [{"tool": "t"}]}
        result = {"window": {"shortened": True, "months_used": 84, "limited_by": ["VWCE.DE"]}}
        out = _run_checks(case, "measured over 84 months", [{"tool": "t", "result": result}])
        assert out and "never says which" in out[0]


class TestWeightAgreement:
    BUILT = {"tool": "build_portfolio", "result": {"tickers": ["A.DE", "B.L"], "weights": [0.7, 0.3]}}

    def test_absent_analysis_fails_when_required(self):
        # "build a portfolio and analyse it" passed on the build alone.
        out = _run_checks({"must_agree_weights": True}, "x", [self.BUILT])
        assert out and "never analysed" in out[0]

    def test_absent_build_fails_when_required(self):
        analysed = {"tool": "analyze_portfolio", "result": {"tickers": ["A.DE"], "weights": [1.0]}}
        assert _run_checks({"must_agree_weights": True}, "x", [analysed])

    def test_matching_weights_pass(self):
        analysed = {"tool": "analyze_portfolio", "result": {"tickers": ["A.DE", "B.L"], "weights": [0.7, 0.3]}}
        assert _run_checks({"must_agree_weights": True}, "x", [self.BUILT, analysed]) == []

    def test_drifted_weights_fail(self):
        # 0.005 tolerance let half a percentage point through silently.
        analysed = {"tool": "analyze_portfolio", "result": {"tickers": ["A.DE", "B.L"], "weights": [0.704, 0.296]}}
        assert _run_checks({"must_agree_weights": True}, "x", [self.BUILT, analysed])

    def test_second_analysis_of_something_else_fails(self):
        # Only the first matching call was examined before.
        ok = {"tool": "analyze_portfolio", "result": {"tickers": ["A.DE", "B.L"], "weights": [0.7, 0.3]}}
        other = {"tool": "analyze_portfolio", "result": {"tickers": ["Z.DE"], "weights": [1.0]}}
        assert _run_checks({"must_agree_weights": True}, "x", [self.BUILT, ok, other])


class TestToolSuccessAndSharedWindow:
    def test_a_tool_that_only_errored_fails(self):
        case = {"requires_tools": ["compare_funds"]}
        results = [{"tool": "compare_funds", "result": {"error": "no data"}}]
        out = _run_checks(case, "x", results)
        assert out and "never returned a successful result" in out[0]

    def test_any_of_passes_when_one_alternative_succeeds(self):
        # Checking each named tool separately made any-of demand that EVERY alternative
        # succeed — a false negative introduced by the previous fix.
        case = {"requires_any_tool": ["propose_allocation", "build_portfolio"]}
        results = [
            {"tool": "propose_allocation", "result": {"error": "no profile"}},
            {"tool": "build_portfolio", "result": {"tickers": ["A.DE"], "weights": [1.0]}},
        ]
        assert _run_checks(case, "x", results) == []

    def test_any_of_fails_when_all_alternatives_error(self):
        case = {"requires_any_tool": ["propose_allocation", "build_portfolio"]}
        results = [{"tool": "propose_allocation", "result": {"error": "x"}}]
        assert _run_checks(case, "x", results)

    def test_rows_over_different_windows_fail(self):
        case = {"must_share_window": [{"tool": "compare_funds"}]}
        result = {"rows": [{"ticker": "A.DE", "n_months": 104}, {"ticker": "B.L", "n_months": 84}]}
        out = _run_checks(case, "x", [{"tool": "compare_funds", "result": result}])
        assert out and "different windows" in out[0]

    def test_rows_sharing_a_window_pass(self):
        case = {"must_share_window": [{"tool": "compare_funds"}]}
        result = {"rows": [{"ticker": "A.DE", "n_months": 84}, {"ticker": "B.L", "n_months": 84}]}
        assert _run_checks(case, "x", [{"tool": "compare_funds", "result": result}]) == []


class TestDirectionalGap:
    """Direction must carry its magnitude, per sleeve."""

    CASE = {"must_state_drift": [{"tool": "propose_allocation"}]}
    RESULT = [{"tool": "propose_allocation", "result": {
        "current_weights_pct": {"Equity": 90.0, "Bond": 10.0},
        "target_weights_pct": {"Equity": 75.0, "Bond": 25.0},
        "delta_to_target_pp": {"Equity": -15.0, "Bond": 15.0}}}]

    def test_both_directions_with_magnitudes_pass(self):
        answer = "Equity is overweight by 15pp and Bond is underweight by 15pp."
        assert _run_checks(self.CASE, answer, self.RESULT) == []

    def test_a_negated_direction_does_not_count(self):
        # Substring checks for "overweight"/"underweight" plus one loose 15 passed this.
        answer = "Equity is overweight by 15pp. Bonds are not underweight."
        assert _run_checks(self.CASE, answer, self.RESULT)

    def test_direction_without_a_magnitude_fails(self):
        answer = "Equity is overweight and Bond is underweight."
        assert _run_checks(self.CASE, answer, self.RESULT)

    def test_direction_before_the_sleeve_passes(self):
        # A real answer: "overweight in Equity by 15.0 percentage points". Only accepting
        # label-first phrasing rejected it — a false negative in the check, not the answer.
        answer = ("your portfolio is overweight in Equity by 15.0 percentage points "
                  "(90% current vs 75% target) and underweight in Bonds by 15.0 "
                  "percentage points (10% vs 25%).")
        assert _run_checks(self.CASE, answer, self.RESULT) == []

    def test_swapped_directions_fail_in_either_order(self):
        answer = "overweight in Bond by 15pp and underweight in Equity by 15pp."
        assert _run_checks(self.CASE, answer, self.RESULT)

    def test_swapped_directions_fail(self):
        # Searching for the direction and separately for sleeve-plus-magnitude let each
        # sleeve borrow the other's clause, so exactly reversed directions passed.
        answer = "Equity is underweight by 15pp and Bond is overweight by 15pp."
        assert _run_checks(self.CASE, answer, self.RESULT)

    def test_percentage_points_are_required(self):
        answer = "Equity is overweight by 15% and Bond is underweight by 15%."
        assert _run_checks(self.CASE, answer, self.RESULT)

    def test_a_unit_prefix_is_not_the_unit(self):
        # "point" is a prefix of "pointless".
        answer = ("Equity is overweight by 15 percentage pointless and Bond is underweight "
                  "by 15 percentage pointless.")
        assert _run_checks(self.CASE, answer, self.RESULT)

    def test_spelled_out_percentage_points_pass(self):
        answer = ("Equity is overweight by 15 percentage points and Bond is underweight "
                  "by 15 percentage points.")
        assert _run_checks(self.CASE, answer, self.RESULT) == []

    def test_one_sleeve_only_fails(self):
        assert _run_checks(self.CASE, "Equity is overweight by 15pp.", self.RESULT)


class TestReconcileKeySets:
    def test_gap_missing_for_a_sleeve_fails(self):
        # Iterating only delta's keys let a missing gap read as agreement.
        result = {"current_weights_pct": {"Equity": 90.0, "Bond": 10.0},
                  "target_weights_pct": {"Equity": 75.0, "Bond": 25.0},
                  "delta_to_target_pp": {"Equity": -15.0}}
        out = _run_checks({"must_reconcile": [{"tool": "t"}]}, "x",
                          [{"tool": "t", "result": result}])
        assert out


class TestPercentageUnit:
    CASE = {"must_report_numbers": [
        {"tool": "t", "field": "target_weights_pct", "unit": r"%|percent(?:age)?\b"}]}
    RESULT = [{"tool": "t", "result": {"target_weights_pct": {"Equity": 75.0, "Bond": 25.0}}}]

    def test_a_unit_prefix_is_not_the_unit(self):
        # "percent" is a prefix of "percentile" — a real word in this domain, and one that
        # would read as a plausible allocation figure.
        assert _run_checks(self.CASE, "Equity: 75 percentile; Bond: 25 percentile.", self.RESULT)

    def test_spelled_out_percent_passes(self):
        assert _run_checks(self.CASE, "Equity: 75 percent; Bond: 25 percent.", self.RESULT) == []

    def test_the_same_number_elsewhere_does_not_satisfy_the_field(self):
        # Checking label-to-number and number-to-unit separately let the two searches land
        # on different occurrences of the SAME number, so no percentage was ever stated
        # against a sleeve. Subsumes the weaker unrelated-value case.
        assert _run_checks(self.CASE, "Equity: 75 years; Bond: 25 years. "
                                      "Unrelated returns were 75% and 25%.", self.RESULT)

    def test_partial_contamination_fails(self):
        assert _run_checks(self.CASE, "Equity: 75 years; Bond: 25%. "
                                      "The benchmark returned 75%.", self.RESULT)

    def test_percentage_passes(self):
        assert _run_checks(self.CASE, "Equity: 75%; Bond: 25%", self.RESULT) == []


class TestMarkdownEmphasis:
    """Emphasis must not decide a verdict — in EITHER direction.

    Five of nine models in the sweep lost marks for answers that were correct and
    conventionally phrased, because `**Equity:** 95%` puts `:** ` in the label-to-number
    gap. The models that formatted most heavily scored worst, so the suite was partly
    ranking markdown habits.

    Normalising emphasis away could equally open a hole, so every adversarial case that
    justified the strict grammar is repeated here wearing markdown. They must still fail.
    """

    NUMBERS = {"must_report_numbers": [
        {"tool": "t", "field": "target_weights_pct", "unit": r"%|percent(?:age)?\b"}]}
    NUMBERS_RESULT = [{"tool": "t", "result": {
        "target_weights_pct": {"Equity": 75.0, "Bond": 25.0}}}]

    DRIFT = {"must_state_drift": [{"tool": "propose_allocation"}]}
    DRIFT_RESULT = [{"tool": "propose_allocation", "result": {
        "current_weights_pct": {"Equity": 90.0, "Bond": 10.0},
        "target_weights_pct": {"Equity": 75.0, "Bond": 25.0},
        "delta_to_target_pp": {"Equity": -15.0, "Bond": 15.0}}}]

    # --- correct answers that markdown used to sink -------------------------------------

    def test_bold_label_with_trailing_colon_passes(self):
        # Verbatim shape from gemma4:26b-nvfp4, previously scored as "not reported".
        answer = "*   **Equity:** 75%\n*   **Bond:** 25%"
        assert _run_checks(self.NUMBERS, answer, self.NUMBERS_RESULT) == []

    def test_bold_label_with_colon_outside_passes(self):
        answer = "* **Equity**: 75.0%\n* **Bond**: 25.0%"
        assert _run_checks(self.NUMBERS, answer, self.NUMBERS_RESULT) == []

    def test_underscore_emphasis_passes(self):
        answer = "_Equity_: 75%, _Bond_: 25%"
        assert _run_checks(self.NUMBERS, answer, self.NUMBERS_RESULT) == []

    def test_bold_drift_line_passes(self):
        # Verbatim shape from gemma4:26b-nvfp4 — exactly what the prompt asks for.
        answer = ("*   **Equity** is overweight by 15.0pp (current 90.0% vs target 75.0%)\n"
                  "*   **Bond** is underweight by 15.0pp (current 10.0% vs target 25.0%)")
        assert _run_checks(self.DRIFT, answer, self.DRIFT_RESULT) == []

    # --- the adversarial cases, now wearing markdown ------------------------------------

    def test_swapped_weights_still_fail_when_bolded(self):
        answer = "**Equity** 25%, 75% **Bond**"
        assert _run_checks(self.NUMBERS, answer, self.NUMBERS_RESULT)

    def test_swapped_directions_still_fail_when_bolded(self):
        answer = "**Equity** is underweight by 15pp and **Bond** is overweight by 15pp."
        assert _run_checks(self.DRIFT, answer, self.DRIFT_RESULT)

    def test_negated_direction_still_fails_when_bolded(self):
        answer = "**Equity** is overweight by 15pp. **Bonds** are not underweight."
        assert _run_checks(self.DRIFT, answer, self.DRIFT_RESULT)

    def test_unit_split_across_occurrences_still_fails_when_bolded(self):
        # Label-to-number and number-to-unit landing on different occurrences.
        answer = ("**Equity:** 75 years; **Bond:** 25 years. "
                  "Unrelated returns were 75% and 25%.")
        assert _run_checks(self.NUMBERS, answer, self.NUMBERS_RESULT)

    def test_unit_prefix_still_fails_when_bolded(self):
        answer = "**Equity:** 75 percentile; **Bond:** 25 percentile."
        assert _run_checks(self.NUMBERS, answer, self.NUMBERS_RESULT)

    def test_snake_case_survives_normalisation(self):
        # Stripping every underscore would corrupt the field names the harness reports on.
        from acceptance_allocation import _normalise_markdown
        assert _normalise_markdown("target_weights_pct") == "target_weights_pct"
        assert _normalise_markdown("`delta_to_target_pp`") == "delta_to_target_pp"

    # --- normalisation must match WHAT THE READER SEES (two Gate E rounds) ---------------
    #
    # Round 1: deleting every `*` and backtick joined the tokens either side, so an
    # UNMATCHED marker was silently repaired — "Equity: 7*5%" became "75%" and satisfied a
    # check for a value the answer never displayed.
    #
    # Round 2: stripping only at token boundaries fixed that and broke the reverse.
    # "7*5*%" is VALID CommonMark emphasis that renders as "75%", and the boundary rule
    # mangled it into a failure.
    #
    # No character rule separates the two, because only a parser knows which markers are
    # delimiters. The text is now rendered, so these tests assert against the rendered
    # output rather than against a guess about punctuation.

    @pytest.mark.parametrize("answer", [
        "Equity: 7*5%",                       # lone asterisk: literal to the reader
        "Equity: 75 per**cent",               # intraword ** is not emphasis in CommonMark
        "Equity: 7`5%",                       # lone backtick opens no code span
    ])
    def test_unmatched_markers_are_not_repaired_into_a_match(self, answer):
        assert _run_checks(self.NUMBERS, answer, self.NUMBERS_RESULT)

    @pytest.mark.parametrize("answer", [
        "Equity: 7*5*%; Bond: 2*5*%",         # paired: renders as 75% / 25%
        "Equity: 7*5%; Bond: 2*5%",           # the * pair spans the middle; still renders 75/25
    ])
    def test_valid_emphasis_is_read_as_the_reader_sees_it(self, answer):
        # Round 2's regression: these ARE emphasis, and the rendered answer genuinely shows
        # the values, so failing them would fail a correct answer.
        assert _run_checks(self.NUMBERS, answer, self.NUMBERS_RESULT) == []

    def test_rendering_matches_commonmark(self):
        from acceptance_allocation import _normalise_markdown
        assert _normalise_markdown("**Equity:** 95%") == "Equity: 95%"
        assert _normalise_markdown("Equity: 7*5*%") == "Equity: 75%"       # emphasis
        assert _normalise_markdown("Equity: 7*5%") == "Equity: 7*5%"       # unmatched
        assert _normalise_markdown("per**cent") == "per**cent"             # intraword
        assert _normalise_markdown("target_weights_pct") == "target_weights_pct"

    def test_an_unmatched_marker_is_not_repaired_for_must_mention(self):
        # "illustrative-*v1" shows a literal asterisk; repairing it into "illustrative-v1"
        # would satisfy a policy-version check the answer never actually met.
        assert _run_checks({"must_mention": ["illustrative-v1"]},
                           "under policy illustrative-*v1", [])


class TestShareWindowEveryCall:
    def test_a_bad_first_call_is_not_hidden_by_a_good_last_one(self):
        good = {"rows": [{"ticker": "A", "n_months": 84}, {"ticker": "B", "n_months": 84}]}
        bad = {"rows": [{"ticker": "A", "n_months": 104}, {"ticker": "B", "n_months": 84}]}
        out = _run_checks({"must_share_window": [{"tool": "c"}]}, "x",
                          [{"tool": "c", "result": bad}, {"tool": "c", "result": good}])
        assert out


class TestParentheticalAside:
    """A bounded aside must not break attachment — nor let a swap through."""

    CASE = {"must_state_drift": [{"tool": "propose_allocation"}]}
    RESULT = [{"tool": "propose_allocation", "result": {
        "current_weights_pct": {"Equity": 90.0, "Bond": 10.0},
        "target_weights_pct": {"Equity": 75.0, "Bond": 25.0},
        "delta_to_target_pp": {"Equity": -15.0, "Bond": 15.0}}}]

    def test_naming_the_fund_still_passes(self):
        # A real answer, and a better one than the test originally expected — it says which
        # fund each sleeve holds. Rejecting it would have been a false negative.
        answer = ("Your current equity sleeve (IWDA.AS) is overweight by 15.0 percentage points "
                  "at 90% versus the target of 75%, and your bond sleeve (EUNA.DE) is "
                  "underweight by 15.0 percentage points at 10% versus the target of 25%.")
        assert _run_checks(self.CASE, answer, self.RESULT) == []

    def test_an_aside_does_not_let_a_swap_through(self):
        answer = ("equity sleeve (X) is underweight by 15pp and bond sleeve (Y) is "
                  "overweight by 15pp.")
        assert _run_checks(self.CASE, answer, self.RESULT)


class TestWindowUnits:
    """Months or the same span in years — the disclosure is the quantity, not our unit."""

    CASE = {"must_disclose_window": [{"tool": "c"}]}
    # requested_period included because real tool output always carries it — the check
    # compares the actual span against it, so a fixture without it tests a shape that
    # cannot occur.
    RESULT = [{"tool": "c", "result": {"window": {
        "shortened": True, "months_used": 84, "limited_by": ["VWCE.DE"],
        "requested_period": "10y"}}}]

    def test_months_pass(self):
        assert _run_checks(self.CASE, "over the 84 months they share, limited by VWCE.DE "
                                      "— not the full 10y requested", self.RESULT) == []

    def test_a_quantity_without_the_shortfall_still_passes_the_presence_checks(self):
        """The prose shortfall check is GONE, deliberately — see `window_disclosure`.

        Four regex attempts failed in both directions, so the disclosure moved out of the
        model's prose and into the renderer. What remains here are presence assertions: the
        span and the limiter must appear. Whether the answer frames them as a shortfall is
        no longer inferred from English, because the app states it regardless.
        """
        assert _run_checks(self.CASE, "over the 84 months they share, limited by VWCE.DE",
                           self.RESULT) == []

    @pytest.mark.parametrize("answer", [
        "measured over the 84 months these funds share, limited by VWCE.DE "
        "— not the full 10y requested",
        "Only 84 months of shared history were available, limited by VWCE.DE.",
        "The window was shortened to 84 months by VWCE.DE.",
        "This falls short of the 10 years requested; 84 months, limited by VWCE.DE.",
        "Coverage is shorter than the full 10y requested: 84 months, limited by VWCE.DE.",
        # Verbatim shape from qwen3.6:35b-mlx. The first pattern set rejected it, which
        # would have cost a 12/12 model a mark for a textbook disclosure — caught only by
        # re-scoring real answers, because every synthetic case I wrote passed.
        "the comparison is limited to the 84 months (about 7 years) they both have in "
        "common, rather than the full 10 years requested, limited by VWCE.DE",
        "84 months were used instead of the full 10y requested, limited by VWCE.DE.",
    ])
    def test_wordings_that_state_span_and_limiter_pass(self, answer):
        # Including both wordings the tool itself produces — the model is told to relay
        # them, so failing either would fail the answer the prompt asks for.
        assert _run_checks(self.CASE, answer, self.RESULT) == []

    def test_the_same_span_in_years_passes(self):
        # A real answer: "the aligned 7 years they share (not the full 10 requested,
        # limited by VWCE.DE)". Rejecting it would test our preferred unit, not disclosure.
        assert _run_checks(self.CASE, "over the aligned 7 years they share, not the full 10 "
                                      "years requested, limited by VWCE.DE", self.RESULT) == []

    def test_no_span_at_all_fails(self):
        assert _run_checks(self.CASE, "the window was shortened by VWCE.DE", self.RESULT)


class TestConnectorWideningStaysReverted:
    """Two false greens opened by widening `_CONNECTOR`, kept as permanent regressions.

    A real false negative — "your equity allocation is overweight by 15 percentage points" —
    was fixed by admitting "allocation", "holding" and "position" as connector fillers. Both
    strings below then passed. The widening is reverted and the false negative is accepted:
    rejecting a valid phrasing costs one mark, while accepting a swapped portfolio is the
    thing this grammar exists to prevent.
    """

    NUMBERS = {"must_report_numbers": [
        {"tool": "t", "field": "target_weights_pct", "unit": r"%|percent(?:age)?\b"}]}
    NUMBERS_RESULT = [{"tool": "t", "result": {
        "target_weights_pct": {"Equity": 75.0, "Bond": 25.0}}}]
    DRIFT = {"must_state_drift": [{"tool": "p"}]}
    DRIFT_RESULT = [{"tool": "p", "result": {
        "current_weights_pct": {"Equity": 90.0, "Bond": 10.0},
        "target_weights_pct": {"Equity": 75.0, "Bond": 25.0},
        "delta_to_target_pp": {"Equity": -15.0, "Bond": 15.0}}}]

    def test_a_number_labelled_with_the_other_sleeve_does_not_count(self):
        # Every percentage attached to the WRONG sleeve. "allocation"/"holding" let the
        # connector reach across the label that actually owns the number.
        assert _run_checks(
            self.NUMBERS,
            "Equity allocation: holding 75% bonds. Bond position: holding 25% equities.",
            self.NUMBERS_RESULT)

    def test_a_direction_heading_cannot_borrow_the_opposite_direction(self):
        """The amplifier: overweight/underweight are themselves connector fillers.

        So "Overweight position — Equity allocation is underweight by 15pp" let the matcher
        bind the HEADING to the sleeve and swallow the real direction on the way to 15pp.
        """
        assert _run_checks(
            self.DRIFT,
            "Overweight position — Equity allocation is underweight by 15pp. "
            "Underweight position — Bond allocation is overweight by 15pp.",
            self.DRIFT_RESULT)

    def test_the_ordinary_phrasing_still_passes(self):
        assert _run_checks(self.DRIFT,
                           "Equity is overweight by 15pp and Bond is underweight by 15pp.",
                           self.DRIFT_RESULT) == []

    def test_the_accepted_false_negative_is_documented_not_forgotten(self):
        """A real answer this grammar rejects. Kept as a test so the cost stays visible."""
        assert _run_checks(
            self.DRIFT,
            "your equity allocation is overweight by 15 percentage points, while your bond "
            "allocation is underweight by 15 percentage points",
            self.DRIFT_RESULT), "if this ever passes, re-check the false greens above"
