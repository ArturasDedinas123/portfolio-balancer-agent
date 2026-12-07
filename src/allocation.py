"""Deterministic allocation and rebalancing.

This module is why the app can call itself a balancer. Everything here is arithmetic over
the versioned policy in `policy.py` and the curated catalog — no LLM, no historical-return
optimisation, no fund ranking. The model's job is to gather the profile and explain the
result, never to produce the numbers.

Scope is deliberately narrow (see `policy.py`): two sleeves, long horizons only, one
disclosed rebalancing rule. Anything wider would be an opinion wearing a function
signature.
"""

from __future__ import annotations

from src.catalog import CATALOG_GENERATED_AT, _load_funds
#: Imported from the analyser rather than redeclared. Two independent copies meant the
#: build-time contract enforced one number while analyze_portfolio enforced another, so a
#: change to either would silently reopen the gap this check exists to close.
from src.tools import _MAX_HOLDINGS
from src.policy import (
    ASSUMPTIONS,
    ASSUMPTIONS_DETAIL,
    POLICY_VERSION,
    BOND,
    EQUITY,
    REBALANCE_REVIEW,
    REBALANCE_TRIGGER_PP,
    InvestorProfile,
    PolicyError,
    RiskBand,
    policy_row,
    target_weights,
)



def _classify(ticker: str) -> str | None:
    """Asset class for a catalog ticker, or None if we cannot classify it honestly.

    The allocation tool accepts *only* curated-catalog tickers — unlike the historical
    metric tools, which accept any valid Yahoo symbol. Two different contracts: we can
    fetch prices for anything, but we cannot say what sleeve an arbitrary fund belongs to.
    """
    upper = ticker.strip().upper()
    for fund in _load_funds():
        if fund["ticker"].upper() == upper:
            return fund.get("asset_class")
    return None


#: How many candidate funds to offer per sleeve. A shortlist, not the whole catalog.
CANDIDATES_PER_SLEEVE = 4

#: Smallest holding worth owning, in percent. Below this a position adds trading cost,
#: rebalancing effort and mental overhead for a diversification benefit that rounds to
#: nothing — four funds across a 5% bond sleeve is 1.25% each (BUGS.md BUG-7). Another
#: app-authored judgement, so it is disclosed alongside the allocation table rather than
#: applied quietly.
MIN_HOLDING_PCT = 5.0

#: Regions ordered broadest first. A single all-world fund is the canonical implementation
#: of a long-term passive equity sleeve, so it must lead; single-country slices come last.
#: Disclosed in the tool's assumptions — it is an editorial ordering, not a fact.
_REGION_BREADTH = (
    "Global",
    "Developed World",
    "Emerging Markets",
    "Asia-Pacific",
    "United States",
    "Europe",
    "United Kingdom",
    "Japan",
)


#: How defensive a bond is, lowest first. The bond sleeve exists to reduce portfolio risk,
#: so ordering it by geography — as the equity sleeve is — surfaced US high yield and EM
#: debt as candidates for the defensive half of a risk-managed split (BUGS.md BUG-4).
#: High yield correlates with equities; offering it as ballast misrepresents the sleeve.
#: Note sub_type alone is insufficient: SEMB.L is labelled "Government" but is Emerging
#: Markets debt, which carries credit risk whatever the label says.
_BOND_DEFENSIVENESS = {
    "Aggregate": 0,          # broad investment-grade — the canonical single-fund sleeve
    "Government": 1,
    "Inflation-linked": 2,
    "Corporate": 3,          # investment-grade credit
    "High yield": 5,
    "Local currency": 5,
}
_CREDIT_RISKY_REGIONS = {"Emerging Markets"}


def _bond_defensiveness(fund: dict) -> int:
    rank = _BOND_DEFENSIVENESS.get(fund.get("sub_type"), 4)
    if fund.get("region") in _CREDIT_RISKY_REGIONS:
        rank = max(rank, 4)  # EM government debt is not ballast, whatever its sub_type
    return rank


