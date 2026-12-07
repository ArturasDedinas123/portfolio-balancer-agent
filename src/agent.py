"""The LangChain agent: routes between RAG retrieval and the domain tools.

`create_agent` runs the tool-calling loop (the model decides which tool to call) with an
`InMemorySaver` checkpointer for multi-turn memory. Concept questions go to
`search_knowledge_base`; allocation questions go to `propose_allocation`; numeric questions
go to the metric tools.

**Per-turn artifacts travel with the run, not in a module global.** Every tool declares
`response_format="content_and_artifact"` and returns `(what the model sees, what the UI
needs)`. The second element rides on the `ToolMessage` inside the run's own message list,
so two concurrent sessions cannot see each other's sources or charts.

The v1 build used a module-level `_artifacts` dict that was reset before each turn
and read after — which a code review flagged: under concurrent use, turns can cross
results. That sink is gone. A side benefit is that artifacts now carry the **full**
retrieved passages rather than 300-character UI snippets, which is what answer-faithfulness
scoring needs to score against.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from time import perf_counter

from langchain.agents import create_agent
from langchain.tools import ToolRuntime
from langgraph.types import Command
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_core.tools import tool

from src.allocation import build_portfolio as _build_portfolio, propose_allocation as _propose_allocation
from src.config import get_checkpointer, get_llm
from src.security import ungrounded_tickers
from src.policy import PolicyError
from src.state import ResearchState, describe_profile, profile_from, validate_profile
from src.prompts import SYSTEM_PROMPT
from src.retriever import build_retriever, retrieve as _retrieve
from src.catalog import _load_funds, list_example_funds as _list_example_funds
from src.tools import (
    analyze_portfolio as _analyze_portfolio,
    compare_funds as _compare_funds,
    get_fund_metrics as _get_fund_metrics,
)

_log = logging.getLogger(__name__)

#: How much of a retrieved passage the sources expander shows. The artifact keeps the
#: full text; this is only a display cut, derived at render time.
SNIPPET_CHARS = 300


def _turn_messages(all_messages: list, prior_count: int) -> list:
    """Only the messages this turn produced.

    The checkpointer hands back the whole thread, so collecting artifacts from it renders
    every previous turn's charts and tables again beneath each new answer. The v1
    sink was reset per turn; scoping has to be restored explicitly now that it is gone.
    """
    return all_messages[max(prior_count, 0):]


def _collect_artifacts(messages: list) -> dict:
    """Pull this run's sources and tool results off its own ToolMessages.

    Scoped to the message list handed in, so concurrent sessions cannot interfere.
    """
    sources: list[dict] = []
    tool_results: list[dict] = []
    # Tokens for the WHOLE turn, summed across every model call in it. A tool-calling turn
    # is several round trips, so per-call usage understates what the turn actually cost —
    # which is the trap that made a model advertising 8x cheaper input cost 4.5x more per
    # task. Absent on providers that do not report usage; recorded as None, never as zero.
    usage = {"input_tokens": 0, "output_tokens": 0, "model_calls": 0}
    seen_usage = False
    for message in messages:
        if type(message).__name__ == "AIMessage":
            usage["model_calls"] += 1
            meta = getattr(message, "usage_metadata", None)
            if meta:
                seen_usage = True
                usage["input_tokens"] += meta.get("input_tokens") or 0
                usage["output_tokens"] += meta.get("output_tokens") or 0
        artifact = getattr(message, "artifact", None)
        if not isinstance(artifact, dict):
            continue
        if artifact.get("kind") == "sources":
            sources.extend(artifact["sources"])
        elif artifact.get("kind") == "tool_result":
            tool_results.append({
                "tool": artifact["tool"],
                # The FULL result — what the app computed, and what the deterministic
                # acceptance checks assert against.
                "result": artifact["result"],
                # What the MODEL actually received, which is not the same thing:
                # `_model_view` strips the correlation and covariance matrices and
                # `_compare_model_view` reduces each row to ticker/return/Sharpe. Scoring
                # faithfulness against the full result lets an answer be judged supported
                # by figures the model was never shown — region and volatility among them
                # (Gate E). This is the tool's content verbatim, so there is no second
                # trimming implementation to drift out of step with the first.
                "model_content": str(getattr(message, "content", "") or ""),
            })
    if seen_usage:
        usage["total_tokens"] = usage["input_tokens"] + usage["output_tokens"]
    else:
        usage = {"model_calls": usage["model_calls"]}  # provider reported nothing
    return {"sources": sources, "tool_results": tool_results, "usage": usage}


def _model_view(result: dict) -> dict:
    """Trim heavy matrices before handing a tool result back to the model.

    The UI gets the full result (with correlation/covariance) from the tool artifact;
    the model only needs the scalars + a compact average-correlation summary.
    """
    if not isinstance(result, dict) or "error" in result:
        return result
    trimmed = {k: v for k, v in result.items() if k not in ("correlation", "covariance")}
    corr = result.get("correlation")
    if corr and len(corr) > 1:  # average off-diagonal correlation
        offdiag = [corr[i][j] for i in range(len(corr)) for j in range(len(corr)) if i != j]
        trimmed["average_correlation"] = round(sum(offdiag) / len(offdiag), 4)
    return trimmed


def _compare_model_view(result: dict) -> dict:
    """Headline metrics for the model; the UI keeps the full table.

    Trimming saves tokens, but it once trimmed away `window` and `assumptions` too — so the
    model was told to disclose a shortened comparison window it had never been shown, and
    wrote "over the past 10 years" over 84 months of data (BUGS.md BUG-12). Anything the
    model is REQUIRED to say must survive this function.
    """
    if not isinstance(result, dict) or "rows" not in result:
        return result
    rows = []
    for row in result["rows"]:
        if isinstance(row, dict) and "error" not in row:
            rows.append(
                {
                    "ticker": row.get("ticker"),
                    # The ready-made "Name — Region, Sub-type, TER x%" line. Without it the
                    # model receives two performance numbers per fund and nothing else, and
                    # comparing them is then the only thing it can do — which is exactly
                    # what it did: a global BOND fund was reported as having "less
                    # favourable risk-return characteristics" than a global EQUITY fund.
                    "mandate": row.get("mandate"),
                    "annualized_return": row.get("annualized_return"),
                    "sharpe_ratio": row.get("sharpe_ratio"),
                    # Volatility and drawdown are what "how the equities contrast with the
                    # bonds" is made of, and the prompt asks for exactly that. Omitting
                    # them did not save a call, it caused two: the model fetched each fund
                    # separately with get_fund_metrics to get the figures it had been told
                    # to discuss, and the standalone tables then contradicted the aligned
                    # comparison for the same fund (BUGS.md BUG-19). Four scalars per row
                    # against an extra network round trip is not a trade worth making.
                    "annualized_volatility": row.get("annualized_volatility"),
                    "max_drawdown": row.get("max_drawdown"),
                    "n_months": row.get("n_months"),
                }
            )
        else:
            rows.append(row)
    return {
        "period": result.get("period"),
        "rows": rows,
        "window": result.get("window"),
        # "These funds track DIFFERENT mandates, so neither is a better version of the
        # other." The prompt instructs the model to relay this whenever it is asked which
        # fund is better; trimming it away made that instruction unfollowable.
        "comparison_note": result.get("comparison_note"),
        "assumptions": result.get("assumptions"),
    }


def build_agent(checkpointer=None):
    """Build the agent: 10 tools (retrieval, catalog, profile read/write/clear, allocation,
    portfolio build, and 3 metric tools) + typed state + memory."""
    retriever = build_retriever()

    @tool(response_format="content_and_artifact")
    def search_knowledge_base(query: str) -> tuple[str, dict]:
        """Search the ETF / index-fund knowledge base for conceptual, educational
        context (TER, UCITS, diversification, correlation, MPT, rebalancing,
        replication, accumulating vs distributing, etc.). Returns relevant passages."""
        _log.info("knowledge search query: %s", query)
        context, docs = _retrieve(query, retriever)
        sources = [
            {
                "source": d.metadata.get("source", "?").split("/")[-1],
                # Full passage, not a snippet: faithfulness scoring needs the text the
                # answer was actually grounded in. The UI truncates at render time.
                "content": d.page_content,
                "snippet": d.page_content[:SNIPPET_CHARS],
            }
            for d in docs
        ]
        return context, {"kind": "sources", "sources": sources}

    @tool
    def list_example_funds(asset_class: str | None = None, region: str | None = None) -> dict:
        """List curated UCITS ETF tickers, optionally filtered by `asset_class` ("Equity",
        "Bond", "Commodity") and `region` ("Global", "Developed World", "Europe",
        "United States", "Emerging Markets", "Japan", "Asia-Pacific", "United Kingdom").

        Use this WHENEVER the user asks for a fund of some kind — "a European equity ETF",
        "something for emerging markets" — and answer from the result in the SAME reply.
        Never name a fund from memory, and never promise a list you do not then produce."""
        return _list_example_funds(asset_class=asset_class, region=region)

    @tool
    def set_profile(horizon_years: int, risk_band: str, runtime: ToolRuntime) -> Command:
        """Record the investor's profile for this session so it does not have to be
        restated. Call this AS SOON AS the user gives both their time horizon (in years)
        and their risk tolerance ('conservative', 'balanced' or 'growth' — map their words
        onto the nearest band). Later allocation questions then need no arguments."""
        try:
            profile = validate_profile(horizon_years, risk_band)
        except PolicyError as exc:
            return Command(
                update={"messages": [ToolMessage(str(exc), tool_call_id=runtime.tool_call_id)]}
            )
        _log.info("profile set: %s", describe_profile(profile))
        return Command(
            update={
                "profile": profile,
                "messages": [
                    ToolMessage(
                        f"Profile saved: {describe_profile(profile)}. "
                        "Use propose_allocation without arguments from here on.",
                        tool_call_id=runtime.tool_call_id,
                    )
                ],
            }
        )

    @tool
    def forget_profile(runtime: ToolRuntime) -> Command:
        """Erase the investor profile stored for this session.

        Call this when the user asks to clear, reset, forget or change their profile —
        "clear my profile", "forget what I told you", "start over". Saying the profile is
        cleared without calling this leaves it in place, and the next allocation silently
        uses the profile the user believes they removed.

        After this, treat the horizon and risk band in earlier messages as no longer
        applicable and ask for them again."""
        had = profile_from(runtime.state)
        _log.info("profile cleared by tool (was set: %s)", bool(had))
        return Command(
            update={
                "profile": None,
                # The message matters as much as the state. Nulling `profile` alone left the
                # horizon sitting in earlier turns with nothing to contradict it, and the
                # model answered from history twice. A tool it can query only helps if it
                # chooses to call one; a message in its context cannot be skipped.
                "messages": [
                    ToolMessage(
                        "Profile cleared. Nothing is stored for this session now — the "
                        "horizon and risk band mentioned earlier in this conversation no "
                        "longer apply. Ask for them again before any allocation.",
                        tool_call_id=runtime.tool_call_id,
                    )
                ],
            }
        )

    @tool
    def get_profile(runtime: ToolRuntime) -> dict:
        """The investor profile CURRENTLY stored for this session, or that none is stored.

        Call this before answering any question about the user's horizon or risk tolerance
        — "what is my horizon?", "remind me my profile". The conversation is not the
        profile: it may have been cleared since, and quoting an old message would report a
        profile the tools will not use."""
        profile = profile_from(runtime.state)
        if not profile:
            return {
                "profile_set": False,
                "note": "No profile is stored for this session. It was never set, or it "
                        "was cleared. Anything the user said earlier no longer applies — "
                        "ask them for their horizon and risk tolerance again.",
            }
        return {"profile_set": True, **profile, "summary": describe_profile(profile)}

    @tool(response_format="content_and_artifact")
    def propose_allocation(
        runtime: ToolRuntime,
        horizon_years: int | None = None,
        risk_band: str | None = None,
        current_tickers: list[str] | None = None,
        current_weights: list[float] | None = None,
    ) -> tuple[dict, dict]:
        """Compute a TARGET asset allocation from an investor profile, and the drift from a
        current portfolio if one is given. Use this for ANY question about what allocation
        to hold, what percentages, or whether a portfolio needs rebalancing.

        Call it before `build_portfolio` too: this returns the asset-class split and the
        policy version that the build then fills with named funds.

        `horizon_years` is the investment horizon in years (5+ only). `risk_band` is one of
        'conservative', 'balanced', 'growth' — map the user's stated risk posture onto the
        nearest band and say which mapping you used. With a profile already set for the
        session, call this with NO arguments. Optionally pass the current holdings
        (`current_tickers` + `current_weights`, catalog tickers only) to get
        percentage-point drift and whether the rebalancing trigger is breached.

        `horizon_years` is the investment horizon in years (5+ only). `risk_band` is one of
        'conservative', 'balanced', 'growth' — map the user's stated risk posture onto the
        nearest band and say which mapping you used. Optionally pass the current holdings
        (`current_tickers` + `current_weights`, catalog tickers only) to get
        percentage-point drift and whether the rebalancing trigger is breached.

        NEVER compute target percentages yourself — they come from here, along with the
        policy version that produced them."""
        # Fall back to the session profile when the model omits the arguments — the
        # reason the profile is state rather than something re-extracted every turn.
        stored = profile_from(runtime.state)
        if horizon_years is None or risk_band is None:
            if not stored:
                err = {"error": "No profile for this session yet. Ask the user for their "
                                "time horizon and risk tolerance, then call set_profile."}
                return err, {"kind": "tool_result", "tool": "propose_allocation", "result": err}
            horizon_years = stored["horizon_years"] if horizon_years is None else horizon_years
            risk_band = stored["risk_band"] if risk_band is None else risk_band

        result = _propose_allocation(
            horizon_years, risk_band, current_tickers, current_weights
        )
        return result, {"kind": "tool_result", "tool": "propose_allocation", "result": result}

    @tool(response_format="content_and_artifact")
    def build_portfolio(
        runtime: ToolRuntime,
        horizon_years: int | None = None,
        risk_band: str | None = None,
        equity_tickers: list[str] | None = None,
        bond_tickers: list[str] | None = None,
    ) -> tuple[dict, dict]:
        """Turn the profile into an ACTUAL portfolio: named funds with weights summing to
        100%. Use this for "build me a portfolio" and before any analysis of a portfolio
        YOU assembled. Defaults to one fund per sleeve; pass `equity_tickers` /
        `bond_tickers` to choose funds, and the sleeve weight is split evenly between them.

        NOT for "what allocation should I hold?" or "what percentages?" — that is
        `propose_allocation`, which produces the asset-class split this builds on.

        NEVER invent per-fund weights yourself — take `tickers` and `weights` from this
        result and pass them straight to analyze_portfolio."""
        stored = profile_from(runtime.state)
        if horizon_years is None or risk_band is None:
            if not stored:
                err = {"error": "No profile yet. Ask for the time horizon and risk "
                                "tolerance, then call set_profile."}
                return err, {"kind": "tool_result", "tool": "build_portfolio", "result": err}
            horizon_years = stored["horizon_years"] if horizon_years is None else horizon_years
            risk_band = stored["risk_band"] if risk_band is None else risk_band
        result = _build_portfolio(horizon_years, risk_band, equity_tickers, bond_tickers)
        return result, {"kind": "tool_result", "tool": "build_portfolio", "result": result}

    @tool(response_format="content_and_artifact")
    def get_fund_metrics(ticker: str, period: str = "5y") -> tuple[dict, dict]:
        """Metrics for EXACTLY ONE fund. For two or more funds, use `compare_funds`.

        Calling this once per ticker to build a comparison measures each fund over its
        OWN available history, so the figures cover different time windows and are not
        comparable — one fund gets 104 months and another 84, and the difference reads
        as performance. `compare_funds` aligns them; this tool cannot.

        Returns annualised return, volatility, Sharpe and max drawdown for one Yahoo
        ticker (European listings need an exchange suffix, e.g. VWCE.DE, IWDA.AS,
        SXR8.DE)."""
        result = _get_fund_metrics(ticker, period=period)
        return _model_view(result), {"kind": "tool_result", "tool": "get_fund_metrics", "result": result}

    @tool(response_format="content_and_artifact")
    def compare_funds(tickers: list[str], period: str = "5y") -> tuple[dict, dict]:
        """THE tool for comparing two or more funds. One call, all the tickers.

        Whenever the user names two or more funds together — "compare X and Y", "X vs Y",
        "which of these" — call this ONCE with every ticker (2-10, e.g.
        ['VWCE.DE', 'SXR8.DE']). It measures every fund over the months they all SHARE,
        which is what makes the comparison like-for-like, and reports which fund limited
        the window.

        Never assemble a comparison from repeated `get_fund_metrics` calls."""
        result = _compare_funds(tickers, period=period)
        return _compare_model_view(result), {"kind": "tool_result", "tool": "compare_funds", "result": result}

    @tool(response_format="content_and_artifact")
    def analyze_portfolio(
        tickers: list[str], weights: list[float], period: str = "5y"
    ) -> tuple[dict, dict]:
        """Analyse a weighted portfolio: weighted historical return / volatility /
        Sharpe / max drawdown plus the holdings' correlation. `weights` aligns to
        `tickers` and is normalised to sum to 1 (e.g. tickers=['IWDA.AS','EUNA.DE'],
        weights=[0.8, 0.2])."""
        result = _analyze_portfolio(tickers, weights, period=period)
        return _model_view(result), {"kind": "tool_result", "tool": "analyze_portfolio", "result": result}

    return create_agent(
        model=get_llm(),
        tools=[
            search_knowledge_base,
            list_example_funds,
            set_profile,
            get_profile,
            forget_profile,
            propose_allocation,
            build_portfolio,
            get_fund_metrics,
            compare_funds,
            analyze_portfolio,
        ],
        system_prompt=SYSTEM_PROMPT,
        state_schema=ResearchState,
        # Injected so the API can share one store across requests and tests can supply
        # their own. Defaults to the configured one, which keeps every existing caller
        # -- Streamlit and both evaluation scripts -- behaving exactly as before.
        checkpointer=checkpointer or get_checkpointer(),
    )


def current_profile(agent, thread_id: str) -> dict | None:
    """The profile the agent will actually use for this thread.

    Read rather than mirrored. Keeping a Streamlit copy meant two representations that had
    to be updated in step, and both batch-4 defects came from exactly that — clearing one
    and not the other, or starting a new thread and leaving the old copy on screen. With a
    single source those bugs are not fixed, they are unrepresentable.
    """
    return (agent.get_state({"configurable": {"thread_id": thread_id}}).values or {}).get("profile")


def clear_profile(agent, thread_id: str) -> None:
    """Erase the stored profile from the agent's own state.

    Dropping only the Streamlit mirror left ResearchState.profile in the checkpointer, so
    the next allocation used the profile the user had just cleared — and restored the
    sidebar from it. The button said one thing and the agent believed another.

    Also records the clearing IN the conversation. Nulling the state alone left the horizon
    sitting in earlier messages with nothing to contradict it, so the model answered "your
    horizon is 11 years" from history — twice. A tool it can query only helps if it chooses
    to call one; a message in its context cannot be skipped.

    Deliberately unguarded. `update_state` creates state even for a thread it has never
    seen, so there is no "nothing to clear" case to swallow — and a broad except here would
    turn a real checkpoint failure into a silent success, letting the UI show no profile
    while the agent kept one. That is the original bug wearing an error handler.
    """
    agent.update_state(
        {"configurable": {"thread_id": thread_id}},
        {
            "profile": None,
            "messages": [
                SystemMessage(
                    "The user cleared their stored profile. Any horizon or risk tolerance "
                    "mentioned earlier in this conversation NO LONGER APPLIES — do not "
                    "quote it back. If they ask, say the profile is not set and ask again."
                )
            ],
        },
    )


def stream_turn(agent, question: str, thread_id: str = "default") -> Iterator[dict]:
    """Run one turn, yielding progress events and finally the answer.

    This is the primary interface; `ask()` is a collector over it. The inversion matters
    because a callback cannot cross an HTTP boundary: an SSE endpoint needs to emit each step
    as it happens, while `ask()` needs a blocking tuple for the evaluation scripts. Both come
    from one traversal, so there is no second place for the artifact-scoping logic to live.

    Events are dicts with a `type`:

    - `{"type": "step", "phase": "call"|"result", "tool": str, "text": str}` — `text` is the
      ready-made Streamlit wording, `tool` and `phase` are there so a frontend can render its
      own without parsing the sentence.
    - `{"type": "done", "answer": str, "artifacts": dict}` — always emitted last.

    **Concurrency:** `prior_count` is read *before* streaming, so two turns interleaved on one
    thread would both slice from the same offset and cross each other's artifacts. Callers
    that can be concurrent — i.e. the API, not Streamlit — must serialise per thread.
    """
    started = perf_counter()
    _log.info("user prompt: %s", question)
    config = {"configurable": {"thread_id": thread_id}}
    # How much history already exists, so this turn's output can be isolated from it.
    try:
        prior_count = len(agent.get_state(config).values.get("messages", []))
    except Exception:  # no checkpoint for this thread yet
        prior_count = 0
    messages: list = []
    final_state: dict = {}
    for state in agent.stream(
        {"messages": [{"role": "user", "content": question}]},
        config=config,
        stream_mode="values",
    ):
        final_state = state
        messages = state.get("messages", messages)
        if not messages:
            continue
        last = messages[-1]
        kind = type(last).__name__
        if kind == "AIMessage":
            for call in getattr(last, "tool_calls", None) or []:
                name = call.get("name", "tool")
                _log.info("tool call: %s", name)
                yield {"type": "step", "phase": "call", "tool": name,
                       "text": f"🔧 calling `{name}`…"}
        elif kind == "ToolMessage":
            name = getattr(last, "name", "tool")
            yield {"type": "step", "phase": "result", "tool": name,
                   "text": f"✓ `{name}` returned"}

    answer = messages[-1].content if messages else ""
    artifacts = _collect_artifacts(_turn_messages(messages, prior_count))
    # Grounding check on the way out: any ticker the model introduced that traces to
    # neither the catalog, a tool result, nor the user's own words. Surfaced, never
    # silently stripped — see src/security.ungrounded_tickers.
    artifacts["ungrounded_tickers"] = ungrounded_tickers(
        answer,
        catalog={f["ticker"] for f in _load_funds()},
        tool_results=artifacts["tool_results"],
        user_text=question,
    )
    if artifacts["ungrounded_tickers"]:
        _log.warning("ungrounded tickers in answer: %s", artifacts["ungrounded_tickers"])
    # Session state travels out with the turn so the UI can show what the agent believes
    # about this conversation — and so the user can correct it.
    artifacts["profile"] = final_state.get("profile")
    artifacts["elapsed_s"] = perf_counter() - started
    yield {"type": "done", "answer": answer, "artifacts": artifacts}


def ask(agent, question: str, thread_id: str = "default", on_step=None) -> tuple[str, dict]:
    """Run one turn through the agent (streamed); returns (answer_text, turn_artifacts).

    `on_step(text)` is called with a short progress string for each tool call / result,
    so the UI can show live status instead of an opaque spinner.

    **Signature is load-bearing and must not change.** `app.py`,
    `scripts/acceptance_allocation.py` and `scripts/evaluate_faithfulness.py` all call this
    and unpack the tuple; the evaluation scripts are the project's evidence pipeline.
    """
    answer, artifacts = "", {}
    for event in stream_turn(agent, question, thread_id):
        if event["type"] == "step":
            if on_step:
                on_step(event["text"])
        elif event["type"] == "done":
            answer, artifacts = event["answer"], event["artifacts"]
    return answer, artifacts
