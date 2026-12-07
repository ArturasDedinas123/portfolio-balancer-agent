"""Domain tools for the ETF assistant — the three functions the agent can call.

- get_fund_metrics  — single-fund historical risk/return
- compare_funds     — side-by-side metrics for several funds
- analyze_portfolio — weighted-portfolio metrics + correlation/covariance

All metrics are HISTORICAL, computed from past monthly adjusted prices — not
predictions. yfinance needs an exchange suffix for European listings (.DE Xetra,
.AS Amsterdam, .L London). Functions never raise: failures return {"error": ...}.

Kept as plain callables (no @tool decorator) so they are directly unit-testable
and can be passed to create_agent, which adapts Callables into tools using their
signature + docstring.
"""

from __future__ import annotations

import logging

# Re-exported, not defined here. The fact/sentence split lives in `src.disclosure`; this name
# stays importable from `src.tools` because `app.py`, the acceptance harness and ~30 tests
# already import it from here, and moving callers is not this refactor's job.
from src.disclosure import window_disclosure  # noqa: F401  (re-export)

_log = logging.getLogger(__name__)

# Annualisation factors for monthly data (stated in docstrings + tool output).
_MONTHS_PER_YEAR = 12
_SQRT_MONTHS = 12 ** 0.5
_MAX_TICKER_LEN = 20
_MAX_HOLDINGS = 10

#: Months a full period should yield, for spotting a listing that does not go back far
#: enough. A fund quoted as "10y" that only has 84 months is a different claim (BUG-9).
_EXPECTED_MONTHS = {"1y": 12, "2y": 24, "5y": 60, "10y": 120}


def _window_note(months: int, period: str, limited_by: list[str], shortened: bool, noun: str) -> str:
    """Ready-made disclosure wording, including when no single holding is to blame.

    A shortfall has two causes and they need different sentences: one holding cutting the
    common window short, or every listing simply not reaching back far enough. Naming a
    limiter that does not exist produced "limited by  — not the full 10y requested".
    """
    if not shortened:
        # Not "the full period": 59 of 60 months is a ragged edge we tolerate, not a full
        # window. Claiming full would be a small lie in the one sentence about coverage.
        return f"measured over {months} months; no material shortening for the {period} requested"
    years = f"about {months / 12:.1f} years"
    if limited_by:
        return (
            f"measured over the {months} months these {noun} share ({years}), limited by "
            f"{', '.join(limited_by)} — not the full {period} requested"
        )
    return (
        f"measured over {months} months ({years}) — not the full {period} requested, "
        f"because these {noun} do not have that much listed history"
    )


#: Tools whose result carries the allocation-policy provenance essay.
_PROVENANCE_TOOLS = ("propose_allocation", "build_portfolio")


def provenance_index(tool_results: list[dict] | None) -> int | None:
    """Index of the tool result whose "how these numbers were chosen" block should render.

    `propose_allocation` and `build_portfolio` both carry the policy provenance, and a model
    reasonably calls both in one turn — `qwen3.6:35b-mlx` did, and the app rendered the same
    ~250-word essay twice under an identical heading. The data in the two cards differs
    (sleeve targets and candidates vs the chosen holdings); only the reasoning repeats.

    **The longest wins, not the first.** `build_portfolio`'s version is a superset — it adds
    the within-sleeve even-split rule and the 5% minimum-position rule. Deduplicating on
    "already shown" would keep the shorter card and silently drop exactly the two disclosures
    that only the second tool makes, turning a cosmetic fix into a disclosure regression.

    Returns None when no allocation result in the turn carries provenance, in which case no
    card renders the block and nothing is lost.
    """
    best: int | None = None
    best_len = 0
    for i, tr in enumerate(tool_results or []):
        if not isinstance(tr, dict) or tr.get("tool") not in _PROVENANCE_TOOLS:
            continue
        result = tr.get("result")
        if not isinstance(result, dict) or "error" in result:
            continue
        # Untyped dict: only a non-empty string is provenance, same contract as `note` above.
        detail = result.get("assumptions_detail")
        if not isinstance(detail, str) or not detail.strip():
            continue
        if len(detail) > best_len:
            best, best_len = i, len(detail)
    return best


