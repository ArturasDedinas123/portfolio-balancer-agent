"""Disclosure as typed facts, and the sentences rendered from them.

**Why this module exists.** The app's central claim is that it states its own disclosures
rather than depending on the model to repeat them. That claim was enforced by
`window_disclosure()` returning a finished *sentence*, which works for one Python frontend
and nothing else: a second frontend can only string-match it, and a string cannot say why a
number is missing or be re-worded for a different surface.

So the fact and the sentence are separated. `window_facts()` answers *what is true about this
window*; `render_window()` answers *what to say about it*. `window_disclosure()` is the
composition of the two and keeps its original signature, so every existing caller and all of
its tests are untouched.

**This is a backend-for-frontend adapter, not a tool-side type.** The tools still return
untyped dicts; this module parses them at the boundary. That is worth naming honestly rather
than claiming the data is typed at source — the guarantee here is that parsing *fails closed*
(see `render_window`), not that the producer is constrained.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ShortenedWindow:
    """A measurement window that fell short of what was requested.

    Constructed only when the window is genuinely short — the absence of this object is the
    "nothing to disclose" case, so no caller has to interpret a falsy field.

    Every field is optional *except the fact of shortening itself*, because the producing
    dict is untyped and a missing field must not prevent disclosure. `note` is the tool's own
    sentence when it composed one; `render_window` falls back when it did not.
    """

    requested_period: str | None = None
    months_used: int | None = None
    months_expected: int | None = None
    limited_by: tuple[str, ...] = ()
    note: str | None = None


def _as_int(value: object) -> int | None:
    """Ints only. A bool is not a month count, and `True` is otherwise an int in Python."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _as_text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _as_names(value: object) -> tuple[str, ...]:
    """`limited_by` is a str in one tool and a list in two others. Normalise both."""
    if isinstance(value, str):
        return (value,) if value.strip() else ()
    if isinstance(value, (list, tuple)):
        return tuple(v.strip() for v in value if isinstance(v, str) and v.strip())
    return ()


def window_facts(result: dict | None) -> ShortenedWindow | None:
    """What is true about this result's measurement window, or None if nothing was shortened.

    Returns None for a full-length window, a missing window, or a result that is not a dict —
    all of which mean "nothing to disclose" and none of which are errors.
    """
    if not isinstance(result, dict):
        return None
    window = result.get("window")
    if not isinstance(window, dict) or not window.get("shortened"):
        return None
    return ShortenedWindow(
        requested_period=_as_text(window.get("requested_period")),
        months_used=_as_int(window.get("months_used")),
        months_expected=_as_int(window.get("months_expected")),
        limited_by=_as_names(window.get("limited_by")),
        note=_as_text(window.get("note")),
    )


def render_window(facts: ShortenedWindow) -> str:
    """The sentence to show beside the numbers. **Never returns empty.**

    The tool composes the good sentence and it is used verbatim when present. The fallback
    exists because the window dict is untyped: a producer that stopped composing `note` would
    otherwise take the disclosure with it, and the guarantee would fail OPEN — showing
    nothing, which is the one outcome it exists to prevent (Gate E round 5).

    The fallback deliberately says the sentence is missing rather than inventing a fluent
    one. A reader seeing "(disclosure text missing)" learns that the window was short *and*
    that something is wrong; a fluent guess would hide the second half.
    """
    if facts.note:
        return facts.note
    span = f"{facts.months_used} months" if facts.months_used is not None else "a shortened window"
    asked = f" against the {facts.requested_period} requested" if facts.requested_period else ""
    return f"measured over {span}{asked} — shortened (disclosure text missing)"


def window_disclosure(result: dict) -> str | None:
    """The shortened-window sentence to render, or None when nothing was shortened.

    **This is the disclosure. Not the model's prose.** Four attempts were made to verify in
    the acceptance harness that the *answer* told the reader the window fell short, and all
    four failed in both directions — passing "it was not materially shortened" and rejecting
    "84 months of the 120 months requested". Deciding "actual < requested" from open prose
    recreates the word-list problem every time.

    The tool already computes the correct sentence, so the app renders it beside the numbers
    the way it renders the numbers themselves. The user then sees the shortfall whatever the
    model chooses to write, and no predicate has to read English to guarantee it.

    Signature preserved from when this lived in `src/tools.py`: `app.py`, the acceptance
    harness and ~30 tests call it, and this refactor is not the place to move them.
    """
    facts = window_facts(result)
    return None if facts is None else render_window(facts)
