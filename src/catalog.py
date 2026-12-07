"""Curated, structured example funds the assistant can suggest.

Well-known UCITS ETFs offered as starting points. The tools accept ANY valid Yahoo
Finance ticker; this curated set gives users somewhere to start, powers the sidebar
picker, and carries **structured diversification tags** so the assistant can reason
about diversification (asset class / region / sub-type). Curated so that every
(asset class, region) combination offered in the UI has at least ~3 choices.

Schema per fund:
  ticker     Yahoo symbol (verified to resolve; European listings carry a suffix)
  name       fund name
  isin       optional verified share-class identifier for catalog enrichment
  asset_class  Equity | Bond | Commodity
  region     Global | Developed World | United States | Europe | United Kingdom |
             Emerging Markets | Japan | Asia-Pacific
  sub_type   equity style (Large cap, Small cap, Value, Quality, Momentum, Dividend,
             Technology, ...) | bond type (Government, Corporate, Aggregate,
             Inflation-linked, High yield, Local currency) | commodity (Gold, ...)

The app reads `data/catalog.json` (justETF-enriched: + isin/ter/replication/
distribution/domicile) if present, else this verified fallback. Regenerate the
enriched file with scripts/enrich_catalog_justetf.py. Never add unverified tickers.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

_log = logging.getLogger(__name__)

_FALLBACK_FUNDS = [
    # ===== EQUITY =====
    # Global all-world
    {"ticker": "VWCE.DE", "name": "Vanguard FTSE All-World UCITS ETF (Acc)", "asset_class": "Equity", "region": "Global", "sub_type": "Large/Mid cap"},
    {"ticker": "VWRL.L", "name": "Vanguard FTSE All-World UCITS ETF (Dist)", "asset_class": "Equity", "region": "Global", "sub_type": "Large/Mid cap"},
    {"ticker": "VWRP.L", "name": "Vanguard FTSE All-World UCITS ETF (Acc)", "asset_class": "Equity", "region": "Global", "sub_type": "Large/Mid cap"},
    {"ticker": "SPYI.DE", "name": "SPDR MSCI ACWI IMI UCITS ETF (Acc)", "asset_class": "Equity", "region": "Global", "sub_type": "Large/Mid/Small cap"},
    {"ticker": "ISAC.L", "name": "iShares MSCI ACWI UCITS ETF (Acc)", "isin": "IE00B6R52259", "asset_class": "Equity", "region": "Global", "sub_type": "Large/Mid cap"},
    {"ticker": "VHYL.L", "name": "Vanguard FTSE All-World High Dividend Yield UCITS ETF (Dist)", "asset_class": "Equity", "region": "Global", "sub_type": "Dividend"},
    {"ticker": "ISPA.DE", "name": "iShares STOXX Global Select Dividend 100 UCITS ETF (Dist)", "asset_class": "Equity", "region": "Global", "sub_type": "Dividend"},
    # Developed World
    {"ticker": "IWDA.AS", "name": "iShares Core MSCI World UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Large/Mid cap"},
    {"ticker": "EUNL.DE", "name": "iShares Core MSCI World UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Large/Mid cap"},
    {"ticker": "SWDA.L", "name": "iShares Core MSCI World UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Large/Mid cap"},
    {"ticker": "XDWD.DE", "name": "Xtrackers MSCI World UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Large/Mid cap"},
    {"ticker": "VEVE.L", "name": "Vanguard FTSE Developed World UCITS ETF (Dist)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Large/Mid cap"},
    {"ticker": "SWRD.L", "name": "SPDR MSCI World UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Large/Mid cap"},
    {"ticker": "IWRD.L", "name": "SPDR MSCI World UCITS ETF (Dist)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Large/Mid cap"},
    {"ticker": "WSML.L", "name": "iShares MSCI World Small Cap UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Small cap"},
    {"ticker": "IUSN.DE", "name": "iShares MSCI World Small Cap UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Small cap"},
    {"ticker": "ZPRS.DE", "name": "SPDR MSCI World Small Cap UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Small cap"},
    {"ticker": "IWVL.L", "name": "iShares Edge MSCI World Value Factor UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Value"},
    {"ticker": "IWQU.L", "name": "iShares Edge MSCI World Quality Factor UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Quality"},
    {"ticker": "IWMO.L", "name": "iShares Edge MSCI World Momentum Factor UCITS ETF (Acc)", "asset_class": "Equity", "region": "Developed World", "sub_type": "Momentum"},
    # United States
    {"ticker": "SXR8.DE", "name": "iShares Core S&P 500 UCITS ETF (Acc)", "asset_class": "Equity", "region": "United States", "sub_type": "Large cap"},
    {"ticker": "CSPX.L", "name": "iShares Core S&P 500 UCITS ETF (Acc)", "asset_class": "Equity", "region": "United States", "sub_type": "Large cap"},
    {"ticker": "IUSA.L", "name": "iShares Core S&P 500 UCITS ETF (Dist)", "asset_class": "Equity", "region": "United States", "sub_type": "Large cap"},
    {"ticker": "VUSA.L", "name": "Vanguard S&P 500 UCITS ETF (Dist)", "asset_class": "Equity", "region": "United States", "sub_type": "Large cap"},
    {"ticker": "VUAA.DE", "name": "Vanguard S&P 500 UCITS ETF (Acc)", "asset_class": "Equity", "region": "United States", "sub_type": "Large cap"},
    {"ticker": "VUAA.L", "name": "Vanguard S&P 500 UCITS ETF (Acc)", "asset_class": "Equity", "region": "United States", "sub_type": "Large cap"},
    {"ticker": "SPXP.L", "name": "Invesco S&P 500 UCITS ETF (Acc)", "asset_class": "Equity", "region": "United States", "sub_type": "Large cap"},
    {"ticker": "EQQQ.DE", "name": "Invesco EQQQ Nasdaq-100 UCITS ETF (Dist)", "asset_class": "Equity", "region": "United States", "sub_type": "Technology"},
    {"ticker": "EQQQ.L", "name": "Invesco EQQQ Nasdaq-100 UCITS ETF (Dist)", "asset_class": "Equity", "region": "United States", "sub_type": "Technology"},
    {"ticker": "SXRV.DE", "name": "iShares Nasdaq 100 UCITS ETF (Acc)", "asset_class": "Equity", "region": "United States", "sub_type": "Technology"},
    {"ticker": "CNX1.L", "name": "iShares Nasdaq 100 UCITS ETF (Acc)", "asset_class": "Equity", "region": "United States", "sub_type": "Technology"},
    # Europe
    {"ticker": "MEUD.PA", "name": "Amundi Stoxx Europe 600 UCITS ETF (Acc)", "asset_class": "Equity", "region": "Europe", "sub_type": "Large/Mid cap"},
    {"ticker": "EXSA.DE", "name": "iShares STOXX Europe 600 UCITS ETF (Dist)", "asset_class": "Equity", "region": "Europe", "sub_type": "Large/Mid cap"},
    {"ticker": "VERX.L", "name": "Vanguard FTSE Developed Europe ex-UK UCITS ETF (Dist)", "asset_class": "Equity", "region": "Europe", "sub_type": "Large/Mid cap"},
    {"ticker": "VEUR.L", "name": "Vanguard FTSE Developed Europe UCITS ETF (Dist)", "asset_class": "Equity", "region": "Europe", "sub_type": "Large/Mid cap"},
    {"ticker": "IMEU.L", "name": "iShares MSCI Europe UCITS ETF (Dist)", "asset_class": "Equity", "region": "Europe", "sub_type": "Large/Mid cap"},
    {"ticker": "EUNK.DE", "name": "iShares Core MSCI Europe UCITS ETF (Acc)", "asset_class": "Equity", "region": "Europe", "sub_type": "Large/Mid cap"},
    {"ticker": "EUE.L", "name": "iShares Core EURO STOXX 50 UCITS ETF (Dist)", "asset_class": "Equity", "region": "Europe", "sub_type": "Large cap"},
    {"ticker": "SXRT.DE", "name": "iShares Core EURO STOXX 50 UCITS ETF (Acc)", "asset_class": "Equity", "region": "Europe", "sub_type": "Large cap"},
    # United Kingdom
    {"ticker": "VUKE.L", "name": "Vanguard FTSE 100 UCITS ETF (Dist)", "asset_class": "Equity", "region": "United Kingdom", "sub_type": "Large cap"},
    {"ticker": "ISF.L", "name": "iShares Core FTSE 100 UCITS ETF (Dist)", "asset_class": "Equity", "region": "United Kingdom", "sub_type": "Large cap"},
    {"ticker": "FTAL.L", "name": "iShares Core FTSE 100 UCITS ETF (Acc)", "asset_class": "Equity", "region": "United Kingdom", "sub_type": "Large cap"},
    {"ticker": "VMID.L", "name": "Vanguard FTSE 250 UCITS ETF (Dist)", "asset_class": "Equity", "region": "United Kingdom", "sub_type": "Mid cap"},
    {"ticker": "MIDD.L", "name": "iShares FTSE 250 UCITS ETF (Dist)", "asset_class": "Equity", "region": "United Kingdom", "sub_type": "Mid cap"},
    {"ticker": "IUKD.L", "name": "iShares UK Dividend UCITS ETF (Dist)", "asset_class": "Equity", "region": "United Kingdom", "sub_type": "Dividend"},
    # Emerging Markets
    {"ticker": "EIMI.L", "name": "iShares Core MSCI EM IMI UCITS ETF (Acc)", "asset_class": "Equity", "region": "Emerging Markets", "sub_type": "Large/Mid cap"},
    {"ticker": "IS3N.DE", "name": "iShares Core MSCI EM IMI UCITS ETF (Acc)", "asset_class": "Equity", "region": "Emerging Markets", "sub_type": "Large/Mid cap"},
    {"ticker": "VFEM.L", "name": "Vanguard FTSE Emerging Markets UCITS ETF (Dist)", "asset_class": "Equity", "region": "Emerging Markets", "sub_type": "Large/Mid cap"},
    {"ticker": "XMME.DE", "name": "Xtrackers MSCI Emerging Markets UCITS ETF (Acc)", "asset_class": "Equity", "region": "Emerging Markets", "sub_type": "Large/Mid cap"},
    # Japan
    {"ticker": "IJPN.L", "name": "iShares MSCI Japan UCITS ETF (Dist)", "asset_class": "Equity", "region": "Japan", "sub_type": "Large/Mid cap"},
    {"ticker": "SJPA.L", "name": "iShares Core MSCI Japan IMI UCITS ETF (Acc)", "asset_class": "Equity", "region": "Japan", "sub_type": "Large/Mid cap"},
    {"ticker": "SJPY.L", "name": "iShares Core MSCI Japan IMI UCITS ETF (Dist)", "asset_class": "Equity", "region": "Japan", "sub_type": "Large/Mid cap"},
    {"ticker": "VJPN.L", "name": "Vanguard FTSE Japan UCITS ETF (Dist)", "asset_class": "Equity", "region": "Japan", "sub_type": "Large/Mid cap"},
    {"ticker": "HMJP.L", "name": "HSBC MSCI Japan UCITS ETF (Dist)", "asset_class": "Equity", "region": "Japan", "sub_type": "Large/Mid cap"},
    {"ticker": "LCJP.L", "name": "Amundi Core MSCI Japan UCITS ETF (Acc)", "asset_class": "Equity", "region": "Japan", "sub_type": "Large/Mid cap"},
    # Asia-Pacific
    {"ticker": "CPXJ.L", "name": "iShares Core MSCI Pacific ex-Japan UCITS ETF (Acc)", "asset_class": "Equity", "region": "Asia-Pacific", "sub_type": "Large/Mid cap"},
    {"ticker": "VAPX.L", "name": "Vanguard FTSE Developed Asia Pacific ex-Japan UCITS ETF (Dist)", "asset_class": "Equity", "region": "Asia-Pacific", "sub_type": "Large/Mid cap"},
    {"ticker": "IFFF.L", "name": "iShares MSCI AC Far East ex-Japan UCITS ETF (Dist)", "asset_class": "Equity", "region": "Asia-Pacific", "sub_type": "Large/Mid cap"},
    {"ticker": "IAPD.L", "name": "iShares Asia Pacific Dividend UCITS ETF (Dist)", "asset_class": "Equity", "region": "Asia-Pacific", "sub_type": "Dividend"},

    # ===== BOND =====
    # Global
    {"ticker": "AGGG.L", "name": "iShares Core Global Aggregate Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Global", "sub_type": "Aggregate"},
    {"ticker": "VAGS.L", "name": "Vanguard Global Aggregate Bond UCITS ETF GBP Hedged (Acc)", "asset_class": "Bond", "region": "Global", "sub_type": "Aggregate"},
    {"ticker": "AGGU.L", "name": "iShares Core Global Aggregate Bond UCITS ETF USD Hedged (Acc)", "asset_class": "Bond", "region": "Global", "sub_type": "Aggregate"},
    {"ticker": "IGLO.L", "name": "iShares Global Government Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Global", "sub_type": "Government"},
    {"ticker": "CRPS.L", "name": "iShares Global Corporate Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Global", "sub_type": "Corporate"},
    # Europe (incl. Eurozone government/corporate)
    {"ticker": "IEGA.L", "name": "iShares Core Euro Government Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Europe", "sub_type": "Government"},
    {"ticker": "EUNA.DE", "name": "iShares Core Euro Government Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Europe", "sub_type": "Government"},
    {"ticker": "IEAC.L", "name": "iShares Core Euro Corporate Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Europe", "sub_type": "Corporate"},
    {"ticker": "IBCI.DE", "name": "iShares Euro Inflation Linked Govt Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Europe", "sub_type": "Inflation-linked"},
    {"ticker": "IHYG.L", "name": "iShares Euro High Yield Corporate Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Europe", "sub_type": "High yield"},
    {"ticker": "VGEA.DE", "name": "Vanguard EUR Eurozone Government Bond UCITS ETF (Acc)", "asset_class": "Bond", "region": "Europe", "sub_type": "Government"},
    # United Kingdom
    {"ticker": "IGLT.L", "name": "iShares Core UK Gilts UCITS ETF (Dist)", "asset_class": "Bond", "region": "United Kingdom", "sub_type": "Government"},
    {"ticker": "VGOV.L", "name": "Vanguard UK Gilt UCITS ETF (Dist)", "asset_class": "Bond", "region": "United Kingdom", "sub_type": "Government"},
    {"ticker": "IGLS.L", "name": "iShares GBP Gilts 0-5yr UCITS ETF (Dist)", "asset_class": "Bond", "region": "United Kingdom", "sub_type": "Government"},
    {"ticker": "SLXX.L", "name": "iShares Core GBP Corporate Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "United Kingdom", "sub_type": "Corporate"},
    {"ticker": "INXG.L", "name": "iShares GBP Index-Linked Gilts UCITS ETF (Dist)", "asset_class": "Bond", "region": "United Kingdom", "sub_type": "Inflation-linked"},
    # United States
    {"ticker": "IBTM.L", "name": "iShares $ Treasury Bond 7-10yr UCITS ETF (Dist)", "asset_class": "Bond", "region": "United States", "sub_type": "Government"},
    {"ticker": "IDTL.L", "name": "iShares $ Treasury Bond 20+yr UCITS ETF (Dist)", "asset_class": "Bond", "region": "United States", "sub_type": "Government"},
    {"ticker": "LQDE.L", "name": "iShares $ Corporate Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "United States", "sub_type": "Corporate"},
    {"ticker": "ITPS.L", "name": "iShares $ TIPS UCITS ETF (Dist)", "asset_class": "Bond", "region": "United States", "sub_type": "Inflation-linked"},
    {"ticker": "IDTP.L", "name": "iShares $ TIPS UCITS ETF (Acc)", "asset_class": "Bond", "region": "United States", "sub_type": "Inflation-linked"},
    {"ticker": "SHYU.L", "name": "iShares $ High Yield Corporate Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "United States", "sub_type": "High yield"},
    # Emerging Markets
    {"ticker": "SEMB.L", "name": "iShares J.P. Morgan $ EM Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Emerging Markets", "sub_type": "Government"},
    {"ticker": "IEMB.L", "name": "iShares J.P. Morgan $ EM Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Emerging Markets", "sub_type": "Government"},
    {"ticker": "IEML.L", "name": "iShares J.P. Morgan EM Local Government Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Emerging Markets", "sub_type": "Local currency"},
    {"ticker": "SEML.L", "name": "iShares J.P. Morgan EM Local Government Bond UCITS ETF (Acc)", "asset_class": "Bond", "region": "Emerging Markets", "sub_type": "Local currency"},
    {"ticker": "EMCR.L", "name": "iShares EM Corporate Bond UCITS ETF (Dist)", "asset_class": "Bond", "region": "Emerging Markets", "sub_type": "Corporate"},

    # ===== COMMODITY =====
    {"ticker": "SGLN.L", "name": "iShares Physical Gold ETC", "asset_class": "Commodity", "region": "Global", "sub_type": "Gold"},
    {"ticker": "4GLD.DE", "name": "Xetra-Gold ETC", "asset_class": "Commodity", "region": "Global", "sub_type": "Gold"},
    {"ticker": "SSLN.L", "name": "iShares Physical Silver ETC", "asset_class": "Commodity", "region": "Global", "sub_type": "Silver"},
    {"ticker": "ICOM.L", "name": "iShares Diversified Commodity Swap UCITS ETF (Acc)", "asset_class": "Commodity", "region": "Global", "sub_type": "Broad commodity"},
    {"ticker": "CMOD.L", "name": "Invesco Bloomberg Commodity UCITS ETF (Acc)", "asset_class": "Commodity", "region": "Global", "sub_type": "Broad commodity"},
]

# Written by scripts/enrich_catalog_justetf.py (committed); justETF-enriched.
_GENERATED_CATALOG = Path(__file__).resolve().parent.parent / "data" / "catalog.json"


CATALOG_GENERATED_AT: str | None = None


def _load_funds() -> list[dict]:
    """Use the generated (justETF-enriched) catalog if present, else the fallback set.

    Accepts both shapes: a bare list (the original) and `{"generated_at": ..., "funds":
    [...]}` (what the enrichment script writes now). Falling back is LOUD — it silently
    swaps the fund universe for a different one, which is not something to discover later
    by wondering why a fund disappeared.
    """
    global CATALOG_GENERATED_AT
    if _GENERATED_CATALOG.exists():
        try:
            data = json.loads(_GENERATED_CATALOG.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                CATALOG_GENERATED_AT = data.get("generated_at")
                data = data.get("funds", [])
            funds = [f for f in data if f.get("ticker") and f.get("name")]
            if funds:
                return funds
            _log.warning(
                "%s contained no usable funds; falling back to the %d curated funds",
                _GENERATED_CATALOG.name, len(_FALLBACK_FUNDS),
            )
        except Exception as exc:
            _log.warning(
                "could not read %s (%s); falling back to the %d curated funds",
                _GENERATED_CATALOG.name, exc, len(_FALLBACK_FUNDS),
            )
    else:
        _log.info("no generated catalog; using the %d curated funds", len(_FALLBACK_FUNDS))
    return _FALLBACK_FUNDS


# What the app actually uses (enriched file if generated, else the curated fallback).
EXAMPLE_FUNDS = _load_funds()


def _group_by(field: str) -> dict:
    grouped: dict[str, list] = {}
    for fund in EXAMPLE_FUNDS:
        grouped.setdefault(fund.get(field, "Other"), []).append(fund)
    return grouped


def funds_by_class() -> dict:
    """Group funds by asset class (preserves listing order)."""
    return _group_by("asset_class")


def funds_by_region() -> dict:
    """Group funds by geographical region."""
    return _group_by("region")


def list_example_funds(asset_class: str | None = None, region: str | None = None) -> dict:
    """Curated funds with diversification tags, optionally filtered.

    Filtering exists because asking for "a European equity ETF" and getting the whole
    catalog invited the model to pick from memory instead — it once answered with a real
    ticker from the wrong asset class, which the allocation tool then had to reject.
    A filtered call answers the question directly.
    """
    by_ac = funds_by_class()
    if asset_class:
        wanted = asset_class.strip().lower()
        by_ac = {k: v for k, v in by_ac.items() if k.lower() == wanted}
    if region:
        wanted_region = region.strip().lower()
        by_ac = {k: [f for f in v if str(f.get("region", "")).lower() == wanted_region]
                 for k, v in by_ac.items()}
        by_ac = {k: v for k, v in by_ac.items() if v}
    grouped = {
        asset_class: [
            {"ticker": f["ticker"], "name": f["name"], "region": f.get("region"), "sub_type": f.get("sub_type")}
            for f in funds
        ]
        for asset_class, funds in by_ac.items()
    }
    regions_by_asset_class = {
        asset_class: sorted({str(f["region"]) for f in funds if f.get("region")})
        for asset_class, funds in by_ac.items()
    }
    return {
        "note": (
            "Examples / starting points across asset classes, regions and sub-types — "
            "useful for thinking about diversification. The sidebar filters by asset "
            "class then region. You can query ANY Yahoo ticker (European listings need "
            "a suffix, e.g. .DE, .AS, .L, .PA)."
        ),
        # Count of what is RETURNED. Reporting the whole catalog beside a filtered list
        # invites the model to say "91 funds" while showing nine.
        "count": sum(len(v) for v in grouped.values()),
        "catalog_total": len(EXAMPLE_FUNDS),
        # Explicit filter vocabulary so the model can answer "what can I filter by?".
        "asset_classes": list(by_ac),
        "regions": sorted({str(f["region"]) for f in EXAMPLE_FUNDS if f.get("region")}),
        "regions_by_asset_class": regions_by_asset_class,
        "by_asset_class": grouped,
    }