def _is_short(period: str, months: int) -> bool:
    expected = _EXPECTED_MONTHS.get(period)
    return bool(expected and months < expected * _WINDOW_MATERIAL_FRACTION)


#: A common window below this fraction of the longest available history is reported as
#: materially shortened. 83 of 118 months (70%) is a different claim from the requested
#: 10 years; 59 of 60 is a ragged edge.
_WINDOW_MATERIAL_FRACTION = 0.9
# yfinance's documented period values; we validate against these so an agent
# can't pass an arbitrary string that yfinance turns into a misleading "no data".
_VALID_PERIODS = {"1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"}


class _DataError(Exception):
    """Validation/data-fetch failure; converted to an {"error": ...} dict by callers."""


# --- validation + fetch helpers -------------------------------------------
def _norm_ticker(ticker: str) -> str:
    t = (ticker or "").strip().upper()
    if not t:
        raise _DataError("No ticker provided.")
    if len(t) > _MAX_TICKER_LEN or " " in t:
        raise _DataError(f"'{t}' is not a valid ticker symbol.")
    return t


def _norm_period(period: str) -> str:
    p = (period or "").strip().lower()
    if p not in _VALID_PERIODS:
        raise _DataError(
            f"Invalid period '{period}'. Use one of: " + ", ".join(sorted(_VALID_PERIODS)) + "."
        )
    return p


def _fetch_monthly_close(ticker: str, period: str):
    """Monthly auto-adjusted close Series for a validated ticker/period."""
    import yfinance as yf

    hist = yf.Ticker(ticker).history(period=period, interval="1mo", auto_adjust=True, timeout=20)
    if hist is None or hist.empty or "Close" not in hist:
        raise _DataError(
            f"No price data for '{ticker}'. Check the symbol and that European "
            "listings include an exchange suffix (e.g. .DE, .AS, .L)."
        )
    close = hist["Close"].dropna()
    if len(close) < 3:
        raise _DataError(f"Not enough price history for '{ticker}' over period '{period}'.")
    return close


def _max_drawdown(returns) -> float:
    """Worst peak-to-trough fall of a return series (as a negative fraction).

    The wealth curve must START at 1.0. Without it the first period has no prior peak to
    fall from, so an opening loss is invisible: [-10%, +5%] reported 0% drawdown, and
    [-10%, -10%] reported -10% instead of -19%. Inherited from v1, which means every
    max-drawdown figure this app has shown was understated.
    """
    import pandas as pd

    curve = (1 + returns).cumprod()
    curve = pd.concat([pd.Series([1.0]), pd.Series(curve.values)], ignore_index=True)
    return float((curve / curve.cummax() - 1.0).min())


def _annualise(monthly_returns, risk_free_rate: float):
    ann_return = float(monthly_returns.mean() * _MONTHS_PER_YEAR)
    ann_vol = float(monthly_returns.std() * _SQRT_MONTHS)  # sample std (ddof=1)
    sharpe = (ann_return - risk_free_rate) / ann_vol if ann_vol > 0 else float("nan")
    return ann_return, ann_vol, sharpe


def _by_month_index(series):
    """Re-index a price series on YEAR-MONTH.

    Listings on different exchanges carry different timezones and month-end timestamps, so
    aligning on the raw index inner-joins to nothing.
    """
    idx = series.index
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    out = series.copy()
    out.index = idx.to_period("M")
    return out


