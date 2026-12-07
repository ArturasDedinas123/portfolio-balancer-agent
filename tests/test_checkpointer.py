"""Both checkpointer modes, because a default that is never exercised is an untested branch.

`CHECKPOINT_DB` is unset by default so Streamlit's graded behaviour is unchanged — `LIMIT-1`,
memory dies on reload, stays true until switching is a deliberate choice. That makes the SQLite
path easy to add and never run, which is why it is tested here against a real file and a real
restart rather than by inspecting the factory.

Uses a minimal graph rather than `build_agent()`: the property under test is that state
survives a process boundary, and re-embedding 208 knowledge-base chunks per test would buy
nothing toward proving it.
"""

import os
import pathlib
import tempfile

import pytest
from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict


class Tally(TypedDict):
    n: int


def _graph(checkpointer):
    builder = StateGraph(Tally)
    builder.add_node("bump", lambda state: {"n": state.get("n", 0) + 1})
    builder.add_edge(START, "bump")
    builder.add_edge("bump", END)
    return builder.compile(checkpointer=checkpointer)


def _fresh_config():
    return {"configurable": {"thread_id": "t1"}}


@pytest.fixture
def db_path():
    path = pathlib.Path(tempfile.mkdtemp()) / "checkpoints.sqlite"
    yield str(path)


def _checkpointer(monkeypatch, path: str | None):
    """A checkpointer built the way the app builds one, for a given CHECKPOINT_DB."""
    import importlib

    import src.config as config

    monkeypatch.setenv("CHECKPOINT_DB", path or "")
    importlib.reload(config)
    return config.get_checkpointer()


class TestInMemoryIsTheDefault:
    def test_no_env_gives_the_in_memory_saver(self, monkeypatch):
        assert type(_checkpointer(monkeypatch, None)).__name__ == "InMemorySaver"

    def test_state_does_not_survive_a_new_saver(self, monkeypatch):
        """This IS `LIMIT-1`, asserted rather than described — so if a future change makes
        memory persist by default, the limitation stops being true and this test says so."""
        first = _graph(_checkpointer(monkeypatch, None))
        first.invoke({"n": 0}, _fresh_config())
        second = _graph(_checkpointer(monkeypatch, None))
        assert second.get_state(_fresh_config()).values == {}


class TestSqlitePersists:
    def test_the_file_is_created_and_set_up(self, monkeypatch, db_path):
        saver = _checkpointer(monkeypatch, db_path)
        assert type(saver).__name__ == "SqliteSaver"
        assert os.path.exists(db_path)
        tables = {r[0] for r in saver.conn.execute(
            "select name from sqlite_master where type='table'")}
        assert {"checkpoints", "writes"} <= tables

    def test_state_survives_a_restart(self, monkeypatch, db_path):
        """The whole point: a new saver over the same file sees the earlier thread.

        This is what closes `LIMIT-1` when the env var is set — a reload no longer leaves a
        visible transcript the assistant cannot read.
        """
        first = _graph(_checkpointer(monkeypatch, db_path))
        first.invoke({"n": 0}, _fresh_config())
        assert first.get_state(_fresh_config()).values == {"n": 1}

        # A different saver object over the same path — the process-restart equivalent.
        second = _graph(_checkpointer(monkeypatch, db_path))
        assert second.get_state(_fresh_config()).values == {"n": 1}

    def test_a_second_turn_continues_the_restored_thread(self, monkeypatch, db_path):
        """Restoring is only half of it — the next turn must build on what was restored.

        `invoke(None, ...)` is a no-op against a completed graph, so the new turn supplies an
        empty input and the node reads the restored value: 1 becomes 2, not 1 again.
        """
        _graph(_checkpointer(monkeypatch, db_path)).invoke({"n": 0}, _fresh_config())
        resumed = _graph(_checkpointer(monkeypatch, db_path))
        resumed.invoke({}, _fresh_config())
        assert resumed.get_state(_fresh_config()).values["n"] == 2

    def test_threads_stay_separate(self, monkeypatch, db_path):
        graph = _graph(_checkpointer(monkeypatch, db_path))
        graph.invoke({"n": 0}, {"configurable": {"thread_id": "a"}})
        assert graph.get_state({"configurable": {"thread_id": "b"}}).values == {}

    def test_the_connection_tolerates_other_threads(self, monkeypatch, db_path):
        """FastAPI runs sync handlers in a worker threadpool, so the connection is genuinely
        touched from several threads. `check_same_thread=False` plus the saver's own lock is
        what makes that safe; without the flag SQLite raises."""
        import threading

        graph = _graph(_checkpointer(monkeypatch, db_path))
        errors: list[BaseException] = []

        def run(i):
            try:
                graph.invoke({"n": 0}, {"configurable": {"thread_id": f"t{i}"}})
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=run, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        # Assert TERMINATION before absence-of-errors. A deadlock leaves every `errors` list
        # empty too, so checking only `not errors` would report a hang as a pass.
        stuck = [t.name for t in threads if t.is_alive()]
        assert not stuck, f"threads did not finish (deadlock?): {stuck}"
        assert not errors, f"sqlite raised across threads: {errors[0]!r}"
