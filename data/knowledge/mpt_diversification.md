# Modern Portfolio Theory, Diversification & Correlation

*Provenance: AI-drafted and author-reviewed — general, widely-known concepts, not transcribed from a specific external source. Externally-sourced reference material is in the `sourced/` folder (see `data/knowledge_sources.md`).*

*Educational material. Explains general concepts only — not personalised advice,
no predictions. All figures discussed are historical and illustrative.*

## The core idea of Modern Portfolio Theory (MPT)

Modern Portfolio Theory, introduced by Harry Markowitz, studies how combining
assets affects a portfolio's overall risk and return. Its central insight is that
the risk of a portfolio is **not** simply the average of the risks of its holdings:
it also depends on how those holdings move *relative to each other*. By combining
assets that do not move in lockstep, an investor can build a portfolio whose
volatility is lower than the weighted average volatility of its parts.

MPT frames investing as a trade-off between **expected return** and **risk**
(measured as the volatility, or standard deviation, of returns). A "mean-variance"
view assumes investors want more return for less risk.

## Expected return and volatility of a portfolio

For a portfolio with weights that sum to 1:

- The **portfolio return** is the weighted average of the holdings' returns.
- The **portfolio volatility** is *not* a weighted average — it is computed from
  each holding's volatility **and** the pairwise correlations between holdings.
  Lower correlations reduce portfolio volatility for the same set of returns.

This is why two portfolios with identical average holding-volatility can have very
different overall risk: the one built from less-correlated assets is less volatile.

## Correlation and the covariance matrix

**Correlation** measures how two assets move together, on a scale from −1 to +1:

- **+1**: they move perfectly together (no diversification benefit).
- **0**: their movements are unrelated.
- **−1**: they move exactly opposite (maximum diversification benefit).

The **covariance matrix** (or, normalised, the **correlation matrix**) captures the
pairwise relationships among all holdings. It is the key input MPT uses to compute
portfolio volatility. Practical note: two ETFs tracking overlapping indices (e.g.
two world-equity trackers) tend to have correlations close to +1, so holding both
adds little diversification.

## Systematic vs idiosyncratic risk

- **Idiosyncratic (specific) risk** is tied to a single company or sector.
  Diversification across many holdings largely removes it.
- **Systematic (market) risk** affects the whole market and **cannot** be
  diversified away. A broadly diversified equity portfolio is left mainly with
  systematic risk.

Diversification is therefore powerful but bounded: it reduces specific risk, not
market risk.

## The efficient frontier (concept)

If you compute the risk and return of every possible combination of a set of
assets, the best-achievable combinations — those giving the **highest expected
return for each level of risk** — trace out a curve called the **efficient
frontier**. Portfolios on the frontier are "efficient"; portfolios below it are
sub-optimal because another mix offers more return for the same risk.

This is a *descriptive, historical* construction: the frontier is estimated from
past returns, volatilities, and correlations, all of which change over time. It
illustrates the diversification trade-off; it does not predict future results.

## The Sharpe ratio and risk-adjusted return

The **Sharpe ratio** = (portfolio return − risk-free rate) ÷ portfolio volatility.
It expresses how much return a portfolio earned per unit of risk. A higher Sharpe
ratio means better historical risk-adjusted performance. Like all these measures,
it is computed from a chosen historical window and is sensitive to that window.

## Important caveats

- MPT inputs (expected returns, volatilities, correlations) are **estimated from
  history** and are unstable — especially correlations, which can spike toward +1
  in a crisis exactly when diversification is most wanted.
- Mean-variance optimisation can produce extreme, concentrated weights that are
  fragile to small input changes; real portfolios usually add constraints.
- None of this forecasts returns. It is a framework for understanding the risk/
  return trade-off, not a guarantee.