# --- tools -----------------------------------------------------------------
def get_fund_metrics(ticker: str, period: str = "5y", risk_free_rate: float = 0.0) -> dict:
    """Historical risk/return metrics for one fund, from monthly adjusted prices.

    Computes over `period`: annualised return (mean monthly x12), annualised
    volatility (monthly std x sqrt(12)), Sharpe ((annualised return - risk_free_rate)
    / annualised volatility), and maximum drawdown. European listings need an
    exchange suffix (e.g. VWCE.DE, IWDA.AS). Returns a metrics dict, or
    {"ticker", "error"} on failure.
    """
    try:
        t = _norm_ticker(ticker)
        p = _norm_period(period)
        close = _fetch_monthly_close(t, p)
        monthly_returns = close.pct_change().dropna()
        ann_return, ann_vol, sharpe = _annualise(monthly_returns, risk_free_rate)
        return {
            "ticker": t,
            "period": p,
            "annualized_return": ann_return,
            "annualized_volatility": ann_vol,
            "sharpe_ratio": sharpe,
            "max_drawdown": _max_drawdown(monthly_returns),
            "risk_free_rate": risk_free_rate,
            "n_months": int(len(monthly_returns)),
            "window": {
                "requested_period": p,
                "months_used": int(len(monthly_returns)),
                "months_expected": _EXPECTED_MONTHS.get(p),
                "shortened": _is_short(p, len(monthly_returns)),
                "note": (
                    f"{len(monthly_returns)} months of history "
                    f"(about {len(monthly_returns) / 12:.1f} years), not the full {p} "
                    "requested — this listing does not go back that far"
                    if _is_short(p, len(monthly_returns))
                    else f"{len(monthly_returns)} months, the full {p} requested"
                ),
            },
            "assumptions": (
                (f"SHORT HISTORY: {len(monthly_returns)} months available, not the "
                 f"{_EXPECTED_MONTHS[p]} a full '{p}' would give — this fund's listing does "
                 "not go back that far. "
                 if _is_short(p, len(monthly_returns)) else "")
                + "Monthly data; return annualised x12, volatility x sqrt(12); "
                f"risk-free rate {risk_free_rate:.2%}. Figures are historical, not predictive."
            ),
        }
    except _DataError as exc:
        return {"ticker": (ticker or "").strip().upper(), "error": str(exc)}
    except Exception as exc:  # network / parse / yfinance internals
        _log.warning("get_fund_metrics(%r) failed: %s", ticker, exc)
        return {"ticker": (ticker or "").strip().upper(), "error": f"Could not fetch metrics for '{ticker}': {exc}"}


