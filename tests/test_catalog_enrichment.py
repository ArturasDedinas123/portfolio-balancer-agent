import pandas as pd
import pytest

from scripts.enrich_catalog_justetf import _enrich_from_catalog


@pytest.mark.parametrize("verified_row_present", [True, False])
def test_isac_enrichment_uses_verified_isin(verified_row_present: bool):
    rows = [
        {
            "isin": "IE00B3YLTY66",
            "ticker": "ISAC",
            "name": "SPDR MSCI ACWI IMI UCITS ETF (Acc)",
            "ter": 0.17,
        },
    ]
    if verified_row_present:
        rows.append(
            {
                "isin": "IE00B6R52259",
                "ticker": "IUSQ",
                "name": "iShares MSCI All Country World UCITS ETF USD (Acc)",
                "ter": 0.20,
            },
        )
    overview = pd.DataFrame(rows).set_index("isin")

    fund = next(fund for fund in _enrich_from_catalog(overview) if fund["ticker"] == "ISAC.L")

    assert fund["isin"] == "IE00B6R52259"
    assert fund.get("ter") == (0.20 if verified_row_present else None)
