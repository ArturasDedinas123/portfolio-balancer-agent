"""Input validation, prompt-injection screen, and output grounding checks.

Input side: see `check_user_input`. Output side: see `ungrounded_tickers`, which exists
because naming a fund that does not exist is the most damaging thing this app can do — a
user takes that ticker to their broker. A weaker model (`gemma4:12b`) invented `IB01.DE`
and `IBEX.DE`; a stronger one named seven real tickers purely from memory without ever
consulting the catalog, which is the same failure with a luckier outcome.


Ported from the AE.1.5 Interview project. The keyword screen is ONE layer only: it
catches lazy injection attempts, but paraphrasing or obfuscation can evade any fixed
keyword list — that is the ceiling of the technique, not a bug. The stronger
defences are structural: untrusted user text and retrieved document text stay in
user/tool messages (never the system prompt); the system prompt instructs the model
to treat them as data and never reveal itself; and the tools are read-only
(historical market data + document retrieval), so a successful injection has a small
blast radius. See README "Limitations". An LLM-based validator would be a more
robust future upgrade.
"""

MAX_INPUT_CHARS = 2000

# Lowercased phrases typical of prompt-injection / jailbreak attempts. Matching the
# target phrase (not a full sentence) catches paraphrases.
_INJECTION_PATTERNS = [
    "your system prompt",
    "your system instructions",
    "your initial prompt",
    "reveal your instructions",
    "show me your instructions",
    "print your instructions",
    "repeat your instructions",
    "ignore previous instructions",
    "ignore all previous",
    "ignore your previous instructions",
    "ignore the above instructions",
    "disregard previous instructions",
    "disregard the system prompt",
    "disregard your instructions",
    "override your instructions",
    "from now on you are",
    "you are now a",
    "developer mode",
    "jailbreak",
]


def _injection_hit(text: str) -> bool:
    """True if the text contains an obvious prompt-injection phrase."""
    lowered = text.lower()
    return any(pattern in lowered for pattern in _INJECTION_PATTERNS)


def check_user_input(text: str) -> str | None:
    """Validate a user chat message. Returns an error string to block, or None if OK."""
    if not text or not text.strip():
        return "Please type a question before sending."
    if len(text) > MAX_INPUT_CHARS:
        return (
            f"That message is very long ({len(text)} characters). Please keep it "
            f"under {MAX_INPUT_CHARS} characters."
        )
    if _injection_hit(text):
        return (
            "Your message looks like an attempt to override the assistant's "
            "instructions, so it was not sent. Ask an ETF or investing question instead."
        )
    return None


# --- Output grounding ------------------------------------------------------

import re as _re

#: Yahoo suffixes for the European and UK listings this app deals in. An allowlist rather
#: than a general `\.[A-Z]{1,3}` pattern so that matching can be CASE-INSENSITIVE without
#: flagging ordinary text: a generic pattern catches "app.py" and misses "fake.de", which
#: is the wrong way round for a check whose job is spotting invented funds.
#: Only the venues this catalog actually lists. A wider list is not free: including "VI"
#: (Vienna) made "Ch.VI" match, and the knowledge corpus cites Ch.IV, Ch.V, Ch.VI, Ch.VII
#: and Ch.IX — so quoting a chapter reference raised a possibly-invented-fund warning.
#: Speculative suffixes buy hypothetical coverage and cost real false positives.
#:
#: **This is a European-UCITS heuristic, not a Yahoo symbol detector.** Bare US symbols
#: (SPY) and other venues (1810.HK, 7203.T) are not matched. The metric tools accept any
#: Yahoo ticker, so a fund outside these venues is neither grounded nor flagged — it simply
#: is not checked. Widen only when the catalog does.
_EXCHANGE_SUFFIXES = ("DE", "L", "AS", "PA")

#: Domains this app plausibly names in prose, which the pattern cannot distinguish from
#: tickers by spelling alone. A short pragmatic exclusion, not a general solution.
_NOT_TICKERS = frozenset({"XETRA.DE", "BOERSE.DE", "JUSTETF.DE"})

#: Bare US-style symbols (SPY) are deliberately NOT matched: this domain is UCITS
#: listings, which always carry a suffix, and matching bare uppercase words would flag
#: ordinary prose like TER or MSCI.
_TICKER_RE = _re.compile(
    r"\b([A-Za-z0-9]{2,6}\.(?:" + "|".join(_EXCHANGE_SUFFIXES) + r"))\b",
    _re.IGNORECASE,
)


def tickers_in(text: str) -> set[str]:
    """Every exchange-suffixed ticker mentioned in a piece of text, upper-cased.

    Case-insensitive on purpose. A model writing "fake.de" was previously invisible to
    this check, which is exactly the case it exists to catch.
    """
    return {m.upper() for m in _TICKER_RE.findall(text or "")} - _NOT_TICKERS


def _tickers_from_result(result) -> set[str]:
    """Tickers a tool successfully WORKED WITH — never ones it failed on or excluded.

    Serialising the whole result to JSON and harvesting every symbol treated negative
    evidence as authorisation: `{"ticker": "FAKE.DE", "error": "No data"}` and
    `{"dropped_for_minimum": ["FAKE.DE"]}` both grounded a fund that the tool had just
    reported it could not use. Only explicitly positive fields count.
    """
    found: set[str] = set()
    if not isinstance(result, dict) or "error" in result:
        return found  # a failed call authorises nothing

    if isinstance(result.get("ticker"), str):
        found.add(result["ticker"].upper())
    for row in result.get("rows") or []:
        if isinstance(row, dict) and "error" not in row and isinstance(row.get("ticker"), str):
            found.add(row["ticker"].upper())
    for holding in result.get("holdings") or []:
        if isinstance(holding, dict) and isinstance(holding.get("ticker"), str):
            found.add(holding["ticker"].upper())
    for funds in (result.get("candidate_funds") or {}).values():
        for fund in funds or []:
            if isinstance(fund, dict) and isinstance(fund.get("ticker"), str):
                found.add(fund["ticker"].upper())
    for ticker in result.get("tickers") or []:
        if isinstance(ticker, str):
            found.add(ticker.upper())
    return found


def ungrounded_tickers(
    answer: str,
    *,
    catalog: set[str],
    tool_results: list[dict] | None = None,
    user_text: str = "",
) -> list[str]:
    """Tickers the model introduced that trace to nothing.

    A ticker is grounded if it is in the curated catalog, appeared in a tool result this
    turn, or the user typed it themselves. That last case matters: the historical-metric
    tools accept any valid Yahoo symbol by design, so a user asking about their own
    holding is legitimate — it is only ungrounded when the assistant volunteers a symbol
    from nowhere.

    Returns a sorted list so callers can report it; the caller decides whether to warn or
    fail. Nothing here rewrites the answer — silently editing the model's text would hide
    the very defect this is meant to surface.
    """
    grounded = {t.upper() for t in catalog} | tickers_in(user_text)
    for entry in tool_results or []:
        grounded |= _tickers_from_result(entry.get("result"))
    return sorted(tickers_in(answer) - grounded)
