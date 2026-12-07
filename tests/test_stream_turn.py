"""The turn event stream, and `ask()` as a collector over it.

`ask()` used to own the traversal and expose progress through an `on_step` callback. A
callback cannot cross an HTTP boundary, so the traversal now lives in `stream_turn()` and
`ask()` collects it. The inversion is what lets an SSE endpoint and the evaluation scripts
share one implementation of artifact scoping instead of growing a second copy.

`ask()`'s signature is load-bearing: `scripts/acceptance_allocation.py` and
`scripts/evaluate_faithfulness.py` unpack its tuple, and they are the evidence pipeline.
"""

import inspect

import pytest
from dataclasses import dataclass, field

from src.agent import ask, stream_turn


# These classes are named for their real counterparts on purpose: `stream_turn` discriminates
# on `type(last).__name__`, so a fake called anything else is silently ignored and every step
# assertion below would pass vacuously with zero events. Renaming these breaks the tests
# loudly, which is the right way round.
@dataclass
class AIMessage:
    tool_calls: list = field(default_factory=list)
    content: str = ""


@dataclass
class ToolMessage:
    name: str = "tool"
    artifact: dict | None = None
    content: str = ""


@dataclass
class FakeFinal:
    content: str = "the answer"


class FakeAgent:
    """Replays a fixed sequence of graph states, the way `agent.stream` would."""

    def __init__(self, states, prior=0):
        self._states = states
        self._prior = prior

    def get_state(self, config):
        return type("S", (), {"values": {"messages": [None] * self._prior}})()

    def stream(self, _input, config=None, stream_mode=None):
        yield from self._states


def _states_for_one_tool_call():
    ai = AIMessage(tool_calls=[{"name": "get_fund_metrics"}])
    tool = ToolMessage(name="get_fund_metrics", artifact={
        "kind": "tool_result", "tool": "get_fund_metrics", "result": {"ticker": "X"}})
    final = FakeFinal()
    return [
        {"messages": [ai]},
        {"messages": [ai, tool]},
        {"messages": [ai, tool, final]},
    ]


class TestEventContract:
    def test_steps_come_before_done_and_done_is_last(self):
        events = list(stream_turn(FakeAgent(_states_for_one_tool_call()), "q", "t"))
        assert [e["type"] for e in events] == ["step", "step", "done"]

    def test_a_step_carries_the_tool_and_phase_not_only_prose(self):
        """A frontend should not have to parse the sentence to know what happened."""
        events = list(stream_turn(FakeAgent(_states_for_one_tool_call()), "q", "t"))
        call, result = events[0], events[1]
        assert (call["phase"], call["tool"]) == ("call", "get_fund_metrics")
        assert (result["phase"], result["tool"]) == ("result", "get_fund_metrics")
        assert "get_fund_metrics" in call["text"] and "get_fund_metrics" in result["text"]

    def test_done_carries_the_answer_and_artifacts(self):
        events = list(stream_turn(FakeAgent(_states_for_one_tool_call()), "q", "t"))
        done = events[-1]
        assert done["answer"] == "the answer"
        assert [tr["tool"] for tr in done["artifacts"]["tool_results"]] == ["get_fund_metrics"]

    def test_exactly_one_done_event(self):
        events = list(stream_turn(FakeAgent(_states_for_one_tool_call()), "q", "t"))
        assert sum(1 for e in events if e["type"] == "done") == 1

    def test_a_turn_with_no_tools_still_completes(self):
        agent = FakeAgent([{"messages": [FakeFinal(content="just prose")]}])
        events = list(stream_turn(agent, "q", "t"))
        assert [e["type"] for e in events] == ["done"]
        assert events[0]["answer"] == "just prose"


class TestAskIsAFaithfulCollector:
    def test_signature_is_unchanged(self):
        """The evaluation scripts unpack this tuple. It must not become a generator."""
        assert not inspect.isgeneratorfunction(ask)
        params = list(inspect.signature(ask).parameters)
        assert params == ["agent", "question", "thread_id", "on_step"]

    def test_returns_the_same_answer_and_artifacts_as_the_stream(self, monkeypatch):
        """The WHOLE artifacts dict, not just `tool_results`.

        Comparing one key would pass while `sources`, `usage`, `ungrounded_tickers` or
        `profile` silently diverged — and those are what the evaluation scripts and the
        disclosure rendering actually consume.
        """
        readings = iter((10.0, 12.5, 50.0, 52.5))
        monkeypatch.setattr("src.agent.perf_counter", lambda: next(readings))
        states = _states_for_one_tool_call()
        answer, artifacts = ask(FakeAgent(states), "q", "t")
        done = list(stream_turn(FakeAgent(states), "q", "t"))[-1]
        assert answer == done["answer"]
        assert artifacts == done["artifacts"]
        assert artifacts["elapsed_s"] == 2.5
        assert set(artifacts) >= {"tool_results", "sources", "ungrounded_tickers", "profile"}

    def test_an_empty_stream_still_yields_a_well_formed_turn(self):
        """A graph that produces no states still completes.

        I expected `("", {})` here and was wrong: `stream_turn` reaches its `done` event
        regardless, so the artifacts dict is empty-but-shaped rather than absent. That is the
        better behaviour — a consumer indexing `artifacts["tool_results"]` does not have to
        special-case it — and it is worth pinning so a future edit cannot quietly drop to `{}`.
        """
        class NoStates(FakeAgent):
            def stream(self, *a, **k):
                return iter(())

        answer, artifacts = ask(NoStates([]), "q", "t")
        assert answer == ""
        assert artifacts["tool_results"] == [] and artifacts["sources"] == []
        assert artifacts["ungrounded_tickers"] == [] and artifacts["profile"] is None

    def test_an_exception_mid_stream_propagates_rather_than_returning_a_half_turn(self):
        """Silently returning a partial answer would be worse than failing: the UI's error
        path exists precisely so the user is told the turn did not complete."""
        class Boom(FakeAgent):
            def stream(self, *a, **k):
                yield {"messages": [AIMessage(tool_calls=[{"name": "get_fund_metrics"}])]}
                raise RuntimeError("provider exploded")

        with pytest.raises(RuntimeError, match="provider exploded"):
            ask(Boom([]), "q", "t")

    def test_on_step_receives_every_step_in_order(self):
        seen = []
        ask(FakeAgent(_states_for_one_tool_call()), "q", "t", on_step=seen.append)
        assert len(seen) == 2
        assert "calling" in seen[0] and "returned" in seen[1]

    def test_no_callback_is_fine(self):
        answer, artifacts = ask(FakeAgent(_states_for_one_tool_call()), "q", "t")
        assert answer == "the answer" and "tool_results" in artifacts


class TestTurnScopingSurvivesTheRefactor:
    def test_prior_history_is_excluded_from_this_turns_artifacts(self):
        """The checkpointer hands back the whole thread; only this turn may be rendered."""
        stale = ToolMessage(name="compare_funds", artifact={
            "kind": "tool_result", "tool": "compare_funds", "result": {}})
        fresh = ToolMessage(name="get_fund_metrics", artifact={
            "kind": "tool_result", "tool": "get_fund_metrics", "result": {}})
        agent = FakeAgent([{"messages": [stale, fresh, FakeFinal()]}], prior=1)
        done = list(stream_turn(agent, "q", "t"))[-1]
        assert [tr["tool"] for tr in done["artifacts"]["tool_results"]] == ["get_fund_metrics"]
