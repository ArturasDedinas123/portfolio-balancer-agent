# ETF & Index-Fund Primer for Long-Term Passive Investing

*Provenance: AI-drafted and author-reviewed — general, widely-known concepts, not transcribed from a specific external source. Externally-sourced reference material is in the `sourced/` folder (see `data/knowledge_sources.md`).*

*Educational material. Explains general concepts only — it is not personalised
financial advice and contains no predictions or specific fund recommendations.*

## What an index fund / ETF is

An **index fund** is a pooled investment that aims to track the performance of a
market index (for example, a broad world equity index) rather than trying to beat
it. An **ETF (exchange-traded fund)** is an index fund whose shares trade on a stock
exchange throughout the day, like a normal share. Both give an investor exposure to
many underlying securities through a single holding.

The strategy of tracking an index instead of picking individual winners is called
**passive investing**. Its appeal for long-term investors is low cost, broad
diversification, and simplicity, on the evidence that most active managers do not
consistently beat a low-cost index after fees.

## Diversification and why it matters

**Diversification** means spreading money across many holdings so that the failure
of any single company or sector has a limited effect on the whole portfolio. A
broad index fund holds hundreds or thousands of companies, so company-specific
("idiosyncratic") risk is largely diversified away. What remains is **market risk**
— the risk that the whole market falls — which diversification cannot remove.

Holding several funds that track overlapping indices does **not** add much
diversification: two world-equity trackers can hold almost the same companies. Real
diversification comes from genuinely different exposures (for example equities vs
bonds, or different regions).

## UCITS

**UCITS** (Undertakings for Collective Investment in Transferable Securities) is a
European regulatory framework for funds sold to retail investors. UCITS funds must
follow diversification and liquidity rules and publish standardised disclosures.
For European investors, UCITS ETFs are the common, regulated wrapper for passive
index exposure.

## TER — the total expense ratio

The **TER (total expense ratio)** is the annual running cost of holding a fund,
expressed as a percentage of assets (for example, 0.20% per year). It is deducted
gradually from the fund's value, not billed separately. Because passive returns are
driven mostly by the index, a lower TER directly improves the net return an investor
keeps over the long run. Cost is one of the few things an investor can control.

## Accumulating vs distributing share classes

The same index fund is often offered in two variants:

- **Accumulating (Acc):** dividends received from the underlying holdings are
  automatically **reinvested** inside the fund. The investor receives no cash
  payout; the reinvested income shows up as a higher fund price over time. This is
  convenient for long-term compounding and avoids having to reinvest manually.
- **Distributing (Dist):** dividends are **paid out** to the investor as cash,
  usually on a schedule. This suits investors who want income.

The choice can also have tax consequences that depend on the investor's country —
a reason the framework here always tells users to check their local tax rules
rather than assuming one answer.

## Replication method

How a fund actually tracks its index:

- **Physical replication:** the fund buys the underlying securities (either all of
  them — *full replication* — or a representative *sample*). Transparent and common.
- **Synthetic replication:** the fund uses a derivative (a swap) with a counterparty
  to deliver the index return. This can reduce tracking error but introduces
  **counterparty risk**.

## Tracking error

**Tracking error** measures how closely a fund follows its index. No fund tracks
perfectly: costs (the TER), cash drag, sampling, and taxes on dividends cause small
gaps. Lower tracking error means the fund more faithfully delivers the index return.

## Risk and return measures (historical, not predictive)

These are descriptions of **past** behaviour computed from historical prices. They
describe what *did* happen over a chosen window; they do not forecast the future.

- **Annualised return:** the average periodic return scaled to a yearly figure.
- **Volatility:** the standard deviation of returns, scaled to a yearly figure — a
  measure of how much returns fluctuated.
- **Sharpe ratio:** return earned above a risk-free rate per unit of volatility — a
  simple measure of historical risk-adjusted return.
- **Maximum drawdown:** the largest peak-to-trough fall over the window — a measure
  of the worst loss an investor would have lived through.
- **Correlation:** how two holdings moved together. Combining low-correlation assets
  is what makes a portfolio's overall volatility lower than the average of its parts.

## Limitations of historical backtesting

Any analysis built from past prices carries important caveats:

- **The past is not the future.** Historical return, volatility, and Sharpe figures
  can change completely in a different period; they are not guarantees.
- **Window sensitivity.** Results depend heavily on the start and end dates chosen.
  A 5-year window that excludes a crash will look very different from one that
  includes it.
- **Currency.** Comparing or combining funds quoted in different currencies mixes in
  exchange-rate movements; results assume a stated currency.
- **Survivorship and data gaps.** Some listings have short or patchy price history,
  which can bias backtests.
- **Assumptions matter.** Every number depends on the period, data frequency,
  risk-free rate, and rebalancing assumptions used — these should always be stated
  alongside the result.