def _candidates(asset_class: str, limit: int = CANDIDATES_PER_SLEEVE) -> list[dict]:
    """Catalog funds that could implement a sleeve: broadest region first, largest fund within.

    Returned by the tool so the model never has to recall a ticker — the whole reason a
    weaker model invented `IB01.DE`. Funds without justETF enrichment (20 of the 91 have
    no TER) sort last: a candidate whose cost we cannot state is a poor recommendation
    for a passive-investing tool, where TER is the headline number.

    **Breadth orders the regions; fund size picks the fund within each.** Three orderings
    were tried:

    1. Cheapest TER first — returned four US equity funds, three of them the same iShares
       Core S&P 500 listed on different exchanges.
    2. Dedupe by region, keep price order — offered US, UK, Europe and Japan and no global
       fund at all, which for a long-term passive portfolio is the one answer that should
       always be present.
    3. Pure fund size (liquidity) — leads with the S&P 500 at ~EUR 129bn, three times the
       largest all-world fund. Liquidity does NOT track breadth in this catalog, so sorting
       by it alone recreates problem 2.

    So breadth orders the regions, and **size** — not TER — chooses within a region. Size
    is the better within-region criterion for a long-term holder: a cheap but tiny fund
    carries closure risk, and a forced liquidation is a worse outcome than a few basis
    points of fee. Note justETF reports size per FUND, not per listing, so it proxies fund
    liquidity rather than the spread on any one exchange line.
    """
    funds = [f for f in _load_funds() if f.get("asset_class") == asset_class]

    def rank(fund: dict) -> tuple:
        region = fund.get("region") or "Other"
        breadth = _REGION_BREADTH.index(region) if region in _REGION_BREADTH else len(_REGION_BREADTH)
        # Bonds lead on defensiveness, equities on breadth — the sleeves do different jobs.
        primary = _bond_defensiveness(fund) if asset_class == BOND else 0
        # Larger first; unknown size sorts last, as does a missing TER.
        return (primary, breadth, fund.get("size") is None, -(fund.get("size") or 0), fund.get("ter") or 0.0)

    funds.sort(key=rank)

    seen_regions: set[str] = set()
    deduped = []
    for f in funds:
        region = f.get("region") or "Other"
        if region in seen_regions:
            continue
        seen_regions.add(region)
        deduped.append(f)
    funds = deduped

    return [
        {
            "ticker": f["ticker"],
            "name": f["name"],
            "ter_pct": f.get("ter"),
            "currency": f.get("currency"),
            "region": f.get("region"),
            "sub_type": f.get("sub_type"),
        }
        for f in funds[:limit]
    ]


