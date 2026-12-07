"""Typed session state: what the agent knows about this conversation.

v1 carried nothing between turns but the message list, so the model re-derived the
investor's horizon and risk tolerance from the transcript every time — and sometimes asked
again for something already said. This holds them as **validated structure** instead.

Two deliberate limits, both learned the hard way:

- **Validated on write, never free text.** A profile only enters state through
  `InvestorProfile`, which rejects unsupported horizons. The rejected long-term-memory
  design would have persisted arbitrary user prose and interpolated it into the system
  prompt, turning a one-shot injection into a durable one.
- **Session-scoped.** State lives in the checkpointer under a thread id and dies with it.
  Cross-thread persistence brings identity, consent, correction and deletion questions
  that this project deliberately deferred.

Stored as plain dicts so the checkpointer can serialise them; the typed object is the gate
they pass through, not the storage format.
"""

from __future__ import annotations

from typing import Annotated

from langchain.agents import AgentState

from src.policy import InvestorProfile, PolicyError, RiskBand


def last_write(_current: dict | None, incoming: dict | None) -> dict | None:
    """Reducer for `profile`: the most recent write in a step wins.

    **Without a reducer this field is a `LastValue` channel, which raises
    `InvalidUpdateError` if two writes land in the same step — and that kills the whole
    turn.** It is reachable: asked "22 years. I do not like risk, but I want to get rich
    quickly", the model emitted TWO parallel `set_profile` calls for one contradictory
    sentence, and the user saw "the assistant is temporarily unavailable" for a request the
    agent had understood perfectly. Found by a manual pass; the API and Streamlit fail
    identically, because the fault is in the graph rather than either frontend.

    Last-wins rather than first-wins, and `None` is a legitimate value: `forget_profile`
    clears by writing it, so a clear arriving after a set must win or clearing would be
    silently undone by a stale write in the same step.

    This does NOT make contradictory calls correct — two disagreeing profiles in one step is
    still the model behaving oddly. It makes them survivable, which is the right trade when
    the alternative is discarding a turn the user has already paid for.
    """
    return incoming


class ResearchState(AgentState):
    """Agent state plus what this app actually reasons about.

    `profile` — the investor's horizon and risk band, once confirmed. Annotated with
    `last_write` so concurrent writes in one step reduce instead of raising; see that
    function for the failure it prevents.

    A `portfolio` field was declared here and never written. Removed rather than
    implemented: state that nothing populates is a promise the code does not keep, and it
    invites a reader to assume follow-ups like "now compare those two" already work.
    """

    profile: Annotated[dict | None, last_write]


def validate_profile(horizon_years: int, risk_band: str) -> dict:
    """Build a storable profile, or raise `PolicyError` with a usable message.

    The single write path into `ResearchState["profile"]`.
    """
    try:
        band = RiskBand(str(risk_band).strip().lower())
    except ValueError as exc:
        raise PolicyError(
            f"Unknown risk band {risk_band!r}. "
            f"Use one of: {', '.join(b.value for b in RiskBand)}."
        ) from exc

    profile = InvestorProfile(horizon_years=int(horizon_years), risk_band=band)
    return {
        "horizon_years": profile.horizon_years,
        "risk_band": str(profile.risk_band),
        "horizon_band": str(profile.horizon_band),
    }


def profile_from(state: dict | None) -> dict | None:
    """The stored profile, if this session has one."""
    return (state or {}).get("profile")


def describe_profile(profile: dict | None) -> str:
    """One-line summary for the UI and for the tool's confirmation message."""
    if not profile:
        return "no profile set"
    return (
        f"{profile['horizon_years']}-year horizon, "
        f"{profile['risk_band']} risk ({profile['horizon_band']} band)"
    )
