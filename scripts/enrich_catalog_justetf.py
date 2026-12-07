"""Offline generator: enrich the fund catalog with justETF data.

NOT part of the app runtime — a developer tool, run by hand. It pulls ETF metadata
(ISIN, TER, replication, distribution, currency) from **justETF** via the open-source
`justetf-scraping` library (free, no API key), resolves each fund to a Yahoo Finance
ticker that actually fetches, and writes an enriched STATIC catalog (`data/catalog.json`)
that the app loads automatically. The app itself never scrapes anything, so it
runs with only an OpenRouter key.

Why a bridge is needed: justETF is keyed by ISIN and exposes a base ticker (e.g. SXR8),
not a Yahoo symbol (SXR8.DE). `resolve_yahoo_symbol()` is that bridge — the part worth
proving (`--selftest`).

ToS note: `justetf-scraping` scrapes justETF directly; keep usage offline, personal, and
low-volume, and respect justETF's terms.

`justetf-scraping` is NOT an app dependency — install it only to run this tool:
    uv run --with "git+https://github.com/druzsan/justetf-scraping" \\
        python scripts/enrich_catalog_justetf.py --from-catalog

Usage:
    ... --from-catalog        # enrich the curated src/catalog.py funds -> data/catalog.json
    ... --query "MSCI World"  # discover + enrich funds matching a search -> data/catalog.json
    ... --selftest            # test the ISIN->Yahoo bridge only (no justETF)
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import logging
import os
import re
import sys
import time

logging.disable(logging.CRITICAL)  # quiet yfinance's own logging

_SUFFIX_PREFERENCE = [".DE", ".AS", ".L", ".MI", ".PA", ".SW", ".VI", ".F"]
_YH_SEARCH = "https://query2.finance.yahoo.com/v1/finance/search"
_UA = "Mozilla/5.0 (compatible; long-term-portfolio-balancer/0.2)"


# --- the ISIN -> Yahoo symbol bridge ---------------------------------------
def _verify_symbol(symbol: str) -> int:
    """Number of monthly closes Yahoo has for `symbol` (0 if it doesn't resolve)."""
    import yfinance as yf

    try:
        hist = yf.Ticker(symbol).history(period="2y", interval="1mo")
        if hist is None or hist.empty or "Close" not in hist:
            return 0
        return int(hist["Close"].dropna().shape[0])
    except Exception:
        return 0


def _yahoo_search_symbols(isin: str) -> list[str]:
    """Ask Yahoo's search endpoint for symbols matching an ISIN."""
    import requests

    try:
        resp = requests.get(
            _YH_SEARCH,
            params={"q": isin, "quotesCount": 10, "newsCount": 0},
            headers={"User-Agent": _UA},
            timeout=10,
        )
        resp.raise_for_status()
        return [q["symbol"] for q in resp.json().get("quotes", []) if q.get("symbol")]
    except Exception:
        return []


def resolve_yahoo_symbol(isin: str, base_ticker: str | None = None) -> str | None:
    """Resolve an ISIN (optionally a base ticker) to a Yahoo symbol that fetches.

    (1) Yahoo search by ISIN -> candidate symbols; (2) fall back to the base ticker +
    each preferred exchange suffix. Verify every candidate and pick the one on the most
    preferred exchange (ties broken by history length).
    """
    candidates = _yahoo_search_symbols(isin)
    if base_ticker:
        base = str(base_ticker).strip().upper().split(".")[0]
        candidates += [f"{base}{suf}" for suf in _SUFFIX_PREFERENCE]

    seen: set[str] = set()
    best: tuple[tuple[int, int], str] | None = None
    for sym in candidates:
        if sym in seen:
            continue
        seen.add(sym)
        months = _verify_symbol(sym)
        if months < 12:
            continue
        suffix_rank = next(
            (i for i, s in enumerate(_SUFFIX_PREFERENCE) if sym.endswith(s)), len(_SUFFIX_PREFERENCE)
        )
        key = (-suffix_rank, months)  # prefer canonical exchange, then more history
        if best is None or key > best[0]:
            best = (key, sym)
        time.sleep(0.2)  # be gentle with Yahoo
    return best[1] if best else None


# --- justETF source (justetf-scraping) -------------------------------------
def _load_overview():
    """Load the justETF fields used by the catalog into an ISIN-indexed DataFrame."""
    import pandas as pd

    try:
        from justetf_scraping.overview import load_raw_overview  # type: ignore[import-not-found]
    except ImportError:
        sys.exit(
            "justetf-scraping is not installed (it is not an app dependency). Run via:\n"
            '  uv run --with "git+https://github.com/druzsan/justetf-scraping" '
            "python scripts/enrich_catalog_justetf.py ..."
        )

    # The screener localizes inception dates. The app only needs fund metadata,
    # so select those fields before doing any conversions.
    overview = pd.DataFrame(load_raw_overview())
    if overview.empty:
        raise RuntimeError("justETF returned an empty ETF overview.")
    columns = {
        "isin": "isin",
        "ticker": "ticker",
        "name": "name",
        "strategy": "strategy",
        "domicileCountry": "domicile_country",
        "fundCurrency": "currency",
        "distributionPolicy": "dividends",
        "ter": "ter",
        "replicationMethod": "replication",
        "fundSize": "size",
    }
    overview = overview[list(columns)].rename(columns=columns).replace("-", None)
    for column in ("name", "domicile_country", "currency", "dividends", "replication"):
        overview[column] = overview[column].astype("string").str.replace("<br />", " ", regex=False)
    overview["currency"] = overview["currency"].str.removesuffix(" Hedged")
    overview["ter"] = pd.to_numeric(overview["ter"].astype("string").str.removesuffix("%"))
    overview["size"] = pd.to_numeric(overview["size"].astype("string").str.replace(",", ""))
    return overview.set_index("isin")


def _coerce(value):
    """pandas/NumPy scalar -> plain JSON-safe value (or None for NaN)."""
    import pandas as pd

    if isinstance(value, str):
        return value
    if value is None or pd.isna(value):
        return None
    return value.item() if hasattr(value, "item") else value


def _row_fields(isin, row) -> dict:
    """Enrichment fields we keep from a justETF overview row."""
    def get(*names):
        for name in names:
            if name in row:
                v = _coerce(row[name])
                if v is not None:
                    return v
        return None

    fields = {
        "isin": str(isin),
        "ter": get("ter", "total_expense_ratio"),
        "replication": get("replication"),
        "distribution": get("dividends", "distribution_policy", "distribution"),
        "currency": get("currency", "fund_currency"),
        "domicile": get("domicile_country", "domicile"),
        "size": get("size", "fund_size"),
    }
    return {k: v for k, v in fields.items() if v is not None}


def _infer_distribution(name: str) -> str | None:
    """Acc/Dist from the fund name (reliable: UCITS names carry '(Acc)' / '(Dist)')."""
    low = (name or "").lower()
    if "(acc)" in low or "accumulating" in low:
        return "Accumulating"
    if "(dist)" in low or "distributing" in low:
        return "Distributing"
    return None


def _norm_name(name) -> str:
    """Normalised fund core name (drops share class / currency / wrapper)."""
    s = str(name or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b(ucits|etf|usd|eur|gbp|chf|jpy|acc|dist|accumulating|distributing|hedged|1c|1d|dr)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _share_class(name) -> str:
    """'acc' / 'dist' / '' from a fund name, so matching respects the share class."""
    low = str(name or "").lower()
    if re.search(r"\(acc\)|\baccumulating\b|\bacc\b|\b1c\b", low):
        return "acc"
    if re.search(r"\(dist\)|\bdistributing\b|\bdist\b|\b1d\b", low):
        return "dist"
    return ""


def _name_key(name) -> str:
    """Share-class-aware name key — prevents Acc/Dist metadata leakage across lines."""
    return f"{_norm_name(name)}|{_share_class(name)}"


def _enrich_from_catalog(overview) -> list[dict]:
    """Enrich the curated funds: keep verified ticker/name/class, add justETF fields.

    Match a verified ISIN directly when the curated listing has one. For listings
    without an ISIN, try the base ticker and then a share-class-aware normalised
    name. The curated name stays authoritative for distribution.
    """
    from src.catalog import _FALLBACK_FUNDS

    ticker_col = overview["ticker"].astype(str).str.upper() if "ticker" in overview else None
    ov = overview.sort_values("size", ascending=False) if "size" in overview else overview
    name_index: dict[str, tuple] = {}
    for isin, row in ov.iterrows():
        key = _name_key(row.get("name"))
        if key and key not in name_index:  # ov sorted by size desc -> first = largest
            name_index[key] = (isin, row)

    records = []
    for fund in _FALLBACK_FUNDS:
        record = dict(fund)  # preserve structured tags (asset_class/region/sub_type)
        match = None
        verified_isin = fund.get("isin")
        if verified_isin is not None:
            if verified_isin in overview.index:
                match = (verified_isin, overview.loc[verified_isin])
        elif ticker_col is not None:
            hit = overview[ticker_col == fund["ticker"].split(".")[0].upper()]
            if len(hit):
                match = (hit.index[0], hit.iloc[0])
        if match is None and verified_isin is None:
            match = name_index.get(_name_key(fund["name"]))
        if match is not None:
            record.update(_row_fields(match[0], match[1]))
        # Curated name is authoritative for share class -> always set distribution from it.
        dist = _infer_distribution(fund["name"])
        if dist:
            record["distribution"] = dist
        records.append(record)
    return records


def _discover(overview, query: str, limit: int = 25) -> list[dict]:
    """Find funds whose name matches `query`, resolve their Yahoo ticker, enrich."""
    sub = overview[overview["name"].astype(str).str.contains(query, case=False, na=False)].head(limit)
    records = []
    for isin, row in sub.iterrows():
        yahoo = resolve_yahoo_symbol(isin, _coerce(row.get("ticker")))
        if not yahoo:
            continue
        record = {"ticker": yahoo, "name": _coerce(row.get("name")), "asset_class": str(_coerce(row.get("strategy")) or "ETF")}
        record.update(_row_fields(isin, row))
        dist = _infer_distribution(str(record.get("name") or ""))
        if dist and "distribution" not in record:
            record["distribution"] = dist
        records.append(record)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", help="justETF name search term (e.g. 'MSCI World')")
    parser.add_argument("--from-catalog", action="store_true", help="enrich existing src/catalog.py funds")
    parser.add_argument("--out", default="data/catalog.json")
    parser.add_argument("--selftest", action="store_true", help="test the ISIN->Yahoo bridge (no justETF)")
    args = parser.parse_args()

    if args.selftest:
        for isin, base in [("IE00BK5BQT80", "VWCE"), ("IE00B4L5Y983", "IWDA"), ("IE00B5BMR087", "CSPX")]:
            print(f"{isin} ({base}) -> {resolve_yahoo_symbol(isin, base)}")
        return

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    overview = _load_overview()
    print(f"justETF overview: {overview.shape[0]} ETFs, {overview.shape[1]} columns")

    if args.from_catalog:
        records = _enrich_from_catalog(overview)
    elif args.query:
        records = _discover(overview, args.query)
    else:
        sys.exit("Pass --from-catalog, --query, or --selftest.")

    usable = [r for r in records if r.get("ticker")]
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    # Wrapped shape with provenance. A bare list carried no record of WHEN it was
    # scraped, so nothing downstream could tell a two-week-old catalog from a
    # two-year-old one — a real hazard for a tool that tells people what to hold.
    # src.catalog._load_funds() still accepts the old bare-list form.
    payload = {
        "generated_at": _dt.datetime.now(_dt.UTC).date().isoformat(),
        "source": "justETF overview + curated ticker list",
        "funds": usable,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    enriched = sum(1 for r in usable if r.get("ter") is not None)
    print(f"Wrote {len(usable)} funds ({enriched} with justETF metadata) -> {args.out}")


if __name__ == "__main__":
    main()
