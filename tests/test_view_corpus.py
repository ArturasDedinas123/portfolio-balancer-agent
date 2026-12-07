"""The view-model against real harvested turns.

`tests/test_view.py` uses constructed inputs to pin specific behaviours. This file runs the
same builder over artifacts **harvested from actual acceptance runs** (see
`scripts/harvest_view_fixtures.py`), because a hand-written fixture encodes the author's
belief about an untyped dict while the corpus records what the tools really emitted.

The corpus is the input, and Python builds the view — the same files are intended to feed the
web test suite later, so both frontends are checked against one recorded reality rather than
two hand-maintained ideas of it.

**Known limit, stated rather than papered over:** a corpus proves the present, not the future.
A tool that has never run cannot appear here. That gap is covered by the terminal fallback in
`app.py` and `build_card`, not by this file.
"""

import json
import pathlib

import pytest

from scripts.harvest_view_fixtures import load_cases, select, turn_shape
from src.disclosure import render_window, window_facts
from src.view import build_view, to_json

FIXTURES = sorted((pathlib.Path(__file__).parent / "fixtures" / "artifacts").glob("*.json"))


def _load(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


ARTIFACTS = [(p.name, _load(p)) for p in FIXTURES]


class TestTheCorpusIsWorthTesting:
    """A vacuous pass is the failure mode here — an empty corpus makes everything below green."""

    def test_the_corpus_exists(self):
        assert len(ARTIFACTS) >= 5, "harvest the corpus: uv run python scripts/harvest_view_fixtures.py"

    def test_it_covers_every_tool_that_renders_a_card(self):
        tools = {tr.get("tool") for _, a in ARTIFACTS for tr in a["tool_results"]}
        assert {"get_fund_metrics", "compare_funds", "analyze_portfolio",
                "propose_allocation", "build_portfolio"} <= tools

    def test_it_contains_shortened_windows(self):
        shortened = [
            tr for _, a in ARTIFACTS for tr in a["tool_results"]
            if window_facts(tr.get("result")) is not None
        ]
        assert len(shortened) >= 3, "without these the disclosure test below proves nothing"

    def test_it_is_not_stale(self):
        """A committed corpus is evidence only while it still matches its source.

        Re-derives the selection from `results/` and `.runs/` and compares turn shapes. The
        earlier corpus had already drifted — harvested from 881 cases while the sources held
        886 — and nothing would have said so. Regenerate with
        `uv run python scripts/harvest_view_fixtures.py`.
        """
        expected = {turn_shape(c) for c in select(load_cases())}
        actual = {turn_shape(a) for _, a in ARTIFACTS}
        missing = expected - actual
        assert not missing, (
            f"{len(missing)} turn shape(s) present in the source runs but not in the committed "
            "corpus — re-run scripts/harvest_view_fixtures.py"
        )
        # Both directions. Checking only for missing shapes accepts an obsolete fixture whose
        # source run has been deleted — evidence for a shape the tools no longer produce.
        obsolete = actual - expected
        assert not obsolete, (
            f"{len(obsolete)} committed fixture(s) no longer match any recorded run — "
            "re-run scripts/harvest_view_fixtures.py"
        )

    def test_the_sources_gap_is_declared_not_discovered(self):
        """Measured limitation: no recorded case carries both `tool_results` and source
        artifacts, and the ones recording sources store filenames rather than
        `{source, snippet}` dicts. So `dedupe_sources` is covered by hand-written tests only,
        and this corpus must not be cited as evidence for it."""
        assert not any(a["sources"] for _, a in ARTIFACTS), (
            "a fixture now carries sources — the gap has closed, so update this test and "
            "start citing the corpus for the sources path"
        )


@pytest.mark.parametrize("name,artifacts", ARTIFACTS, ids=[n for n, _ in ARTIFACTS])
class TestEveryHarvestedTurn:
    def test_each_shortened_result_carries_its_own_sentence(self, name, artifacts):
        """The derived property, over real data. **No tool name appears in this test.**

        The AST test it supersedes iterates a hardcoded tuple of three tool names, so it
        guarded the branches that existed rather than the ones that should.
        """
        view = build_view(artifacts)
        assert len(view.cards) == len(artifacts["tool_results"]), "every result needs a card"
        for card, tr in zip(view.cards, artifacts["tool_results"]):
            facts = window_facts(tr.get("result"))
            expected = None if facts is None else render_window(facts)
            assert card.disclosure == expected, (
                f"{name}: {tr.get('tool')} card must carry its own window's sentence"
            )

    def test_it_serialises_strictly(self, name, artifacts):
        """`allow_nan=False` is the whole point: default `json.dumps` accepts NaN and emits a
        bare `NaN` token, which is invalid JSON and throws in a browser."""
        json.dumps(to_json(build_view(artifacts)), allow_nan=False)

    def test_provenance_renders_at_most_once(self, name, artifacts):
        """A turn calling both allocation tools carries the same ~250-word essay twice."""
        view = build_view(artifacts)
        assert sum(1 for c in view.cards if c.detail) <= 1

    def test_no_card_is_silently_empty(self, name, artifacts):
        """A card with neither body nor disclosure is the silent-render defect returning.

        The first version of this asserted only `card.title`, which a titled empty card
        passes — the assertion did not test the thing its own docstring described.
        """
        for card in build_view(artifacts).cards:
            assert card.title, f"{name}: {card.tool} produced an untitled card"
            assert card.body or card.disclosure or card.footnote, (
                f"{name}: {card.tool} produced a card with nothing in it"
            )

    def test_every_numeric_leaf_that_is_absent_says_why(self, name, artifacts):
        """The contract is `{value, reason}`, not a bare glyph. A cell with no value and no
        reason is a number that vanished without explanation."""
        for card in build_view(artifacts).cards:
            for block in card.body:
                cells = []
                if getattr(block, "kind", "") == "table":
                    cells = [c for row in block.rows for c in row]
                elif getattr(block, "kind", "") == "donut":
                    cells = list(block.values)
                elif getattr(block, "kind", "") == "matrix":
                    cells = [c for row in block.values for c in row]
                for cell in cells:
                    if cell.value is None and cell.display not in ("—", ""):
                        assert cell.reason, f"{name}: '{cell.display}' with no reason"
                    if cell.value is not None:
                        # **The other direction, which was never checked.** `display` is a
                        # permanent field on the wire — a generated TypeScript client consumes
                        # it — so the plan required it tested to agree with `value` + `reason`,
                        # and only the missing-value half had a test. A cell whose `display`
                        # disagreed with its own `value` would put one number on screen and a
                        # different one in the chart drawn beside it, which is precisely the
                        # "app contradicts itself" defect class (BUG-5, BUG-13).
                        assert cell.reason is None, (
                            f"{name}: '{cell.display}' has both a value and a reason"
                        )
                        if isinstance(cell.value, (int, float)) and not isinstance(
                            cell.value, bool
                        ):
                            assert _agrees(cell.display, cell.value), (
                                f"{name}: displays '{cell.display}' for value "
                                f"{cell.value!r}, which no formatter in src/view.py produces "
                                f"(expected one of: "
                                f"{', '.join(repr(f(cell.value)) for _, f in FORMATTERS)})"
                            )


#: The complete set of numeric formatters in `src/view.py`. A cell's `display` must be
#: EXACTLY what one of these produces for that cell's `value`.
#:
#: The first version of this check parsed the number back out of `display` and compared with a
#: tolerance derived from the decimals shown. That was unsound, and reviewably so: it accepted
#: `0.5` displayed as `"51.00%"`, because two decimal places gave a tolerance of 0.015 in
#: underlying units — a whole percentage point of error, in a gate whose entire claim is that
#: the number on screen equals the number in the chart beside it.
#:
#: It could not simply be tightened, because the ambiguity is real in the data: `pct_cell(0.5)`
#: and `pct_suffix_cell(50.0)` both render `"50.00%"`, so `display` alone does not say which
#: scaling was used, and any tolerance-based check must accept both. Exact reproduction removes
#: the guessing — every one of the 140 numeric cells in the corpus matches exactly one of these.
#:
#: ⚠️ **What this does and does not establish.** It proves membership in the formatter set: the
#: displayed number is exactly what *some* formatter in `src/view.py` produces for that value,
#: which rules out an arbitrary wrong number, a drifted precision, and a scaling error like
#: `0.5 → "51.00%"`. It does **not** prove the *right* formatter was chosen — `0.5` rendered as
#: `"0.50%"` passes, because that is a valid `pct_suffix_cell` rendering, even though a
#: fractional-percentage cell should read `"50.00%"`.
#:
#: Closing that would mean `Cell` recording which formatter produced it, and `Cell` is on the
#: wire — a generated TypeScript client consumes it — so adding a field is a schema change, not
#: a test change. Deliberately not taken days before a review. The gap is stated here rather
#: than papered over, because a test whose name promises more than it delivers is the single
#: most common defect in this repo's history.
FORMATTERS = (
    ("pct_cell", lambda v: f"{v:.2%}"),
    ("num_cell", lambda v: f"{v:.2f}"),
    ("pct_suffix_cell", lambda v: f"{v:.2f}%"),
)


def _agrees(display: str, value: float | int) -> bool:
    """Is `display` exactly what some formatter in `src/view.py` produces for `value`?"""
    return any(fmt(value) == display for _, fmt in FORMATTERS)


VIEW_GOLDENS = sorted((pathlib.Path(__file__).parent / "fixtures" / "views").glob("*.json"))


class TestTheViewGoldensAreShared:
    """`tests/fixtures/views/` is the handshake between the two test suites.

    Python builds these; pytest asserts `build_view` still produces them, and the web suite
    renders them. Neither side owns a second view-builder, which is what stops the frontends
    drifting — a TypeScript builder would recreate exactly the divergence this port removes.
    """

    def test_a_golden_exists_for_every_artifact(self):
        assert {p.name for p in VIEW_GOLDENS} == {p.name for p in FIXTURES}, (
            "regenerate: uv run python scripts/harvest_view_fixtures.py"
        )

    @pytest.mark.parametrize("path", VIEW_GOLDENS, ids=[p.name for p in VIEW_GOLDENS])
    def test_build_view_still_produces_the_committed_golden(self, path):
        """The diff on this file IS the disclosure changelog.

        A change here is not automatically wrong — but it must be seen and explained, which
        is the whole point of committing generated output rather than regenerating it in CI.
        """
        artifacts = _load(path.parent.parent / "artifacts" / path.name)
        # Compared through JSON, not against the in-memory dict. The view uses tuples for
        # immutability and JSON has only arrays, so a direct comparison reports a difference
        # that does not exist on the wire — and the wire form is what both frontends receive
        # and what this golden is.
        built = json.loads(json.dumps(to_json(build_view(artifacts)), allow_nan=False))
        assert built == json.loads(path.read_text(encoding="utf-8"))

    def test_the_goldens_carry_disclosures_to_render(self):
        """Guards the web suite from a vacuous pass: if no golden disclosed anything, its
        per-card assertions would all be trivially true."""
        disclosing = [
            card for path in VIEW_GOLDENS
            for card in json.loads(path.read_text(encoding="utf-8"))["cards"]
            if card["disclosure"]
        ]
        assert len(disclosing) >= 3