def _fit_to_minimum(sleeve_pct: float, tickers: list[str]) -> tuple[list[str], list[str]]:
    """Trim a sleeve's funds until each holding clears `MIN_HOLDING_PCT`.

    Returns (kept, dropped). Keeps the highest-ranked funds, since the caller passes them
    in preference order. Never returns an empty sleeve: the narrowest sleeve this policy
    produces is 5%, which is exactly one holding at the minimum.
    """
    if not tickers:
        return [], []
    affordable = max(1, int(sleeve_pct // MIN_HOLDING_PCT))
    if affordable >= len(tickers):
        return list(tickers), []
    return list(tickers[:affordable]), list(tickers[affordable:])


def _even_split(sleeve_pct: float, tickers: list[str]) -> list[float]:
    """Split a sleeve's weight evenly, giving any rounding remainder to the first fund.

    Even weighting is a *choice*, not a derivation — the corpus supports diversifying
    within a sleeve, not any particular split. It is disclosed for that reason. The
    remainder handling exists so the total is exactly 100.0 rather than 99.99, which
    would look like a defect to anyone checking the arithmetic.
    """
    if not tickers:
        return []
    each = round(sleeve_pct / len(tickers), 2)
    weights = [each] * len(tickers)
    weights[0] = round(sleeve_pct - each * (len(tickers) - 1), 2)
    return weights


def build_portfolio(
    horizon_years: int,
    risk_band: str,
    equity_tickers: list[str] | None = None,
    bond_tickers: list[str] | None = None,
) -> dict:
    """Turn a profile into an actual portfolio: named funds with weights that sum to 100.

    Exists because `propose_allocation` stops at the sleeve split, and the model filled the
    remaining gap by improvising per-fund weights and feeding them to `analyze_portfolio` —
    so every figure in the resulting table rested on inputs no tool produced (BUGS.md
    BUG-2). Same failure class as inventing a ticker: the model completing what the tool
    left unfinished.

    Defaults to one fund per sleeve — the top candidate, which is the broadest and largest
    in each. That is the canonical passive answer and keeps the default honest. Naming
    funds splits that sleeve evenly between them.
    """
    targets = propose_allocation(horizon_years, risk_band)
    if "error" in targets:
        return targets

    chosen: dict[str, list[str]] = {}
    for sleeve, supplied in ((EQUITY, equity_tickers), (BOND, bond_tickers)):
        if supplied:
            cleaned = [t.strip().upper() for t in supplied]
            if len(set(cleaned)) != len(cleaned):
                return {"error": f"Duplicate tickers in the {sleeve.lower()} sleeve."}
            for ticker in cleaned:
                actual = _classify(ticker)
                if actual is None:
                    return {
                        "error": f"{ticker} is not in the fund catalog, so it cannot be "
                        "placed in a sleeve. Pick from the candidate funds."
                    }
                if actual != sleeve:
                    return {
                        "error": f"{ticker} is {actual}, not {sleeve} — it cannot implement "
                        f"the {sleeve.lower()} sleeve."
                    }
            chosen[sleeve] = cleaned
        else:
            candidates = _candidates(sleeve, limit=1)
            if not candidates:
                return {"error": f"No catalog funds available for the {sleeve.lower()} sleeve."}
            chosen[sleeve] = [candidates[0]["ticker"]]

    by_ticker = {f["ticker"]: f for f in _load_funds()}
    holdings = []
    dropped: dict[str, list[str]] = {}
    for sleeve, tickers in chosen.items():
        sleeve_pct = targets["target_weights_pct"][sleeve]
        tickers, too_small = _fit_to_minimum(sleeve_pct, tickers)
        if too_small:
            # Say so. Quietly ignoring funds the user asked for is the same class of defect
            # as inventing a reason one was excluded (BUG-5).
            dropped[sleeve] = too_small
        for ticker, weight in zip(tickers, _even_split(sleeve_pct, tickers), strict=True):
            fund = by_ticker.get(ticker, {})
            holdings.append(
                {
                    "ticker": ticker,
                    "name": fund.get("name"),
                    "sleeve": sleeve,
                    "weight_pct": weight,
                    "ter_pct": fund.get("ter"),
                }
            )

    # The downstream analyser caps holdings, and trimming is per sleeve, so two sleeves
    # that each fit could still combine into a portfolio it refuses. A build that cannot be
    # analysed is not a usable portfolio, so the contract is enforced here rather than
    # discovered one tool call later.
    if len(holdings) > _MAX_HOLDINGS:
        return {
            "error": f"That portfolio would hold {len(holdings)} funds; the analyser caps "
            f"a portfolio at {_MAX_HOLDINGS}. Choose fewer funds per sleeve."
        }

    total = round(sum(h["weight_pct"] for h in holdings), 2)
    dropped_note = ""
    if dropped:
        parts = [
            f"{', '.join(t)} left out of the {sleeve.lower()} sleeve"
            for sleeve, t in dropped.items()
        ]
        dropped_note = (
            f" HOLDINGS TRIMMED: {'; '.join(parts)} — that sleeve is too small to give every "
            f"fund at least {MIN_HOLDING_PCT:.0f}%, and a position below that costs more in "
            "trading and upkeep than it adds in diversification."
        )
    return {
        "policy_version": targets["policy_version"],
        "horizon_years": targets["horizon_years"],
        "horizon_band": targets["horizon_band"],
        "profile_used": targets["profile_used"],
        "risk_band": targets["risk_band"],
        "sleeve_targets_pct": targets["target_weights_pct"],
        "holdings": holdings,
        "total_weight_pct": total,
        "dropped_for_minimum": dropped,
        "min_holding_pct": MIN_HOLDING_PCT,
        "tickers": [h["ticker"] for h in holdings],
        "weights": [h["weight_pct"] / 100.0 for h in holdings],
        "assumptions": f"{targets['assumptions']}{dropped_note}",
        "assumptions_detail": (
            f"{targets['assumptions_detail']} Within each sleeve the weight is split EVENLY "
            "between the funds chosen — an even split is a disclosed choice, not a "
            "derivation; the knowledge base supports diversifying within a sleeve, not any "
            "particular split. Defaults to one fund per sleeve when none are named. No "
            f"holding is smaller than {MIN_HOLDING_PCT:.0f}%, since a position below that "
            "costs more in trading and upkeep than it adds in diversification."
        ),
    }


def _current_by_class(
    tickers: list[str], weights: list[float]
) -> tuple[dict[str, float], list[str], list[str]]:
    """Aggregate holdings into sleeve percentages. Returns (by_class, unknown, unsupported)."""
    unknown: list[str] = []
    unsupported: list[str] = []
    by_class: dict[str, float] = {EQUITY: 0.0, BOND: 0.0}

    total = sum(weights)
    for ticker, weight in zip(tickers, weights, strict=True):
        asset_class = _classify(ticker)
        if asset_class is None:
            unknown.append(ticker)
        elif asset_class not in (EQUITY, BOND):
            unsupported.append(f"{ticker} ({asset_class})")
        else:
            by_class[asset_class] += weight / total * 100.0

    return {k: round(v, 4) for k, v in by_class.items()}, unknown, unsupported


def propose_allocation(
    horizon_years: int,
    risk_band: str,
    current_tickers: list[str] | None = None,
    current_weights: list[float] | None = None,
) -> dict:
    """Target allocation for a profile, plus drift from a current portfolio if given.

    Returns the policy version and the exact table row used, so any answer built on this
    can be traced to the rule that produced it.
    """
    try:
        band = RiskBand(str(risk_band).strip().lower())
    except ValueError:
        return {
            "error": f"Unknown risk band {risk_band!r}. "
            f"Use one of: {', '.join(b.value for b in RiskBand)}."
        }

    try:
        profile = InvestorProfile(horizon_years=int(horizon_years), risk_band=band)
    except PolicyError as exc:
        return {"error": str(exc)}
    except (TypeError, ValueError):
        return {"error": f"horizon_years must be a whole number of years, got {horizon_years!r}."}

    targets = target_weights(profile)
    result: dict = {
        **policy_row(profile),
        "horizon_years": profile.horizon_years,
        # A ready-made phrase for the model to repeat. The prompt already asked it to state
        # the mapping and it did not (BUGS.md BUG-1) — "10 or longer" was silently pinned to
        # 10, and 11 would have moved equity by 15 points. Handing over the exact wording
        # works where instructions did not, as drift_summary showed.
        # One phrase carrying BOTH disclosures. The model repeats the horizon reliably and
        # the policy version only sometimes, so binding them into a single sentence makes
        # the reliable habit carry the unreliable one.
        "profile_used": (
            f"taking a {profile.horizon_years}-year horizon "
            f"({profile.horizon_band} band) with a {profile.risk_band} risk profile, "
            f"under policy {POLICY_VERSION}"
        ),
        "candidate_funds": {sleeve: _candidates(sleeve) for sleeve in (EQUITY, BOND)},
        "rebalancing_rule": (
            f"{REBALANCE_REVIEW} review; act when any sleeve drifts more than "
            f"±{REBALANCE_TRIGGER_PP:.0f} percentage points from target"
        ),
        "assumptions": ASSUMPTIONS,
        "assumptions_detail": (
            f"{ASSUMPTIONS_DETAIL} Candidate funds come from the curated catalog"
            f"{f' (as of {CATALOG_GENERATED_AT})' if CATALOG_GENERATED_AT else ''}, "
            "one fund per region. Equity candidates lead with the broadest region (global "
            "before single-country); bond candidates lead with the most defensive holding "
            "(broad investment-grade and government before credit-risky), since the bond "
            "sleeve is there to reduce risk. Within a region the largest fund by assets "
            "wins — a liquidity proxy that also reduces closure risk for a long-term "
            "holder. These orderings are editorial choices suited to passive investing, "
            "not a judgement that these funds outperform others. Funds with no published "
            "size or TER rank last."
        ),
    }

    if not current_tickers:
        return result

    weights = current_weights or []
    if len(weights) != len(current_tickers):
        return {"error": "current_tickers and current_weights must be the same length."}
    if len(current_tickers) > _MAX_HOLDINGS:
        return {"error": f"Too many holdings ({len(current_tickers)}); limit is {_MAX_HOLDINGS}."}
    if any(w < 0 for w in weights):
        return {"error": "Current weights must be non-negative."}
    if sum(weights) <= 0:
        return {"error": "Current weights must sum to a positive number."}
    if len({t.strip().upper() for t in current_tickers}) != len(current_tickers):
        return {"error": "Duplicate tickers in the current portfolio."}

    current, unknown, unsupported = _current_by_class(current_tickers, weights)
    if unknown:
        return {
            "error": f"Not in the fund catalog, so they cannot be classified into a sleeve: "
            f"{', '.join(unknown)}. Historical metrics work for any Yahoo ticker, but "
            "allocation needs a known asset class."
        }
    if unsupported:
        return {
            "error": f"Outside this policy's Equity/Bond scope: {', '.join(unsupported)}. "
            "Commodities and cash are deliberately not allocated by this tool."
        }

    drift = {
        sleeve: round(targets[sleeve] - current[sleeve], 4) for sleeve in (EQUITY, BOND)
    }
    breached = [s for s, d in drift.items() if abs(d) > REBALANCE_TRIGGER_PP]

    # Spell out the direction. A bare "off by 15 pp" is unusable — and worse, it does not
    # reconcile, because the reader cannot tell whether to add or subtract it. Encoding the
    # sign as words keeps that meaning in the deterministic layer instead of hoping the
    # model preserves it in prose.
    drift_summary = {
        sleeve: (
            f"on target"
            if abs(delta) < 1e-9
            else f"{'underweight' if delta > 0 else 'overweight'} by {abs(delta):.1f} pp "
            f"(current {current[sleeve]:.1f}% vs target {targets[sleeve]:.1f}%)"
        )
        for sleeve, delta in drift.items()
    }

    result.update(
        {
            "current_weights_pct": current,
            # target - current. Positive => underweight, negative => overweight.
            "delta_to_target_pp": drift,
            "drift_summary": drift_summary,
            "rebalance_triggered": bool(breached),
            "breached_sleeves": breached,
            "current_weights_renormalized": abs(sum(weights) - 1.0) > 1e-9
            and abs(sum(weights) - 100.0) > 1e-9,
        }
    )
    return result
