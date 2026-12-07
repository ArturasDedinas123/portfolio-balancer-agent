"""The prompts the sidebar buttons compose.

**These are a decision, not a string format.** A button is a fully-specified request — the
basket knows the exact tickers and weights — but the only path from a click to a tool runs
through the model, so the wording *is* the interface. Two frontends composing "the same"
prompt in slightly different words would ask the model two different questions and get two
different behaviours, and nothing on either screen would say so.

`analyze` is the sharpest case. Its defensive phrasing exists because v1 showed that
clicking "Analyze portfolio" once made the agent analyse *two* allocations, and `BUGS.md`
records that this is enforcement-by-prose — the class of fix that failed four times elsewhere
in this project. It is kept because the alternative (calling the tool directly) produces a
turn with no assistant message and a thread the agent does not know about. Whatever its
merits, both frontends must send the identical sentence, so it lives here and is emitted as a
fixture the TypeScript tests assert against.
"""

from __future__ import annotations


def look_up_metrics(ticker: str, period: str) -> str:
    return f"Show the historical metrics for {ticker} over {period}."


def compare(tickers: list[str], period: str) -> str:
    return f"Compare these funds over {period}: {', '.join(tickers)}."


def analyze(tickers: list[str], weights: list[float], period: str) -> str:
    """The exact-weights request.

    `tickers` is rendered as a Python-style list and `weights` as a bare bracketed list,
    matching what Streamlit has always sent. The model is being shown data it must pass
    through unchanged, so the shape it sees is part of the request.
    """
    return (
        f"Analyze exactly this one portfolio over {period} — pass these exact "
        f"tickers and weights to the tool unchanged (do not round, re-balance, or "
        f"analyze other allocations): tickers={tickers}, weights={weights}."
    )
