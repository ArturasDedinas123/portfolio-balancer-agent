# UCITS ETF Mechanics: Domicile, Tax Drag, Lending & Currency

*Provenance: AI-drafted and author-reviewed — general, widely-known concepts, not transcribed from a specific external source. Externally-sourced reference material is in the `sourced/` folder (see `data/knowledge_sources.md`).*

*Educational material. General mechanics only — not tax or investment advice. Tax
outcomes depend entirely on the investor's country of residence; always check local
rules.*

## Fund domicile and why it matters

A UCITS ETF is legally **domiciled** in a particular country — most commonly
**Ireland (IE)** or **Luxembourg (LU)**, visible in the ISIN prefix (`IE…`, `LU…`).
Domicile affects the **withholding tax** the fund suffers on dividends from the
underlying holdings, which feeds into long-run performance. Domicile is a property
of the fund, separate from where it is *listed* or *quoted*.

## Withholding tax drag

When a fund receives dividends from foreign companies, the source country often
withholds a portion as tax before the fund receives it. The rate the fund actually
suffers depends on tax treaties between the fund's domicile and the source
countries. For funds holding large allocations to US equities, an Irish domicile
has historically benefited from a favourable US treaty rate, reducing the dividend
**tax drag** versus some other domiciles. This is a structural, historical cost
difference — not a prediction and not personalised advice.

## Replication and counterparty considerations

As covered in the primer, funds replicate an index **physically** (holding the
securities) or **synthetically** (via a swap). Two related mechanics:

- **Securities lending (physical funds):** many physical ETFs lend out some of
  their holdings to earn extra income, which can slightly reduce tracking
  difference. It introduces a small **counterparty risk** that the borrower
  defaults, usually mitigated by collateral.
- **Swap counterparty risk (synthetic funds):** synthetic ETFs rely on a swap
  counterparty to deliver the index return; if that counterparty fails, there is
  exposure, again typically collateralised. UCITS rules cap this exposure.

## Total cost is more than the TER

The headline **TER (total expense ratio)** is the main running cost, but the
*realised* gap between a fund and its index — the **tracking difference** — also
reflects:

- withholding tax drag (domicile-dependent),
- securities-lending income (can offset costs),
- transaction and rebalancing costs inside the fund,
- index-licensing and other fees.

Two funds tracking the same index with the same TER can still show different
tracking difference because of these factors.

## Currency: quotation vs exposure

Two distinct ideas often confused:

- **Quotation (trading) currency:** the currency a listing trades in (e.g. the same
  fund may be quoted in EUR on Xetra and in GBP in London). This affects the price
  you see, not your underlying risk.
- **Underlying exposure currency:** the currencies of the assets the fund holds
  (e.g. a world-equity fund holds mostly USD-denominated companies). This is the
  real currency risk; it is **not** removed by buying the EUR-quoted line.
- **Currency hedging:** some share classes hedge the underlying currency exposure
  back to a base currency, at a cost. Unhedged broad-equity funds carry the
  underlying currency movements.

When comparing or combining funds quoted in different currencies, the comparison
mixes in exchange-rate movements — an assumption that should always be stated
alongside any historical figures.
