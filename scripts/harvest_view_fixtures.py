"""Harvest real turn artifacts into a fixture corpus for the view-model tests.

**Why harvest rather than hand-write.** A hand-written fixture encodes the author's belief
about an untyped dict. The acceptance artifacts in `results/` and `.runs/` record what the
tools actually emitted, including shapes nobody would think to invent — an errored comparison
row beside good ones, a window shortened by two different holdings, an allocation turn that
called two tools.

Deduplicated by *shape*, not by content, so the corpus stays small enough to read in a diff
while still covering every distinct rendering path the corpus contains.

    uv run python scripts/harvest_view_fixtures.py

Rerun after adding acceptance runs; the output is committed so the tests are hermetic and the
web test suite can consume exactly the same files.
"""

from __future__ import annotations

import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Run directly (`uv run python scripts/...`) the project root is not on the path, and this
# script imports `src.view` to build the goldens.
sys.path.insert(0, str(ROOT))
OUT = ROOT / "tests" / "fixtures" / "artifacts"
VIEWS = ROOT / "tests" / "fixtures" / "views"
SOURCES = [ROOT / "results", ROOT / ".runs" / "acceptance"]


def _finite(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def result_shape(tr: dict) -> tuple:
    """What makes two tool results *different to render*.

    Deliberately detailed. An earlier version keyed only on tool name and a few booleans, so a
    well-formed 2x2 portfolio and a malformed one with a NaN weight and a 1x1 matrix collapsed
    to the same signature — the corpus could not have covered the malformed case even in
    principle. Every dimension below changes what a frontend draws or whether it can draw it.
    """
    result = tr.get("result")
    if not isinstance(result, dict):
        return (tr.get("tool"), "non-dict")
    window = result.get("window") or {}
    rows = [r for r in (result.get("rows") or []) if isinstance(r, dict)]
    tickers = result.get("tickers") or []
    weights = result.get("weights") or []
    corr = result.get("correlation") or []
    holdings = result.get("holdings") or []
    return (
        tr.get("tool"),
        "error" in result,
        bool(window.get("shortened")),
        len(rows),
        sum(1 for r in rows if "error" in r),
        len(tickers),
        len(weights),
        all(_finite(w) for w in weights),
        (len(corr), max((len(r) for r in corr), default=0)),
        all(_finite(c) for row in corr for c in row),
        len(holdings),
        bool(result.get("target_weights_pct")),
        len(result.get("candidate_funds") or {}),
        bool(result.get("drift_summary")),
        bool(result.get("assumptions")),
        bool(result.get("assumptions_detail")),
        _finite(result.get("policy_version")),
    )


def turn_shape(case: dict) -> tuple:
    """What makes two *turns* different, not just two results.

    Tool ORDER matters — a turn calling `propose_allocation` then `build_portfolio` renders
    differently from the reverse, because provenance goes to the longest essay. The
    turn-level fields matter too: an earlier corpus had nine artifacts all with empty
    `sources` and `ungrounded_tickers`, so it could not exercise either path.
    """
    tool_results = [tr for tr in (case.get("tool_results") or []) if isinstance(tr, dict)]
    return (
        tuple(result_shape(tr) for tr in tool_results),  # ordered, not sorted
        bool(case.get("sources")),
        bool(case.get("unknown_tickers")),
        bool(case.get("usage")),
    )


def load_cases() -> list[dict]:
    """Every recorded case across both corpora. Shared with the staleness test."""
    cases: list[dict] = []
    for folder in SOURCES:
        for path in sorted(folder.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            for case in data.get("cases") or []:
                if isinstance(case, dict):
                    cases.append(case)
    return cases


def select(cases: list[dict]) -> list[dict]:
    """One artifact per distinct turn shape, in first-seen order. Pure, so the test can
    re-derive exactly what a fresh harvest would produce and compare."""
    seen: set[tuple] = set()
    kept: list[dict] = []
    for case in cases:
        tool_results = [tr for tr in (case.get("tool_results") or []) if isinstance(tr, dict)]
        if not tool_results:
            continue
        signature = turn_shape(case)
        if signature in seen:
            continue
        seen.add(signature)
        kept.append({
            "_id": case.get("id", "case"),
            "tool_results": tool_results,
            # Only real {source, snippet} dicts. The acceptance harness records `sources` as
            # a list of FILENAMES, which is a different shape from the artifact the UI
            # consumes — carrying those through would put strings in a fixture and imply a
            # coverage this corpus does not have. See `sources_gap()`.
            "sources": [s for s in (case.get("sources") or []) if isinstance(s, dict)],
            "ungrounded_tickers": case.get("unknown_tickers") or [],
            "usage": case.get("usage"),
        })
    return kept


def sources_gap(cases: list[dict]) -> str:
    """What this corpus cannot cover, stated rather than implied.

    Measured, not assumed: no recorded case carries both `tool_results` and source artifacts,
    and the two cases that do record sources store filenames rather than `{source, snippet}`
    dicts. So the sources path is reachable only from hand-written tests, and saying so is
    better than a corpus that silently proves less than it appears to.
    """
    with_sources = sum(1 for c in cases if c.get("sources"))
    dict_sources = sum(
        1 for c in cases if any(isinstance(s, dict) for s in (c.get("sources") or []))
    )
    both = sum(1 for c in cases if c.get("sources") and c.get("tool_results"))
    return (
        f"cases with sources={with_sources}, of which artifact-shaped={dict_sources}; "
        f"cases with BOTH sources and tool_results={both}"
    )


def _normalise_cases() -> list[dict]:
    """Weight combinations to pin, chosen where the two implementations are most likely to differ.

    **Two premises were wrong before this version.** The first list was hand-picked and every
    case happened to round unambiguously, so it proved agreement only where agreeing was easy
    and stayed green through a live divergence (BUG-22). The replacement searched a *step-5
    grid*, on the stated grounds that the input's `step` produced it — but this same phase
    established that `step` enforces nothing (BUG-23), and Streamlit's serializer validates
    finiteness and bounds rather than step alignment. So the grid was not the input space
    either, and 63/97 diverged straight through it.

    Cases are therefore selected by the PROPERTY that makes them dangerous, over arbitrary
    integer weights:

    * **Exact ties** — `x == odd / 2**(d+1)`. These are the only real half-even cases, and the
      two languages break them in opposite directions by default.
    * **Manufactured ties** — where `x * 10**d` lands on a half-integer that the exact value
      does not have. These are the cases that defeat any tie test done by scaling, 63/97
      among them, and no epsilon fixes them.

    A deterministic ordinary sample goes in alongside so the fixture still shows the common path.
    """
    from src.basket import normalise

    cases: list[dict] = []
    seen: set[tuple] = set()

    def add(weights: dict[str, float]) -> None:
        key = tuple(sorted(weights.items()))
        if key in seen:
            return
        seen.add(key)
        order = list(weights)
        cases.append({"weights": weights, "order": order,
                      "expected": normalise(weights, order)})

    def exact_tie(x: float, d: int = 4) -> bool:
        """`x` is genuinely half-way at `d` decimals. Scaling by a power of two is exact."""
        scaled = x * 2 ** (d + 1)
        return scaled == int(scaled) and int(scaled) % 2 == 1

    def scaled_tie(x: float, d: int = 4) -> bool:
        """What a tie test performed by MULTIPLYING would conclude. Not the same question."""
        scaled = x * 10 ** d
        return abs(scaled - math.floor(scaled) - 0.5) < 1e-9

    for w in ({"A": 50.0, "B": 50.0}, {"A": 33.3, "B": 33.3, "C": 33.3},
              {"A": 100.0}, {"A": 0.0, "B": 0.0}, {"A": 70.0, "B": 30.0},
              {"A": 14.3, "B": 14.3, "C": 14.3, "D": 14.3, "E": 14.3, "F": 14.3, "G": 14.3},
              {"A": 25.0, "B": 25.0, "C": 25.0, "D": 25.0}, {"A": 12.5, "B": 87.5},
              {"A": 65.0, "B": 95.0}, {"A": 1.0, "B": 31.0}, {"A": 63.0, "B": 97.0}):
        add(w)

    # Two holdings, arbitrary integer weights — not a step grid, because nothing enforces one.
    real, fake, ordinary = 0, 0, 0
    for a in range(0, 101):
        for b in range(0, 101):
            total = a + b
            if not total:
                continue
            fractions = [a / total, b / total]
            if any(exact_tie(x) for x in fractions) and real < 10:
                add({"A": float(a), "B": float(b)})
                real += 1
            elif any(scaled_tie(x) != exact_tie(x) for x in fractions) and fake < 12:
                # The 63/97 class: a tie only an implementation that scales would believe in.
                add({"A": float(a), "B": float(b)})
                fake += 1
            elif (a * 101 + b) % 997 == 0 and ordinary < 8:
                add({"A": float(a), "B": float(b)})
                ordinary += 1

    # Three holdings, same two properties. The earlier three-holding search found no tie at all.
    triples = 0
    for a in range(1, 101, 3):
        for b in range(a, 101, 7):
            for c in range(b, 101, 11):
                if triples >= 10:
                    break
                total = a + b + c
                fractions = [a / total, b / total, c / total]
                if any(exact_tie(x) or scaled_tie(x) != exact_tie(x) for x in fractions):
                    before = len(cases)
                    add({"A": float(a), "B": float(b), "C": float(c)})
                    triples += len(cases) - before
    return cases


def build_basket_fixture() -> dict:
    """The values the TypeScript suite asserts against.

    A pure function, not inline in `main`, so a test can re-derive it and compare against the
    committed file. Without that the fixture is a generated artifact with no freshness gate:
    change `src/basket.py` or `src/ui_prompts.py`, forget to regenerate, and the web tests
    keep passing against yesterday's answers — the same hole `schema.ts` had.
    """
    from src.basket import (
        WEIGHT_MAX, WEIGHT_MIN, WEIGHT_STEP, equal_weights, fund_size_display,
        total_display,
    )
    from src.tools import _MAX_HOLDINGS as MAX_HOLDINGS, _VALID_PERIODS as VALID_PERIODS
    from src.ui_prompts import analyze, compare, look_up_metrics

    return {
        "equal_weights": {str(n): equal_weights(n) for n in range(0, 11)},
        "normalise": _normalise_cases(),
        # Hardcoded in TypeScript too; pinned so they cannot drift apart. SORTED because
        # `_VALID_PERIODS` is a set, and an unsorted set would reorder between interpreter runs
        # and make the freshness gate fail at random — a flaky gate gets disabled, not fixed.
        "periods": sorted(VALID_PERIODS),
        "max_basket": MAX_HOLDINGS,
        "weight_range": {"min": WEIGHT_MIN, "max": WEIGHT_MAX, "step": WEIGHT_STEP},
        # Ties included deliberately: 12.5 is reachable and the two frontends disagreed on it.
        # 1250 is the tie neither frontend reaches today and both could tomorrow.
        "fund_size_display": {str(v): fund_size_display(v) for v in
                              (None, 0, 250, 999, 1000, 1250, 1350, 20000, 90000)},
        "total_display": {str(t): total_display(t) for t in
                          (0.0, 12.5, 13.5, 37.5, 99.5, 100.0, 100.5, 0.4, 0.5, 1.5, 2.5)},
        "prompts": {
            "look_up_metrics": look_up_metrics("VGEA.DE", "10y"),
            "compare": compare(["VGEA.DE", "EUNK.DE"], "10y"),
            "compare_single": compare(["VGEA.DE"], "5y"),
            "analyze": analyze(["VGEA.DE", "EUNK.DE"], [0.5, 0.5], "10y"),
            "analyze_three": analyze(["A.DE", "B.DE", "C.DE"], [0.3333, 0.3333, 0.3333], "5y"),
        },
    }


def main() -> int:
    cases = load_cases()
    if not cases:
        print("no acceptance artifacts found — nothing harvested", file=sys.stderr)
        return 1
    kept = select(cases)

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    for i, art in enumerate(kept):
        name = f"{i:02d}_{art.pop('_id')}".replace("/", "-")[:60]
        (OUT / f"{name}.json").write_text(
            json.dumps(art, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )

    # --- goldens: the BUILT views, for both test suites to consume -------------------------
    # Python builds them; pytest asserts `build_view` still produces them, and the web suite
    # renders them. That is what makes the two frontends checked against one recorded reality
    # rather than two hand-maintained ideas of it — a TypeScript view-builder would recreate
    # exactly the drift this port exists to remove.
    from src.view import build_view, to_json

    VIEWS.mkdir(parents=True, exist_ok=True)
    for old in VIEWS.glob("*.json"):
        old.unlink()
    for path in sorted(OUT.glob("*.json")):
        artifacts = json.loads(path.read_text(encoding="utf-8"))
        (VIEWS / path.name).write_text(
            json.dumps(to_json(build_view(artifacts)), indent=2, ensure_ascii=False,
                       allow_nan=False) + "\n",
            encoding="utf-8",
        )

    # --- basket arithmetic: a parity fixture, not a second implementation ------------------
    # The sidebar needs `equal_weights` and `normalise` client-side for live weight inputs, so
    # the arithmetic genuinely exists twice. What must NOT exist twice is the ANSWER: Python
    # emits the expected values here and the TypeScript suite asserts against them, so a
    # rounding difference fails a test instead of quietly making the weights a user SEES
    # disagree with the weights actually analysed.
    basket = build_basket_fixture()
    (ROOT / "tests" / "fixtures" / "basket.json").write_text(
        json.dumps(basket, indent=2) + "\n", encoding="utf-8")

    tools = sorted({tr.get("tool") for a in kept for tr in a["tool_results"]})
    shortened = sum(
        1 for a in kept for tr in a["tool_results"]
        if isinstance(tr.get("result"), dict) and (tr["result"].get("window") or {}).get("shortened")
    )
    print(f"harvested {len(kept)} artifacts from {len(cases)} cases -> {OUT.relative_to(ROOT)}")
    print(f"  tools covered      : {', '.join(t for t in tools if t)}")
    print(f"  shortened windows  : {shortened}")
    print(f"  basket parity      : {len(basket['normalise'])} normalise cases")
    print(f"  view goldens       : {len(list(VIEWS.glob(chr(42)+chr(46)+"json")))} -> {VIEWS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