def compare_funds(tickers: list[str], period: str = "5y", risk_free_rate: float = 0.0) -> dict:
    """Side-by-side historical metrics for several funds (2-10 tickers), ALIGNED.

    Every fund is measured over the months they all share. Measuring them over whatever
    history each happens to have makes the table a comparison in layout only: a 10-year
    request once returned AGGU.L over 104 months against VWCE.DE over 84, and the summary
    called the equity fund the outperformer — when the shorter window simply started after
    the drawdown the other one carried (BUGS.md BUG-8). Comparison is the one operation
    where equal footing is the entire point.

    Returns {"period", "rows", "window"}. A ticker that fails to fetch keeps its error row
    and is excluded from the alignment rather than collapsing the whole comparison.
    """
    if not tickers or not isinstance(tickers, (list, tuple)):
        return {"error": "Provide a list of tickers to compare (e.g. ['VWCE.DE', 'SXR8.DE'])."}
    if len(tickers) > _MAX_HOLDINGS:
        return {"error": f"Too many tickers ({len(tickers)}); limit is {_MAX_HOLDINGS}."}

    import pandas as pd

    p = _norm_period(period)
    closes: dict[str, object] = {}
    errors: dict[str, str] = {}
    for raw in tickers:
        try:
            t = _norm_ticker(raw)
            closes[t] = _by_month_index(_fetch_monthly_close(t, p))
        except _DataError as exc:
            errors[(raw or "").strip().upper()] = str(exc)
        except Exception as exc:  # network / parse / yfinance internals
            _log.warning("compare_funds(%r) failed: %s", raw, exc)
            errors[(raw or "").strip().upper()] = f"Could not fetch metrics for '{raw}': {exc}"

    if not closes:
        return {"error": "None of the requested tickers returned usable price history."}

    available = {t: int(len(series.dropna())) for t, series in closes.items()}
    prices = pd.DataFrame(closes).dropna()  # inner-align on common year-month
    if len(prices) < 3:
        return {"error": "Not enough overlapping monthly history to compare these funds."}
    rets = prices.pct_change().dropna()

    longest = max(available.values())
    months_used = int(len(rets))
    # Both ways a window can fall short: against the period the user asked for, and
    # against the longest holding supplied. Checking only the second says "the full 10y
    # requested" when every holding is short.
    shortened = _is_short(p, months_used) or months_used < (longest - 1) * _WINDOW_MATERIAL_FRACTION
    # MATERIALLY shorter, not merely shorter, and compared in RETURNS to match `shortened`
    # — see the note at the other call site.
    limiting = (sorted(t for t, n in available.items()
                       if (n - 1) < (longest - 1) * _WINDOW_MATERIAL_FRACTION)
                if shortened else [])

    # What each fund actually TRACKS, so a comparison can be about mandate rather than
    # trailing return. Without it the model has only performance numbers, and asked to
    # "pick the better one" it ranks by them — which is the performance-chasing the
    # knowledge base warns against, and EURO STOXX 50 vs STOXX Europe 600 is a difference
    # of mandate, not of quality.
    from src.catalog import _load_funds

    catalog = {f["ticker"].upper(): f for f in _load_funds()}

    rows = []
    for t in closes:
        series = rets[t]
        ann_return, ann_vol, sharpe = _annualise(series, risk_free_rate)
        meta = catalog.get(t.upper(), {})
        rows.append({
            "ticker": t,
            "name": meta.get("name"),
            "region": meta.get("region"),
            "sub_type": meta.get("sub_type"),
            "ter_pct": meta.get("ter"),
            # Ready-made wording. Told to lead with mandate the model still led with
            # returns; handing it the sentence is what made drift_summary, profile_used
            # and window.note stick.
            "mandate": (
                f"{meta['name']} — {meta.get('region', '?')}, "
                f"{meta.get('sub_type', '?')}, TER {meta.get('ter')}%"
                if meta.get("name") else f"{t} (not in the curated catalog)"
            ),
            "period": p,
            "annualized_return": ann_return,
            "annualized_volatility": ann_vol,
            "sharpe_ratio": sharpe,
            "max_drawdown": _max_drawdown(series),
            "risk_free_rate": risk_free_rate,
            "n_months": months_used,  # identical by construction — that is the point
        })
    rows.extend({"ticker": t, "error": msg} for t, msg in errors.items())

    # Different mandates are a difference in KIND, not in quality — the comparison table
    # invites "which is better" and the honest answer is that they hold different things.
    mandates = {(r.get("region"), r.get("sub_type")) for r in rows if r.get("name")}
    differing = len(mandates) > 1

    return {
        "period": p,
        "rows": rows,
        "comparison_note": (
            "These funds track DIFFERENT mandates, so neither is a better version of the "
            "other — say what each holds and let the investor choose. A higher trailing "
            "return is not a reason to prefer one."
            if differing else
            "These funds share a mandate, so the meaningful differences are cost and "
            "structure rather than trailing performance."
        ),
        "window": {
            "requested_period": p,
            "months_used": months_used,
            "months_available_per_holding": available,
            "limited_by": limiting,
            "shortened": shortened,
            # Ready-made wording. Instructions alone did not carry this: the model kept
            # writing "over the past 10 years" over an 84-month window. Supplying the
            # sentence is what made profile_used and drift_summary stick.
            "note": _window_note(months_used, p, limiting, shortened, "funds"),
        },
        "assumptions": (
            (f"WINDOW ALIGNED AND SHORTENED: all funds measured over the {months_used} months "
             f"they share, of a possible {longest - 1}, limited by {', '.join(limiting)}. "
             if limiting else
             f"All funds measured over the same {months_used} months. ")
            + "Monthly data; return annualised x12, volatility x sqrt(12); "
            f"risk-free rate {risk_free_rate:.2%}. Figures are historical, not predictive."
        ),
    }


