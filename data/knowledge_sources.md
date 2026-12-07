# Knowledge-base sources & attribution

The RAG knowledge base (`data/knowledge/`) mixes **author-curated notes** with
**externally-sourced reference material**. All content is **educational concepts only** —
no fabricated fund data and no live prices (numbers always come from the live market
tools, never the knowledge base). This file records the provenance and licence of every
document. Retrieved 2026-06-29.

## AI-drafted, author-reviewed notes (`data/knowledge/*.md`)

General, widely-known concepts written for this project (drafted with AI assistance,
reviewed by the author); **not transcribed from any specific external source**. Each
file carries a provenance note at the top.

| File | Topic |
| --- | --- |
| `etf_primer.md` | ETFs/index funds, TER, Acc/Dist, replication, tracking error, risk/return measures, backtesting limits |
| `mpt_diversification.md` | Modern Portfolio Theory, correlation/covariance, systematic vs idiosyncratic risk, efficient frontier, Sharpe |
| `rebalancing.md` | drift, calendar vs threshold strategies, costs and taxes |
| `ucits_mechanics.md` | domicile, withholding-tax drag, securities lending, currency |

## Externally-sourced documents (`data/knowledge/sourced/`)

Fetched offline by `scripts/fetch_knowledge.py` via official endpoints (MediaWiki
extracts API + plain HTTP) — **not** ad-hoc scraping. Each file also carries a source +
licence header. Re-fetch with `uv run python scripts/fetch_knowledge.py`.

### SEC / investor.gov — public domain (U.S. government work, 17 U.S.C. §105)

U.S. Securities and Exchange Commission, Office of Investor Education and Advocacy.
Public-domain content; the SEC is cited as the source as a matter of good practice.

| File | Source |
| --- | --- |
| `sourced/sec_exchange_traded_funds.md` | [Investor.gov — Exchange-Traded Funds (ETFs)](https://www.investor.gov/introduction-investing/investing-basics/investment-products/mutual-funds-and-exchange-traded-2) |
| `sourced/sec_index_funds.md` | [Investor.gov — Index Funds](https://www.investor.gov/introduction-investing/investing-basics/investment-products/mutual-funds-and-exchange-traded-4) |
| `sourced/sec_asset_allocation_diversification_rebalancing.md` | [Investor.gov — Beginners' Guide to Asset Allocation, Diversification, and Rebalancing](https://www.investor.gov/additional-resources/general-resources/publications-research/info-sheets/beginners-guide-asset) |

### Wikipedia — CC BY-SA 4.0

Text adapted (plain-text extracts) from Wikipedia, licensed under
[Creative Commons Attribution-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/).
Per the licence's ShareAlike term, these extracts and any adaptations of them remain
under CC BY-SA 4.0.

| File | Source article |
| --- | --- |
| `sourced/wikipedia_ucits.md` | [UCITS Directive 2009/65/EC](https://en.wikipedia.org/wiki/Undertakings_for_Collective_Investment_in_Transferable_Securities_Directive_2009) |
| `sourced/wikipedia_modern_portfolio_theory.md` | [Modern portfolio theory](https://en.wikipedia.org/wiki/Modern_portfolio_theory) |
| `sourced/wikipedia_diversification_finance.md` | [Diversification (finance)](https://en.wikipedia.org/wiki/Diversification_(finance)) |
| `sourced/wikipedia_sharpe_ratio.md` | [Sharpe ratio](https://en.wikipedia.org/wiki/Sharpe_ratio) |
| `sourced/wikipedia_tracking_error.md` | [Tracking error](https://en.wikipedia.org/wiki/Tracking_error) |
