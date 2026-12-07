"""Session state: validated on write, session-scoped, never free text.

The write path is the whole point. If arbitrary values can reach `ResearchState["profile"]`
then the typed profile is decoration, and the design collapses back into the long-term
memory approach that was rejected for exactly that reason.
"""

import pytest

from src.policy import MIN_HORIZON_YEARS, PolicyError
from src.state import describe_profile, profile_from, validate_profile


class TestValidateProfile:
    def test_builds_a_storable_profile(self):
        p = validate_profile(25, "growth")
        assert p == {"horizon_years": 25, "risk_band": "growth", "horizon_band": "21y+"}

    def test_band_is_case_and_space_insensitive(self):
        assert validate_profile(15, "  BALANCED ")["risk_band"] == "balanced"

    def test_horizon_band_is_derived_not_supplied(self):
        assert validate_profile(7, "balanced")["horizon_band"] == "5-10y"
        assert validate_profile(15, "balanced")["horizon_band"] == "11-20y"
        assert validate_profile(30, "balanced")["horizon_band"] == "21y+"

    def test_rejects_unsupported_horizon(self):
        with pytest.raises(PolicyError, match="long-term"):
            validate_profile(MIN_HORIZON_YEARS - 1, "balanced")

    def test_rejects_unknown_risk_band(self):
        with pytest.raises(PolicyError, match="Unknown risk band"):
            validate_profile(20, "aggressive")

    def test_rejects_non_numeric_horizon(self):
        with pytest.raises((PolicyError, ValueError, TypeError)):
            validate_profile("soon", "balanced")

    def test_stored_shape_is_json_serialisable(self):
        import json

        json.dumps(validate_profile(20, "balanced"))  # must not raise

    def test_no_free_text_survives_into_state(self):
        # A profile can only be built from a horizon and one of three bands. Prose the user
        # typed has no route in — which is what stops a persisted injection.
        p = validate_profile(20, "balanced")
        assert set(p) == {"horizon_years", "risk_band", "horizon_band"}
        assert all(isinstance(v, (int, str)) for v in p.values())


class TestProfileAccess:
    def test_absent_profile_reads_as_none(self):
        assert profile_from(None) is None
        assert profile_from({}) is None
        assert profile_from({"messages": []}) is None

    def test_present_profile_is_returned(self):
        p = validate_profile(25, "growth")
        assert profile_from({"profile": p}) == p


class TestDescribeProfile:
    def test_empty(self):
        assert describe_profile(None) == "no profile set"

    def test_summary_carries_all_three_facts(self):
        text = describe_profile(validate_profile(25, "growth"))
        assert "25-year" in text and "growth" in text and "21y+" in text


class TestConcurrentProfileWrites:
    """Two profile writes in one step must reduce, not raise.

    Reachable and reproduced in the browser: "22 years. I do not like risk, but I want to get
    rich quickly" made the model emit TWO parallel `set_profile` calls for one contradictory
    sentence. Without a reducer `profile` is a `LastValue` channel, `InvalidUpdateError`
    killed the whole turn, and the user was told the assistant was unavailable for a request
    it had understood perfectly.
    """

    def test_the_reducer_takes_the_most_recent_write(self):
        from src.state import last_write

        assert last_write({"horizon_years": 10}, {"horizon_years": 22}) == {"horizon_years": 22}

    def test_clearing_wins_over_a_stale_set_in_the_same_step(self):
        """`forget_profile` clears by writing None, so None must be a legitimate value —
        otherwise a clear could be silently undone by a set that landed beside it."""
        from src.state import last_write

        assert last_write({"horizon_years": 22}, None) is None

    def test_the_field_is_annotated_so_langgraph_reduces_instead_of_raising(self):
        """The annotation IS the fix. A bare `dict | None` is a LastValue channel."""
        import typing

        from src.state import ResearchState, last_write

        hints = typing.get_type_hints(ResearchState, include_extras=True)
        assert last_write in typing.get_args(hints["profile"]), (
            "profile must stay Annotated with a reducer, or concurrent writes raise again"
        )

    def test_two_writes_in_one_step_do_not_raise(self):
        """End to end through a real graph, because the annotation only matters if LangGraph
        actually honours it."""
        import operator
        from typing import Annotated

        from langgraph.checkpoint.memory import InMemorySaver
        from langgraph.graph import END, START, StateGraph
        from typing_extensions import TypedDict

        from src.state import last_write

        class S(TypedDict):
            profile: Annotated[dict | None, last_write]
            log: Annotated[list, operator.add]

        builder = StateGraph(S)
        builder.add_node("a", lambda _s: {"profile": {"risk_band": "conservative"}, "log": ["a"]})
        builder.add_node("b", lambda _s: {"profile": {"risk_band": "growth"}, "log": ["b"]})
        builder.add_edge(START, "a")
        builder.add_edge(START, "b")  # both run in the SAME step
        builder.add_edge("a", END)
        builder.add_edge("b", END)
        graph = builder.compile(checkpointer=InMemorySaver())

        state = graph.invoke({"profile": None, "log": []},
                             {"configurable": {"thread_id": "concurrent"}})
        assert sorted(state["log"]) == ["a", "b"], "both writers must have run"
        assert state["profile"] in ({"risk_band": "conservative"}, {"risk_band": "growth"})