def analyze_portfolio(
    tickers: list[str],
    weights: list[float],
    period: str = "5y",
    risk_free_rate: float = 0.0,
) -> dict:
    """Historical metrics for a weighted portfolio, plus its correlation matrix.

    Aligns each holding's monthly returns on common dates, then computes the
    weighted-portfolio annualised return/volatility/Sharpe, maximum drawdown, the
    correlation matrix, and the annualised covariance matrix. Weights are
    normalised to sum to 1 if they don't already. Returns a dict (with 2-D
    "correlation"/"covariance" aligned to "tickers" for charting), or {"error"}.
    """
    try:
        if not tickers or not isinstance(tickers, (list, tuple)):
            raise _DataError("Provide a list of tickers.")
        if not weights or len(weights) != len(tickers):
            raise _DataError("`weights` must be a list the same length as `tickers`.")
        if len(tickers) > _MAX_HOLDINGS:
            raise _DataError(f"Too many holdings ({len(tickers)}); limit is {_MAX_HOLDINGS}.")

        norm_tickers = [_norm_ticker(t) for t in tickers]
        if len(set(norm_tickers)) != len(norm_tickers):
            raise _DataError("Duplicate tickers in the portfolio.")
        p = _norm_period(period)

        w = [float(x) for x in weights]
        if any(x < 0 for x in w):
            raise _DataError("Weights must be non-negative.")
        # Drop zero-weight holdings — a 0% position is not part of the portfolio.
        kept = [(t, x) for t, x in zip(norm_tickers, w) if x > 0]
        if not kept:
            raise _DataError("All weights are zero; give at least one holding a positive weight.")
        norm_tickers = [t for t, _ in kept]
        w = [x for _, x in kept]
        total = sum(w)
        normalized = [x / total for x in w]
        renormalized = abs(total - 1.0) > 1e-6

        import numpy as np
        import pandas as pd

        closes = {t: _by_month_index(_fetch_monthly_close(t, p)) for t in norm_tickers}
        prices = pd.DataFrame(closes).dropna()  # inner-align on common year-month
        if len(prices) < 3:
            raise _DataError("Not enough overlapping monthly history across the holdings.")

        # Which holding is limiting the window, and by how much. Inner-aligning means the
        # shortest history governs every figure below, and that fund is often the one we
        # recommend first: VWCE.DE has ~85 months against ~120 for most of the catalog, so
        # a "10-year" portfolio built from our defaults is really a 7-year one. Leaving
        # that to be inferred from a month count in an assumptions string is how a model
        # ends up inventing a reason for it (BUGS.md BUG-3, BUG-5).
        available = {t: int(len(series.dropna())) for t, series in closes.items()}
        longest = max(available.values())
        months_used = int(len(prices)) - 1  # one month is consumed by pct_change
        # Two independent ways a window falls short, and BOTH must be checked. Comparing
        # only against the longest holding says "the full 10y requested" when every holding
        # is short — the reference quantity was wrong, not the threshold.
        shortened = _is_short(p, months_used) or months_used < (longest - 1) * _WINDOW_MATERIAL_FRACTION
        # MATERIALLY shorter, not merely shorter. `shortened` can be true because the
        # requested period is unavailable to everything, and a bare `n < longest` then
        # blamed whichever holding was a single month shorter: 85 and 84 months against a
        # 10y request reported "limited by" the 84, when neither reaches 10 years and the
        # one-month difference is a ragged edge. The threshold guarded `shortened` and not
        # `limited_by`, so the disclosure named the wrong cause (Gate E).
        # Compared in RETURNS, matching `shortened` above. `available` counts PRICES, and
        # one price is consumed by pct_change, so comparing raw price counts against a
        # threshold derived from returns disagrees at the boundary: 120 and 108 prices give
        # 107 common returns against 119 usable, which is 0.899 — shortened — while
        # 108 < 120*0.9 is false, so no limiter was named for a shortfall it caused.
        limiting = (sorted(t for t, n in available.items()
                           if (n - 1) < (longest - 1) * _WINDOW_MATERIAL_FRACTION)
                    if shortened else [])
        window = {
            "requested_period": p,
            "months_used": months_used,
            "months_available_per_holding": available,
            "limited_by": limiting,
            "shortened": shortened,
        }
        rets = prices.pct_change().dropna()

        labels = list(prices.columns)  # preserves norm_tickers order
        weight_vec = np.array([normalized[norm_tickers.index(c)] for c in labels])
        port_returns = pd.Series(rets.values @ weight_vec, index=rets.index)

        ann_return, ann_vol, sharpe = _annualise(port_returns, risk_free_rate)
        corr = rets.corr()
        cov = rets.cov() * _MONTHS_PER_YEAR  # annualised covariance (future-optimiser seam)
        per_asset = {
            c: {
                "annualized_return": float(rets[c].mean() * _MONTHS_PER_YEAR),
                "annualized_volatility": float(rets[c].std() * _SQRT_MONTHS),
            }
            for c in labels
        }

        return {
            "tickers": labels,
            "weights": [float(x) for x in weight_vec],
            "period": p,
            "annualized_return": ann_return,
            "annualized_volatility": ann_vol,
            "sharpe_ratio": sharpe,
            "max_drawdown": _max_drawdown(port_returns),
            "risk_free_rate": risk_free_rate,
            "n_months": int(len(rets)),
            "window": {
                **window,
                "note": _window_note(
                    window["months_used"], p, window["limited_by"], window["shortened"], "holdings"
                ),
            },
            "correlation": corr.round(4).values.tolist(),
            "covariance": cov.round(6).values.tolist(),
            "per_asset": per_asset,
            "weights_renormalized": renormalized,
            "assumptions": (
                (f"WINDOW SHORTENED: only {len(rets)} of a possible {longest - 1} months "
                 f"are common to all holdings, limited by {', '.join(limiting)}. "
                 if limiting else "")
                + f"Monthly data over '{p}', aligned to {len(rets)} common months; "
                f"fixed weights rebalanced monthly; "
                f"return x12, volatility x sqrt(12); risk-free {risk_free_rate:.2%}; "
                + ("weights renormalised to sum to 1; " if renormalized else "")
                + "single quotation currency assumed. Historical, not predictive."
            ),
        }
    except _DataError as exc:
        return {"error": str(exc)}
    except Exception as exc:
        _log.warning("analyze_portfolio(%r) failed: %s", tickers, exc)
        return {"error": f"Could not analyze portfolio: {exc}"}


