"""The turn view-model: what a frontend must show, as data rather than as widget calls.

**Why this exists.** `app.py` decides what to render inside an `if/elif` chain on the tool
name. That chain has no terminal `else`, so an unrecognised tool renders *nothing at all* —
no card, no numbers, no disclosure, silently — and the AST test guarding it iterates a
hardcoded tuple of three tool names, so it guards the branches that exist rather than the
ones that should. A second frontend cannot be guarded by AST inspection at all.

So the decisions move here, and the structural fix comes with them: **`disclosure` is
computed once for every card, from the result, before any tool-specific branching.** Whether
a reader is told the window fell short no longer depends on remembering to call the renderer
inside the right branch. `Card` has no default for it, so a card cannot be constructed
without confronting the question.

**What this module is not.** It is a backend-for-frontend adapter over untyped tool dicts,
not a type system for the tools. That distinction is worth keeping honest: the guarantee is
that parsing fails closed and unknown shapes stay visible, not that producers are constrained.

**Numbers carry a reason, not just a glyph.** `"n/a"` and `"—"` are disclosures in this app —
`—` means *that fund* failed while the others did not. A frontend given only the glyph cannot
say why, so every numeric leaf carries `value`, `reason` and a `display` string computed here
so two frontends cannot format differently.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from src.disclosure import window_disclosure
from src.tools import provenance_index

#: Wire-format version. Bumped when a block shape changes in a way a client would notice.
SCHEMA_VERSION = "1"


# --- numbers ---------------------------------------------------------------
@dataclass(frozen=True)
class Cell:
    """One number as displayed, plus why it is missing when it is.

    `display` is what both frontends print, computed once here. `value` is for charts,
    sorting and export and is never displayed. `reason` is populated only when `value` is
    None, and is the part a glyph cannot carry.
    """

    display: str
    value: float | int | str | None = None
    reason: str | None = None


#: Why a number is absent. `undefined_*` means the arithmetic has no answer, which is a
#: different statement from "we could not fetch it" and reads differently to a user.
#:
#: `UNDEFINED` is the honest default. An earlier version defaulted every non-finite value to
#: `undefined_zero_volatility`, which is simply false for a NaN TER, weight or drawdown — the
#: specific reasons are only defensible where the arithmetic is actually known, so they are
#: passed explicitly at those two call sites and nowhere else.
MISSING = "not_available"
UNDEFINED = "undefined"
UNDEFINED_VOLATILITY = "undefined_zero_volatility"
UNDEFINED_VARIANCE = "undefined_zero_variance"
MALFORMED = "malformed_result"


def _finite(x: Any) -> float | None:
    """A float that can cross a JSON boundary, or None.

    NaN and infinity are not JSON. `json.dumps` emits a bare `NaN` token by default — invalid
    JSON that throws in a browser — and raises under `allow_nan=False`. Both failure modes are
    reachable here: a zero-volatility holding produces a NaN Sharpe *and* an all-NaN
    correlation matrix, so this must be applied to matrix cells and not only to scalars.
    """
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x) if math.isfinite(x) else None


def pct_cell(x: Any, *, undefined: str = UNDEFINED) -> Cell:
    """A percentage. Non-finite input is undefined arithmetic, not a missing fetch."""
    v = _finite(x)
    if v is None:
        reason = MISSING if x is None else undefined
        return Cell(display="n/a", value=None, reason=reason)
    return Cell(display=f"{v:.2%}", value=v)


def num_cell(x: Any, *, undefined: str = UNDEFINED) -> Cell:
    v = _finite(x)
    if v is None:
        reason = MISSING if x is None else undefined
        return Cell(display="n/a", value=None, reason=reason)
    return Cell(display=f"{v:.2f}", value=v)


def _clean_text(x: Any) -> str | None:
    """A string that can cross a JSON boundary, or None.

    `policy_version` and `assumptions` are copied straight out of an untyped result and were
    previously passed through unexamined — so a producer emitting a float NaN there would
    raise under `allow_nan=False`, defeating the strict-serialisation guarantee through a
    field nobody thinks of as numeric. Current producers emit strings; this is the boundary
    hardening that stops Phase 2 turning that into a 500.
    """
    if x is None:
        return None
    if isinstance(x, str):
        return x or None
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return str(x)


def text_cell(x: Any) -> Cell:
    return Cell(display="—" if x is None else str(x), value=None if x is None else str(x))


def pct_suffix_cell(x: Any) -> Cell:
    """A number already expressed in percent, e.g. a weight of 21.25 meaning 21.25%.

    Distinct from `pct_cell`, which multiplies a fraction by 100. Mixing them silently
    produced weights of 2125% during development.
    """
    v = _finite(x)
    if v is None:
        # A TER or a holding weight is never "undefined because volatility is zero". Naming
        # the wrong cause is worse than naming none.
        return Cell(display="—" if x is None else "n/a", value=None,
                    reason=MISSING if x is None else UNDEFINED)
    return Cell(display=f"{v:.2f}%", value=v)


def _weight_cells(labels: Any, values: Any) -> tuple[tuple[str, ...], tuple[Cell, ...], tuple[Alert, ...]]:
    """Chart labels and weights, keeping every holding — including ones that cannot be drawn.

    **An earlier version silently dropped non-finite pairs and used `zip`, which also
    truncates unequal sequences.** That recreated this project's defining failure mode —
    silent omission — inside the boundary built to prevent it, and it made the donut and the
    correlation matrix disagree about which holdings the portfolio contained: a two-holding
    result with one bad weight produced a one-slice donut beside a matrix still labelled with
    both.

    So nothing is dropped. A weight that cannot be drawn stays in the list as a `Cell`
    carrying its reason, and a length mismatch raises an alert instead of being truncated
    away. A frontend draws the finite slices and can say what it left out; it can no longer
    quietly show a different portfolio from the one that was analysed.
    """
    labels = tuple(str(x) for x in (labels or ()))
    raw = tuple(values or ())
    alerts: list[Alert] = []
    if len(labels) != len(raw):
        alerts.append(Alert(
            f"⚠️ This portfolio result is malformed: {len(labels)} holdings but "
            f"{len(raw)} weights. The chart below is incomplete — treat it as unverified."
        ))
    cells = tuple(pct_cell(v, undefined=MALFORMED) for v in raw[:len(labels)])
    # Pad rather than truncate: a missing weight is a fact about that holding, and dropping
    # the holding to make the lists match is what hid the problem before.
    if len(cells) < len(labels):
        cells += tuple(Cell(display="n/a", value=None, reason=MALFORMED)
                       for _ in range(len(labels) - len(cells)))
    undrawable = [labels[i] for i, c in enumerate(cells) if c.value is None]
    if undrawable and not alerts:
        alerts.append(Alert(
            f"⚠️ No usable weight for {', '.join(undrawable)}, so the allocation chart is "
            "incomplete. The portfolio metrics still cover every holding."
        ))
    return labels, cells, tuple(alerts)


# --- blocks ----------------------------------------------------------------
@dataclass(frozen=True)
class Caption:
    text: str
    kind: str = "caption"


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    kind: str = "table"


@dataclass(frozen=True)
class Donut:
    """Slice labels and weights.

    `values` are `Cell`s rather than bare floats so a weight that cannot be drawn still
    travels with its reason. A frontend draws the finite slices; it must not silently show a
    portfolio with fewer holdings than the one that was analysed.
    """

    title: str
    labels: tuple[str, ...]
    values: tuple[Cell, ...]
    kind: str = "donut"


@dataclass(frozen=True)
class Matrix:
    """A correlation matrix with the encoding properties whose loss changes the reading.

    `BUGS.md` LIMIT-2 records that the model saw an averaged correlation of 0.62 while four
    near-duplicate funds correlated at ~0.95 — *"the UI heatmap shows what the model could
    not"*. A frontend that picked its own colour domain would let 0.95 look like 0.62, so the
    fixed domain, the diverging midpoint and the per-cell labels travel with the data.
    """

    title: str
    labels: tuple[str, ...]
    values: tuple[tuple[Cell, ...], ...]
    scale_min: float = -1.0
    scale_max: float = 1.0
    scale_mid: float = 0.0
    diverging: bool = True
    cell_labels: bool = True
    decimals: int = 2
    kind: str = "matrix"


Block = Caption | Table | Donut | Matrix


@dataclass(frozen=True)
class Alert:
    text: str
    severity: str = "warning"


@dataclass(frozen=True)
class Detail:
    """Reasoning behind a fold. The headline stays outside it — a paragraph nobody finishes
    reading is not disclosure, however complete it is."""

    title: str
    text: str


@dataclass(frozen=True)
class Card:
    """One tool result as shown to a reader.

    **No field has a default.** `disclosure` in particular must be passed explicitly at every
    construction site: the repo runs no type checker, so a `TypedDict` would let a missing key
    through, while a dataclass raises at construction. That does not by itself prove the
    disclosure is the *right* one — the binding between a shortened window and this card's
    sentence is asserted by the tests, and by the fact that `_card` computes it before it
    branches.
    """

    tool: str
    title: str
    policy_version: str | None
    disclosure: str | None
    body: tuple[Block, ...]
    footnote: str | None
    detail: Detail | None


@dataclass(frozen=True)
class Source:
    source: str
    snippet: str


@dataclass(frozen=True)
class TurnView:
    """Everything one assistant turn renders, in the order it must render.

    Order is contract, not styling: the ungrounded-ticker alert comes first because a reader
    who is about to see an invented fund needs to know before they read anything else.
    """

    alerts: tuple[Alert, ...] = ()
    cards: tuple[Card, ...] = ()
    cost: str | None = None
    sources: tuple[Source, ...] = ()
    schema_version: str = field(default=SCHEMA_VERSION)


# --- shared decisions, previously inline in app.py -------------------------
#: Metric rows, and the reason each gives when its value is not finite. Only Sharpe has a
#: defensible specific reason — it is the one divided by volatility. Claiming
#: "undefined because volatility is zero" for a NaN return or drawdown would be a guess
#: dressed as an explanation, which is worse than saying "undefined".
_METRIC_ROWS = (
    ("Annualised return", "annualized_return", pct_cell, UNDEFINED),
    ("Annualised volatility", "annualized_volatility", pct_cell, UNDEFINED),
    ("Sharpe ratio", "sharpe_ratio", num_cell, UNDEFINED_VOLATILITY),
    ("Max drawdown", "max_drawdown", pct_cell, UNDEFINED),
)


def card_label(tool: str) -> str:
    """`build_portfolio` shows chosen holdings; `propose_allocation` shows sleeve targets.

    Labelling both "Target allocation" made a turn that called both read as one card rendered
    twice — a real defect, fixed in commit 5bf706f.
    """
    return "🧺 Built portfolio" if tool == "build_portfolio" else "🎯 Target allocation"


def turn_cost_line(usage: dict | None, elapsed_s: float | None = None) -> str | None:
    """Token usage and elapsed time for the whole turn.

    A tool-calling turn is several round trips and each resends the context, so the visible
    answer is a fraction of what the turn cost. Deliberately NOT priced: a per-model rate table
    goes stale the moment the model changes, and counts that are true beat a currency figure
    that quietly is not.
    """
    seconds = _finite(elapsed_s)
    timing = f"{seconds:.1f} s elapsed" if seconds is not None else None
    if not usage or "total_tokens" not in usage:
        return timing
    calls = usage.get("model_calls") or 1
    tokens = (
        f"🧮 {usage['total_tokens']:,} tokens this turn "
        f"({usage['input_tokens']:,} in · {usage['output_tokens']:,} out) "
        f"across {calls} model call{'s' if calls != 1 else ''}"
    )
    return f"{tokens} · {timing}" if timing else tokens


def ungrounded_alert(tickers: list[str] | None) -> Alert | None:
    """Named, never silently stripped — editing the answer would hide the defect this surfaces."""
    if not tickers:
        return None
    names = ", ".join(f"**{t}**" for t in tickers)
    return Alert(
        f"⚠️ This answer mentions {names}, which the assistant did not take from its fund "
        "catalog, from a tool result, or from your question. Treat these as unverified — "
        "check them independently before acting on them."
    )


def dedupe_sources(sources: list[dict] | None) -> tuple[Source, ...]:
    """Same file and same opening 60 characters means the same passage, shown once."""
    seen: set[tuple[str, str]] = set()
    out: list[Source] = []
    for s in sources or []:
        if not isinstance(s, dict):
            continue
        src, snip = str(s.get("source", "")), str(s.get("snippet", ""))
        sig = (src, snip[:60])
        if sig in seen:
            continue
        seen.add(sig)
        out.append(Source(source=src, snippet=snip.strip()))
    return tuple(out)


# --- cards -----------------------------------------------------------------
def _metrics_table(result: dict) -> Table:
    # Labels go through `text_cell` so every Cell carries either a value or a reason.
    # A bare `Cell(display=...)` had neither, which made a label indistinguishable from a
    # number that had vanished unexplained.
    rows = [
        (text_cell(label), fn(result.get(key), undefined=why))
        for label, key, fn, why in _METRIC_ROWS
    ]
    months = result.get("n_months")
    rows.append((text_cell("Months"), text_cell(months)))
    return Table(columns=("Metric", "Value"), rows=tuple(rows))


def _allocation_body(result: dict) -> tuple[Block, ...]:
    body: list[Block] = []
    if result.get("profile_used"):
        body.append(Caption(f"**{str(result['profile_used']).capitalize()}.**"))
    holdings = result.get("holdings")
    if holdings:
        rows = tuple(
            (
                text_cell(h.get("ticker")),
                text_cell(h.get("sleeve")),
                pct_suffix_cell(h.get("weight_pct")),
                pct_suffix_cell(h.get("ter_pct")),
            )
            for h in holdings
        )
        body.append(Table(columns=("Fund", "Sleeve", "Weight", "TER"), rows=rows))
        body.append(Caption(f"Total: {result.get('total_weight_pct')}%"))
    elif result.get("target_weights_pct"):
        targets = result["target_weights_pct"]
        labels, values, _ = _weight_cells(tuple(targets), tuple(targets.values()))
        body.append(Donut(title="Target sleeves", labels=labels, values=values))
        for sleeve, funds in (result.get("candidate_funds") or {}).items():
            listed = " · ".join(f"{f['ticker']} (TER {f['ter_pct']}%)" for f in funds)
            body.append(Caption(f"**{sleeve} candidates:** {listed}"))
    if result.get("drift_summary"):
        drift = " · ".join(f"{k}: {v}" for k, v in result["drift_summary"].items())
        body.append(Caption(f"**Drift:** {drift}"))
    return tuple(body)


def _compare_body(result: dict) -> tuple[tuple[Block, ...], tuple[Alert, ...]]:
    rows: list[tuple[Cell, ...]] = []
    errors: list[Alert] = []
    for row in result.get("rows") or []:
        ticker = row.get("ticker", "?")
        if "error" in row:
            # An em-dash in a table is not an error message. The row says which fund is
            # missing; the alert says why, because only one of those is actionable.
            blank = Cell(display="—", value=None, reason="fund_error")
            rows.append((text_cell(ticker), blank, blank, blank, blank, blank))
            errors.append(Alert(f"**{ticker}** — {row['error']}"))
        else:
            rows.append((
                text_cell(ticker),
                pct_cell(row.get("annualized_return")),
                pct_cell(row.get("annualized_volatility")),
                num_cell(row.get("sharpe_ratio")),
                pct_cell(row.get("max_drawdown")),
                text_cell(row.get("n_months")),
            ))
    table = Table(
        columns=("Ticker", "Ann. return", "Ann. vol", "Sharpe", "Max DD", "Months"),
        rows=tuple(rows),
    )
    return (table,), tuple(errors)


def _portfolio_body(result: dict) -> tuple[tuple[Block, ...], tuple[Alert, ...]]:
    tickers, weights, alerts = _weight_cells(result.get("tickers"), result.get("weights"))
    # Every matrix cell, not just the scalar metrics: two constant-price holdings produce a
    # NaN Sharpe *and* an all-NaN correlation matrix, and the matrix is the larger surface.
    rows = tuple(result.get("correlation") or ())
    matrix = tuple(
        tuple(num_cell(c, undefined=UNDEFINED_VARIANCE) for c in row) for row in rows
    )
    # The donut and the matrix must describe the same portfolio. They disagreed once, when
    # one filtered its labels and the other did not, and a reader had no way to tell.
    square = len(matrix) == len(tickers) and all(len(r) == len(tickers) for r in matrix)
    alert_list = list(alerts)
    # `if matrix and not square` was the earlier guard, and it let the emptiest case through:
    # a portfolio with holdings but NO matrix at all produced no heatmap and no explanation,
    # which is the silent omission this function exists to prevent. A 1x1 wrong matrix
    # alerted; a 0x0 one did not.
    if tickers and not square:
        shape = f"{len(matrix)}x{max((len(r) for r in matrix), default=0)}"
        alert_list.append(Alert(
            f"⚠️ The correlation matrix is {shape} but this portfolio has {len(tickers)} "
            "holdings, so it is not shown. The metrics below are unaffected."
        ))
        matrix = ()
    blocks: list[Block] = [Donut(title="Allocation", labels=tickers, values=weights)]
    if matrix:
        blocks.append(Matrix(title="Correlation", labels=tickers, values=matrix))
    blocks.append(_metrics_table(result))
    return tuple(blocks), tuple(alert_list)


def _fallback_body(result: dict) -> tuple[Block, ...]:
    """An unrecognised result shown as key/value rows.

    Earlier this listed only the key *names*, which said "shown unformatted" while showing
    nothing of substance. A reader who cannot see the values cannot check the numbers, and
    checking the numbers is the entire point of rendering the result rather than trusting the
    model's prose about it.
    """
    rows = tuple(
        (text_cell(str(k)), text_cell(_clean_text(v)))
        for k, v in sorted(result.items(), key=lambda kv: str(kv[0]))
        if k not in ("assumptions", "assumptions_detail", "window")
    )
    return (
        Caption("This result has no display format yet, so every field is shown as text."),
        Table(columns=("Field", "Value"), rows=rows),
    )


def build_card(tr: dict, *, show_provenance: bool) -> tuple[Card, tuple[Alert, ...]]:
    """One tool result as a card, plus any alerts it raises.

    `disclosure` is resolved once, here, and injected by `_finish` — no branch computes it and
    no branch passes it. That is stronger than the previous shape, where every branch supplied
    `disclosure=disclosure` by hand and could have passed `None` instead, but it is still a
    property of *this function* rather than of the type: `Card` requires the argument, not the
    right argument. A new tool added outside `_finish` could still get it wrong.
    """
    tool = str(tr.get("tool", "unknown"))
    result = tr.get("result")
    disclosure = window_disclosure(result) if isinstance(result, dict) else None
    policy = _clean_text(result.get("policy_version")) if isinstance(result, dict) else None
    footnote = _clean_text(result.get("assumptions")) if isinstance(result, dict) else None

    def _finish(title: str, body: tuple[Block, ...], *, with_policy: bool = True) -> Card:
        """The single construction site. Disclosure is injected, never passed in."""
        detail = None
        if show_provenance and isinstance(result, dict):
            text = _clean_text(result.get("assumptions_detail"))
            if text:
                detail = Detail("How these numbers were chosen", text)
        return Card(
            tool=tool,
            title=title,
            policy_version=policy if with_policy else None,
            disclosure=disclosure,
            body=body,
            footnote=footnote,
            detail=detail,
        )

    if not isinstance(result, dict) or "error" in result:
        message = result.get("error", "no result") if isinstance(result, dict) else str(result)
        return _finish(f"⚠️ {tool}", (Caption(str(message)),), with_policy=False), ()

    if tool in ("propose_allocation", "build_portfolio"):
        return _finish(card_label(tool), _allocation_body(result)), ()

    if tool == "get_fund_metrics":
        title = f"📈 {result.get('ticker', '?')} · {result.get('period', '')}"
        return _finish(title, (_metrics_table(result),)), ()

    if tool == "compare_funds":
        body, errors = _compare_body(result)
        return _finish(f"📊 Comparison · {result.get('period', '')}", body), errors

    if tool == "analyze_portfolio":
        body, alerts = _portfolio_body(result)
        return _finish("🧪 Portfolio (historical)", body), alerts

    return _finish(f"⚠️ Unrendered result · `{tool}`", _fallback_body(result)), ()


def build_view(artifacts: dict | None) -> TurnView:
    """Everything one assistant turn renders, in the order it must render.

    Silent tools (profile read/write, catalog listing) produce no card by design; retrieval
    surfaces as `sources` rather than a card.
    """
    if not artifacts:
        return TurnView()

    alerts: list[Alert] = []
    grounding = ungrounded_alert(artifacts.get("ungrounded_tickers"))
    if grounding:
        alerts.append(grounding)

    tool_results = [tr for tr in (artifacts.get("tool_results") or []) if isinstance(tr, dict)]
    provenance_at = provenance_index(tool_results)
    cards: list[Card] = []
    for i, tr in enumerate(tool_results):
        card, card_alerts = build_card(tr, show_provenance=(i == provenance_at))
        cards.append(card)
        alerts.extend(card_alerts)

    return TurnView(
        alerts=tuple(alerts),
        cards=tuple(cards),
        cost=turn_cost_line(artifacts.get("usage"), artifacts.get("elapsed_s")),
        sources=dedupe_sources(artifacts.get("sources")),
    )


def to_json(view: TurnView) -> dict:
    """Plain JSON-compatible data for the wire.

    Every numeric leaf has already been through `_finite`, so the result is expected to
    satisfy `json.dumps(..., allow_nan=False)`. That is asserted in the tests rather than
    here — the point of the strict flag is that it fails loudly in CI, not that it is caught
    and smoothed over at runtime.
    """
    return asdict(view)
