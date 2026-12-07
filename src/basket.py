"""Compare-basket weight arithmetic, as pure functions.

Extracted from `app.py` so two frontends round identically. If React re-implemented this it
would eventually round differently, and the weights a user *sees* would disagree with the
weights actually analysed — a discrepancy nobody would notice until the numbers were wrong.

**A pre-existing rounding gap is preserved deliberately.** `equal_weights(3)` gives 33.3 each,
totalling 99.9, which `normalise` then scales to 0.3333 — i.e. 33.33%. So the displayed weight
and the analysed weight differ in the second decimal for baskets that do not divide evenly.
That is current Streamlit behaviour and this extraction does not change it; parity means both
frontends showing the same thing, and fixing it is a separate decision with its own visible
effect on a graded UI.
"""

from __future__ import annotations


#: The range a holding's weight may take, in percent. **One home for this decision.** The
#: bounds were written twice — Streamlit's `number_input` and React's clamp — and the two
#: enforced them differently, because `min`/`max` on an HTML number input do not enforce
#: anything (BUG-23). Both frontends now read these, and `basket.json` carries them so the
#: TypeScript is asserted against these values rather than a copy of them.
WEIGHT_MIN = 0.0
WEIGHT_MAX = 100.0
WEIGHT_STEP = 5.0


def clamp_weight(value: float) -> float:
    """A typed weight, forced into the range the tool accepts.

    Streamlit's `number_input` already clamps, so this exists to give the bound a name and a
    single definition rather than to change Streamlit's behaviour.
    """
    if value != value:  # NaN, which no comparison would catch
        return WEIGHT_MIN
    return min(WEIGHT_MAX, max(WEIGHT_MIN, value))


def equal_weights(n: int) -> float:
    """The percentage each of `n` holdings gets in an even split.

    Rounded to one decimal for a legible input field. Returns 0.0 for an empty basket rather
    than raising, because the UI calls this while the basket is being emptied.
    """
    return round(100.0 / n, 1) if n else 0.0


def total_display(total: float) -> str:
    """The basket total as both frontends print it.

    Trivial-looking, and it is here because the trivial-looking version was wrong. Each
    frontend formatted the caption itself — Python `f"{t:.0f}"`, TypeScript `toFixed(0)` — and
    those disagree on a tie: a 12.5% total reads **12%** in Streamlit and **13%** in React,
    from an identical basket. Exactly BUG-22 again, one layer up, because rounding was treated
    as arithmetic and formatting was treated as presentation.
    """
    return f"{round(total)}"


def fund_size_display(size: float | int | None) -> str | None:
    """A fund's size as both frontends print it, or None when there is nothing to show.

    Here for the same reason as `total_display`: it was written twice — Python `f"{s:.1f}"`,
    TypeScript `toFixed(1)` — and those disagree on a tie. No fund in today's catalog reaches
    one, but 1250m would read **€1.2bn** in Streamlit and **€1.3bn** in React, and the catalog
    is regenerated from real data rather than fixed.
    """
    if not isinstance(size, (int, float)) or isinstance(size, bool) or size <= 0:
        return None
    if size >= 1000:
        return f"€{round(size / 1000, 1):.1f}bn"
    return f"€{size:g}m"


def normalise(weights: dict[str, float], order: list[str]) -> list[float]:
    """Weights as fractions summing to ~1, in `order`.

    A basket edited by hand rarely totals exactly 100, and the analysis tool needs fractions.
    A zero total falls back to 1.0 so an all-zero basket yields zeros instead of dividing by
    zero — the tool then reports a degenerate portfolio, which is the honest outcome.
    """
    total = sum(weights.values()) or 1.0
    return [round(weights[t] / total, 4) for t in order]