if __name__ == "__main__":
    # Standalone checks on the fixed test tickers before any agent wiring.
    import json

    print("=== get_fund_metrics(VWCE.DE) ===")
    print(json.dumps(get_fund_metrics("VWCE.DE"), indent=2, default=str))

    print("\n=== compare_funds([VWCE.DE, SXR8.DE, BOGUS]) ===")
    r = compare_funds(["VWCE.DE", "SXR8.DE", "BOGUS.XX"])
    for row in r["rows"]:
        if "error" in row:
            print(f"  {row['ticker']}: ERROR {row['error'][:50]}")
        else:
            print(f"  {row['ticker']}: ret={row['annualized_return']:.2%} sharpe={row['sharpe_ratio']:.2f}")

    print("\n=== analyze_portfolio([IWDA.AS, SXR8.DE], [0.6, 0.4]) ===")
    pf = analyze_portfolio(["IWDA.AS", "SXR8.DE"], [0.6, 0.4])
    if "error" in pf:
        print("  ERROR:", pf["error"])
    else:
        print(f"  tickers={pf['tickers']} weights={[round(x,2) for x in pf['weights']]}")
        print(f"  ann_return={pf['annualized_return']:.2%} ann_vol={pf['annualized_volatility']:.2%} "
              f"sharpe={pf['sharpe_ratio']:.2f} maxDD={pf['max_drawdown']:.2%} n={pf['n_months']}")
        print(f"  correlation={pf['correlation']}")

    print("\n=== error cases ===")
    print("  weights mismatch:", analyze_portfolio(["VWCE.DE"], [0.5, 0.5]).get("error"))
    print("  bad period:", get_fund_metrics("VWCE.DE", "3y").get("error", "OK")[:40])
