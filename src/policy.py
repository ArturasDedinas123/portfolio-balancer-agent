"""The allocation policy: an explicit, versioned, app-authored opinion.

**This table is not evidence-based and must never be presented as though it were.** The
knowledge base supports the *direction* — allocation depends on horizon and risk tolerance,
longer horizons tolerate more volatility, portfolios should get more conservative near the
goal — but no source in `data/knowledge/` supplies a defensible band-to-percentage mapping.
The SEC material is explicit: "There is no single asset allocation model that is right for
every financial goal."

So the numbers below are ours. They are monotone in both dimensions (more equity with a
longer horizon, more equity with a higher risk tolerance), which is the only property the
corpus actually backs. Every tool result carries `policy_version` and the exact row used,
so an answer can always be traced to the rule that produced it — and so changing the table
is a visible, versioned act rather than a silent edit.

**Intended evolution (deliberately not this version).** A hardcoded lookup is the honest
first pass: it is inspectable, testable, and impossible to mistake for optimisation. The
next step is more asset classes than Equity/Bond, and deriving weights from portfolio
theory — mean-variance / efficient-frontier optimisation over the covariance matrix
`analyze_portfolio` already returns — rather than reading them from a table. That change
should arrive as `POLICY_VERSION = "frontier-v1"` alongside this one, not as an edit to
these cells, so old answers stay reproducible. It also raises questions this version dodges
by construction: estimating expected returns (the hard part, and the part most likely to
mislead), currency and hedging, and the fact that an optimiser's confident precision is
itself a way to overstate certainty.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

POLICY_VERSION = "illustrative-v1"

#: Below this, cash and short-duration bonds dominate the decision — and the catalog can
#: represent neither. Rejecting is honest; silently omitting cash would not be.
MIN_HORIZON_YEARS = 5

#: Disclosed rebalancing rule. `rebalancing.md` lists calendar and threshold approaches as
#: *common examples*, not optimal ones; this combines both.
REBALANCE_REVIEW = "annual"
REBALANCE_TRIGGER_PP = 5.0

#: The two sleeves this policy allocates between. Commodities exist in the catalog but are
#: deliberately out of scope — see the module docstring on not overreaching.
EQUITY = "Equity"
BOND = "Bond"


class RiskBand(StrEnum):
    CONSERVATIVE = "conservative"
    BALANCED = "balanced"
    GROWTH = "growth"


class HorizonBand(StrEnum):
    MEDIUM = "5-10y"
    LONG = "11-20y"
    VERY_LONG = "21y+"


#: (horizon band, risk band) -> equity percentage. Bond is the remainder.
_EQUITY_PCT: dict[tuple[HorizonBand, RiskBand], float] = {
    (HorizonBand.MEDIUM, RiskBand.CONSERVATIVE): 40.0,
    (HorizonBand.MEDIUM, RiskBand.BALANCED): 55.0,
    (HorizonBand.MEDIUM, RiskBand.GROWTH): 70.0,
    (HorizonBand.LONG, RiskBand.CONSERVATIVE): 60.0,
    (HorizonBand.LONG, RiskBand.BALANCED): 75.0,
    (HorizonBand.LONG, RiskBand.GROWTH): 85.0,
    (HorizonBand.VERY_LONG, RiskBand.CONSERVATIVE): 70.0,
    (HorizonBand.VERY_LONG, RiskBand.BALANCED): 85.0,
    (HorizonBand.VERY_LONG, RiskBand.GROWTH): 95.0,
}


class PolicyError(ValueError):
    """Raised when a profile falls outside what this policy honestly covers."""


@dataclass(frozen=True)
class InvestorProfile:
    """The two inputs an allocation actually depends on.

    Typed and validated on construction — never inferred from free-form conversation text
    and never interpolated into a system prompt. A profile the user has not confirmed is
    not a profile.
    """

    horizon_years: int
    risk_band: RiskBand

    def __post_init__(self) -> None:
        if self.horizon_years < MIN_HORIZON_YEARS:
            raise PolicyError(
                f"This policy covers long-term portfolios only ({MIN_HORIZON_YEARS}+ years). "
                f"At a {self.horizon_years}-year horizon, cash and short-duration bonds "
                "dominate the decision, and neither is in the fund catalog."
            )

    @property
    def horizon_band(self) -> HorizonBand:
        if self.horizon_years <= 10:
            return HorizonBand.MEDIUM
        if self.horizon_years <= 20:
            return HorizonBand.LONG
        return HorizonBand.VERY_LONG


def target_weights(profile: InvestorProfile) -> dict[str, float]:
    """Target percentages for the two sleeves. Always sums to exactly 100."""
    equity = _EQUITY_PCT[(profile.horizon_band, profile.risk_band)]
    return {EQUITY: equity, BOND: round(100.0 - equity, 4)}


def policy_row(profile: InvestorProfile) -> dict[str, object]:
    """The exact rule applied, so an answer can be traced back to it."""
    return {
        "policy_version": POLICY_VERSION,
        "horizon_band": str(profile.horizon_band),
        "risk_band": str(profile.risk_band),
        "target_weights_pct": target_weights(profile),
    }


#: The sentence a user must not miss. Everything else is rationale, and rationale that
#: crowds out the headline is not disclosure — it is noise wearing disclosure's clothes.
#: BUGS.md BUG-11: this block had grown into a paragraph where "these percentages are the
#: application's own" sat buried between fund-ordering explanations.
ASSUMPTIONS = (
    f"These percentages are this application's own policy ('{POLICY_VERSION}'), not "
    "investment research — no source in the knowledge base supplies them. Equity and bonds "
    f"only. Rebalance on an {REBALANCE_REVIEW} review, or when a sleeve drifts more than "
    f"±{REBALANCE_TRIGGER_PP:.0f} percentage points."
)

#: The reasoning behind the policy, for a reader who wants it. Shown on demand, not by
#: default — every sentence here earns its place, but not at the cost of the headline.
ASSUMPTIONS_DETAIL = (
    "The knowledge base supports the DIRECTION of these rules — allocation depends on "
    "horizon and risk tolerance, longer horizons tolerate more volatility, portfolios "
    "should grow more conservative near the goal — but no source supplies a defensible "
    "band-to-percentage table, and the SEC material states plainly that no single "
    "allocation model is right for every goal. So the exact numbers are ours, chosen to be "
    "monotone in both dimensions, which is the only property the corpus actually backs. "
    "Cash and commodities are deliberately out of scope: the catalog cannot represent cash, "
    "and allocating commodities would be an opinion this policy has not earned."
)
