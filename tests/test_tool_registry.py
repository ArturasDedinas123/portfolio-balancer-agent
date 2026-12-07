"""Every tool the prompt tells the model to call must actually exist.

**The defect this generalises.** A manual session asked the assistant to "clear my profile".
It answered *"Your profile is no longer set"* — after zero tool calls, because no
profile-clearing tool existed. The profile stayed in state, and the next allocation would have
silently used the one the user believed they had removed.

The prompt already carried the mirror-image rule — *"quoting a cleared profile from history
makes the clear button a lie"* — written to stop the model reporting a profile that was gone.
What happened was its inverse: reporting the removal of one that was still there. No prompt
wording prevents that, because the model cannot call what does not exist.

So the check is structural: extract every "call `x`" instruction from the system prompt and
assert `x` is registered. Parsing both files by AST/regex rather than importing keeps this
fast — `build_agent()` re-embeds the whole knowledge base.
"""

import ast
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def registered_tools() -> set[str]:
    """Names in `create_agent(tools=[...])`, read from source."""
    tree = ast.parse((ROOT / "src" / "agent.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg == "tools" and isinstance(kw.value, ast.List):
                return {e.id for e in kw.value.elts if isinstance(e, ast.Name)}
    raise AssertionError("no create_agent(tools=[...]) call found in src/agent.py")


def prompt_text() -> str:
    return (ROOT / "src" / "prompts.py").read_text(encoding="utf-8")


#: "call `x`", "calling `x`", "MUST call `x`" — an explicit instruction to invoke a tool.
_CALL_INSTRUCTION = re.compile(r"call(?:ing)?\s+`([a-z_][a-z0-9_]*)`", re.IGNORECASE)


class TestPromptAndRegistryAgree:
    def test_every_tool_the_prompt_says_to_call_is_registered(self):
        tools = registered_tools()
        named = set(_CALL_INSTRUCTION.findall(prompt_text()))
        assert named, "no 'call `tool`' instructions found — has the prompt changed shape?"
        missing = named - tools
        assert not missing, (
            f"the prompt instructs the model to call {sorted(missing)}, which "
            f"{'is' if len(missing) == 1 else 'are'} not registered. The model cannot call "
            "what does not exist — it will claim the effect instead."
        )

    def test_the_registry_is_not_empty(self):
        """Guards the extraction itself: an empty set would make the test above vacuous."""
        assert len(registered_tools()) >= 9


class TestProfileLifecycleIsComplete:
    """Set, read and clear are one lifecycle. A gap in it is a state the user cannot undo."""

    @pytest.mark.parametrize("name", ["set_profile", "get_profile", "forget_profile"])
    def test_each_step_has_a_tool(self, name):
        assert name in registered_tools()

    def test_the_prompt_requires_the_clearing_tool_rather_than_suggesting_it(self):
        """A softly-worded rule is what the model already ignored once, in this exact area."""
        text = prompt_text()
        assert "forget_profile" in text
        assert re.search(r"MUST call `forget_profile`", text), (
            "the clearing instruction must be imperative — the model answered a profile "
            "question from memory in the same session that a politely-worded rule told it not to"
        )

    def test_clearing_nulls_the_state_and_says_so_in_the_conversation(self):
        """Nulling state alone left the horizon in earlier messages with nothing to contradict
        it, and the model answered from history twice. The tool must do both."""
        source = (ROOT / "src" / "agent.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.FunctionDef) and n.name == "forget_profile")
        body = ast.get_source_segment(source, fn) or ""
        assert '"profile": None' in body, "must null the stored profile"
        assert "ToolMessage" in body, "must also record the clearing in the conversation"
