"""Disclosure as typed facts.

`window_disclosure()`'s own tests (in `test_allocation.py`) still guard the *sentence* and
are deliberately untouched by the refactor that introduced this layer. What follows guards
the *facts* underneath it — the part a second frontend consumes, where a string cannot say
why a number is missing.

The load-bearing property is unchanged and restated here at the fact level: a shortened
window must always produce something to render. Failing OPEN — showing nothing — is the one
outcome this exists to prevent.
"""

import pytest

from src.disclosure import ShortenedWindow, render_window, window_disclosure, window_facts


class TestWindowFactsRecognisesShortening:
    def test_reads_every_field(self):
        facts = window_facts({"window": {
            "shortened": True,
            "requested_period": "10y",
            "months_used": 89,
            "months_expected": 120,
            "limited_by": ["VGEA.DE"],
            "note": "89 months, not the full 10y",
        }})
        assert facts == ShortenedWindow(
            requested_period="10y", months_used=89, months_expected=120,
            limited_by=("VGEA.DE",), note="89 months, not the full 10y",
        )

    @pytest.mark.parametrize("result", [
        None, {}, "not a dict", 42,
        {"window": None},
        {"window": "not a dict"},
        {"window": {}},                       # no `shortened` key
        {"window": {"shortened": False}},
        {"window": {"shortened": 0}},
    ])
    def test_returns_none_when_there_is_nothing_to_disclose(self, result):
        """Absence of the object IS the 'nothing to disclose' case.

        No caller should have to interpret a falsy field — that is how the four failed prose
        checks kept reintroducing the same defect.
        """
        assert window_facts(result) is None


class TestUntypedDictIsParsedDefensively:
    """The producing dict is untyped, so every field must survive junk without raising."""

    @pytest.mark.parametrize("value", [True, False, "89", 89.5, None, [], {}])
    def test_months_used_accepts_only_real_ints(self, value):
        """`True` is an int in Python. A boolean is not a month count."""
        facts = window_facts({"window": {"shortened": True, "months_used": value}})
        assert facts is not None
        assert facts.months_used is None

    def test_months_used_keeps_a_real_int(self):
        facts = window_facts({"window": {"shortened": True, "months_used": 89}})
        assert facts.months_used == 89

    @pytest.mark.parametrize("value,expected", [
        ("VGEA.DE", ("VGEA.DE",)),                       # compare_funds passes a string
        (["VGEA.DE", "EUNK.DE"], ("VGEA.DE", "EUNK.DE")),  # analyze_portfolio passes a list
        (["VGEA.DE", "", "  "], ("VGEA.DE",)),
        (["VGEA.DE", 42, None], ("VGEA.DE",)),
        ("", ()), (None, ()), (42, ()), ({}, ()),
    ])
    def test_limited_by_normalises_both_shapes(self, value, expected):
        """One tool sets a string here and two set a list. Both are real, so both parse."""
        facts = window_facts({"window": {"shortened": True, "limited_by": value}})
        assert facts.limited_by == expected

    @pytest.mark.parametrize("value", [42, {"a": 1}, ["x"], True, 0.5, "", "   "])
    def test_an_unusable_note_becomes_none_rather_than_raising(self, value):
        facts = window_facts({"window": {"shortened": True, "note": value}})
        assert facts.note is None


class TestRenderNeverFallsOpen:
    def test_uses_the_tools_own_sentence_verbatim(self):
        note = "89 months of history, not the full 10y requested"
        assert render_window(ShortenedWindow(note=note)) == note

    def test_a_bare_shortened_window_still_says_something(self):
        out = render_window(ShortenedWindow())
        assert out.strip()
        assert "shortened" in out

    def test_the_fallback_carries_what_is_known(self):
        out = render_window(ShortenedWindow(months_used=84, requested_period="10y"))
        assert "84 months" in out and "10y" in out

    def test_the_fallback_admits_the_sentence_is_missing(self):
        """A fluent guess would hide that something is wrong upstream.

        The reader should learn two things: the window was short, AND the tool stopped
        composing its sentence. A polished fallback reports only the first.
        """
        assert "missing" in render_window(ShortenedWindow(months_used=84))


class TestCompositionMatchesTheOldFunction:
    """`window_disclosure` is now `render_window(window_facts(...))` and nothing else."""

    @pytest.mark.parametrize("result", [
        {"window": {"shortened": True, "note": "84 months of 120"}},
        {"window": {"shortened": True, "months_used": 84, "requested_period": "10y"}},
        {"window": {"shortened": True}},
        {"window": {"shortened": True, "note": 42}},
        {"window": {"shortened": False, "note": "x"}},
        {"window": {}},
        {},
    ])
    def test_round_trip(self, result):
        facts = window_facts(result)
        expected = None if facts is None else render_window(facts)
        assert window_disclosure(result) == expected
