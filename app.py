"""Long-Term Portfolio Balancer — Streamlit chat UI.

The agent chooses among nine tools: knowledge-base retrieval, the fund catalog, the
session profile, the allocation policy, portfolio construction, and three
historical-metrics tools. Multi-turn memory via a thread-scoped checkpointer.

**The app renders the disclosures itself** — policy version, assumptions, drift and
shortened-window notices appear beside the numbers they govern rather than depending on
the model repeating them.

Not financial advice. Allocation guidance IS the product (the v1 "no recommendations"
rule is retired); what stays refused is prediction, market timing and execution.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

import plotly.graph_objects as go
import streamlit as st

from src.agent import ask, build_agent, clear_profile, current_profile
from src.basket import (
    WEIGHT_MAX, WEIGHT_MIN, WEIGHT_STEP, equal_weights, fund_size_display, normalise,
    total_display,
)
from src.catalog import EXAMPLE_FUNDS
from src.limits import send_block_reason
from src.security import check_user_input
from src.ui_prompts import analyze, compare, look_up_metrics
from src.tools import provenance_index, window_disclosure
from src.view import (
    card_label,
    dedupe_sources,
    num_cell,
    pct_cell,
    pct_suffix_cell,
    turn_cost_line,
    ungrounded_alert,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")

st.set_page_config(page_title="Long-Term Portfolio Balancer", page_icon="📊")


@st.cache_resource(show_spinner="Loading knowledge base and tools…")
def get_agent():
    return build_agent()


def _init_state() -> None:
    st.session_state.setdefault("history", [])  # [{role, content, artifacts?}]
    st.session_state.setdefault("thread_id", uuid.uuid4().hex)
    st.session_state.setdefault("last_ts", 0.0)
    st.session_state.setdefault("count", 0)
    st.session_state.setdefault("compare", [])  # tickers in the compare basket (plain state)


# Formatting lives in `src.view` so the React frontend cannot format differently. These
# wrappers keep the call sites below unchanged.
#
# One deliberate behaviour change: a non-finite value used to render as "nan%" / "nan",
# because `f"{float('nan'):.2%}"` happily produces that. It now renders "n/a" like any other
# absent number. Reachable for real — a zero-volatility holding gives a NaN Sharpe and an
# all-NaN correlation matrix — so this is a bug fix, not cosmetic drift.
def _pct(x) -> str:
    return pct_cell(x).display


def _num(x) -> str:
    return num_cell(x).display


# --- tool-result rendering --------------------------------------------------
def _metrics_table(result: dict) -> dict:
    return {
        "Metric": ["Annualised return", "Annualised volatility", "Sharpe ratio", "Max drawdown", "Months"],
        "Value": [
            _pct(result.get("annualized_return")),
            _pct(result.get("annualized_volatility")),
            _num(result.get("sharpe_ratio")),
            _pct(result.get("max_drawdown")),
            str(result.get("n_months", "—")),
        ],
    }


def _render_window_disclosure(result: dict) -> None:
    """Show the shortened-window sentence the tool composed, beside the numbers it governs.

    Rendered by the app rather than left to the model, for the same reason the policy version
    and the allocation assumptions are: the reader must see it whatever the model chose to
    write. Four attempts to verify the *answer* contained this disclosure failed in both
    directions before the check was replaced by rendering it (see `window_disclosure`).
    """
    note = window_disclosure(result)
    if note:
        st.warning(f"⏱️ {note}")


def _render_tool_result(tr: dict, key: str, show_provenance: bool = True) -> None:
    tool, result = tr["tool"], tr["result"]
    if not isinstance(result, dict) or "error" in result:
        st.warning(f"{tool}: {result.get('error', 'no result')}" if isinstance(result, dict) else str(result))
        return

    if tool in ("propose_allocation", "build_portfolio"):
        # Rendered by the app, not left to the model. The policy version and assumptions
        # are the disclosure that these percentages are an application policy rather than
        # research — too important to depend on whether the model chose to repeat them,
        # and it repeatedly did not.
        #
        # Two different tools land here and they show different things: sleeve targets plus
        # candidates, versus the holdings actually chosen. Labelling both "Target allocation"
        # made a turn that called both read as one card rendered twice.
        st.caption(f"{card_label(tool)} · policy `{result.get('policy_version', '?')}`")
        if result.get("profile_used"):
            st.markdown(f"**{result['profile_used'].capitalize()}.**")

        holdings = result.get("holdings")
        if holdings:
            st.table({
                "Fund": [h["ticker"] for h in holdings],
                "Sleeve": [h["sleeve"] for h in holdings],
                "Weight": [pct_suffix_cell(h.get("weight_pct")).display for h in holdings],
                "TER": [pct_suffix_cell(h.get("ter_pct")).display for h in holdings],
            })
            st.caption(f"Total: {result.get('total_weight_pct')}%")
        elif result.get("target_weights_pct"):
            targets = result["target_weights_pct"]
            pie = go.Figure(go.Pie(labels=list(targets), values=list(targets.values()), hole=0.4))
            pie.update_layout(title="Target sleeves", height=260, margin=dict(t=40, b=0, l=0, r=0))
            st.plotly_chart(pie, width="stretch", key=f"{key}_target")
            for sleeve, funds in (result.get("candidate_funds") or {}).items():
                st.caption(
                    f"**{sleeve} candidates:** "
                    + " · ".join(f"{f['ticker']} (TER {f['ter_pct']}%)" for f in funds)
                )

        if result.get("drift_summary"):
            st.caption("**Drift:** " + " · ".join(f"{k}: {v}" for k, v in result["drift_summary"].items()))
        # Headline disclosure in plain sight; the reasoning one click away. A paragraph
        # nobody finishes reading is not disclosure, however complete it is.
        #
        # The headline stays on EVERY card — it is the sentence saying these percentages are
        # app policy, and it belongs beside each set of numbers even when a turn shows two.
        # Only the long reasoning is deduplicated, by `provenance_index()`.
        st.caption(result.get("assumptions", ""))
        if show_provenance and result.get("assumptions_detail"):
            with st.expander("How these numbers were chosen"):
                st.caption(result["assumptions_detail"])

    elif tool == "get_fund_metrics":
        st.caption(f"📈 {result['ticker']} · {result['period']}")
        st.table(_metrics_table(result))
        _render_window_disclosure(result)
        st.caption(result.get("assumptions", ""))

    elif tool == "compare_funds":
        table: dict[str, list] = {"Ticker": [], "Ann. return": [], "Ann. vol": [], "Sharpe": [], "Max DD": [], "Months": []}
        row_errors = []
        for row in result.get("rows", []):
            ticker = row.get("ticker", "?")
            table["Ticker"].append(ticker)
            if "error" in row:
                for col in ("Ann. return", "Ann. vol", "Sharpe", "Max DD", "Months"):
                    table[col].append("—")
                row_errors.append(f"**{ticker}** — {row['error']}")
            else:
                table["Ann. return"].append(_pct(row["annualized_return"]))
                table["Ann. vol"].append(_pct(row["annualized_volatility"]))
                table["Sharpe"].append(_num(row["sharpe_ratio"]))
                table["Max DD"].append(_pct(row["max_drawdown"]))
                table["Months"].append(str(row["n_months"]))
        st.caption(f"📊 Comparison · {result.get('period', '')}")
        st.table(table)
        _render_window_disclosure(result)
        for err in row_errors:  # surface per-row failures (— in the table) explicitly
            st.warning(err)

    elif tool == "analyze_portfolio":
        st.caption("🧪 Portfolio (historical)")
        _render_window_disclosure(result)
        c1, c2 = st.columns(2)
        with c1:
            pie = go.Figure(go.Pie(labels=result["tickers"], values=result["weights"], hole=0.4))
            pie.update_layout(title="Allocation", height=300, margin=dict(t=40, b=0, l=0, r=0))
            st.plotly_chart(pie, width="stretch", key=f"{key}_pie")
        with c2:
            heat = go.Figure(
                go.Heatmap(
                    z=result["correlation"], x=result["tickers"], y=result["tickers"],
                    zmin=-1, zmax=1, zmid=0, colorscale="RdBu", reversescale=True,
                    text=result["correlation"], texttemplate="%{text:.2f}", showscale=False,
                )
            )
            # Label room on both axes, and row 0 at the top so self-correlations sit on the
            # main diagonal (Plotly draws row 0 at the bottom by default).
            heat.update_layout(
                title="Correlation", height=300, margin=dict(t=40, b=60, l=80, r=0),
                yaxis=dict(autorange="reversed"),
            )
            st.plotly_chart(heat, width="stretch", key=f"{key}_heat")
        st.table(_metrics_table(result))
        st.caption(result.get("assumptions", ""))

    else:
        # The terminal branch this chain never had. A tool added without a branch above used
        # to render NOTHING — no card, no numbers, and no shortened-window disclosure, all
        # silently, while the AST test guarding this function stayed green because it only
        # checks the three tool names it already knows. Failing loudly is the whole point:
        # a forgotten branch becomes a visible formatting gap rather than a silent
        # compliance one.
        st.warning(f"⚠️ `{tool}` has no display format yet — showing what is known.")
        _render_window_disclosure(result)
        st.json(result, expanded=False)
        if result.get("assumptions"):
            st.caption(result["assumptions"])


def _render_turn_cost(usage: dict | None, elapsed_s: float | None) -> None:
    """Token usage and elapsed time for the whole turn.

    A tool-calling turn is several round trips and each one resends the context, so the
    visible answer is a fraction of what the turn cost: one measured turn made 3 model calls
    and 13,785 input tokens against 893 output. Reporting the last call would understate it
    by roughly the number of tools used.

    Deliberately NOT priced. Turning tokens into money needs a per-model rate table that goes
    stale the moment the model changes, and OpenRouter's own cost field does not reach us
    through `usage_metadata`. Showing counts that are true beats showing a currency figure
    that quietly is not.
    """
    line = turn_cost_line(usage, elapsed_s)
    if line:
        st.caption(line)


def _render_artifacts(artifacts: dict | None, key: str) -> None:
    if not artifacts:
        return
    # Grounding warning first — if the assistant named a fund it cannot account for, the
    # reader needs to know that before they read anything else in the answer.
    grounding = ungrounded_alert(artifacts.get("ungrounded_tickers"))
    if grounding:
        st.warning(grounding.text)
    tool_results = artifacts.get("tool_results", [])
    provenance_at = provenance_index(tool_results)
    for i, tr in enumerate(tool_results):
        _render_tool_result(tr, key=f"{key}_{i}", show_provenance=(i == provenance_at))
    _render_turn_cost(artifacts.get("usage"), artifacts.get("elapsed_s"))
    unique = dedupe_sources(artifacts.get("sources"))
    if unique:
        with st.expander(f"📚 Sources ({len(unique)})"):
            for i, s in enumerate(unique, 1):
                st.markdown(f"**{i}. {s.source}**")
                st.caption(s.snippet + "…")


def _send_block_reason() -> str | None:
    """Rate-limit / quota gate shared by the chat input and the quick-look-up picker.

    The rule itself lives in `src.limits` so the API applies the same thresholds and wording;
    this only supplies the counters, which in Streamlit are per-session and reload-resettable.
    """
    return send_block_reason(
        count=st.session_state.count,
        last_ts=st.session_state.last_ts,
        now=time.time(),
    )


def run_turn(text: str) -> None:
    """Append the user message, run the agent, append the reply. Caller triggers rerun."""
    st.session_state.last_ts = time.time()
    st.session_state.count += 1
    st.session_state.history.append({"role": "user", "content": text})
    status = st.status("Thinking…", expanded=True)
    try:
        with status:
            answer, artifacts = ask(
                get_agent(),
                text,
                st.session_state.thread_id,
                on_step=lambda s: status.write(s),
            )
        status.update(label="Done", state="complete")
    except RuntimeError as exc:  # configuration (e.g. missing API key) — message is user-safe
        status.update(label="Configuration error", state="error")
        logger.error("config error: %s", exc)
        answer, artifacts = f"⚠️ {exc}", None
    except Exception as exc:  # network / API / provider errors — never show a raw trace
        status.update(label="Failed", state="error")
        logger.exception("agent turn failed")
        if "402" in str(exc) or "requires more credits" in str(exc):
            # Distinguishable and actionable: "temporarily unavailable" sends the user to
            # check their wifi when the real fix is topping up an API key.
            st.session_state.history.append({
                "role": "assistant",
                "content": "⚠️ The API key has run out of credit, so the model could not be "
                           "reached. Top it up and try again — nothing else is wrong.",
            })
            return
        answer, artifacts = (
            "The assistant is temporarily unavailable (network or API error). Please try again.",
            None,
        )
    st.session_state.history.append({"role": "assistant", "content": answer, "artifacts": artifacts})


def _rebalance_weights() -> None:
    """Reset the basket to equal weights (on_click context — before widgets re-render)."""
    each = equal_weights(len(st.session_state.compare))
    for t in st.session_state.compare:
        st.session_state[f"w_{t}"] = each


def _add_to_compare(ticker: str | None) -> None:
    """Add a ticker to the compare basket (on_click callback — runs before the rerun)."""
    if ticker and ticker not in st.session_state.compare:
        st.session_state.compare.append(ticker)
        _rebalance_weights()
        st.toast(f"Added {ticker} to compare ({len(st.session_state.compare)} in basket)")


def _remove_from_compare(ticker: str) -> None:
    """Remove a ticker from the basket and re-balance the remaining weights."""
    if ticker in st.session_state.compare:
        st.session_state.compare.remove(ticker)
        _rebalance_weights()


# --- app --------------------------------------------------------------------
_init_state()

st.title("📊 Long-Term Portfolio Balancer")
st.caption(
    "Builds and reviews long-term UCITS ETF / index-fund portfolios: asset-class splits, "
    "candidate funds, and rebalancing against a target. All figures are **historical**. "
    "No return predictions, no market timing, no trade execution — "
    "educational software, **not financial advice**."
)

with st.sidebar:
    # The agent's session state, shown rather than hidden. State the user cannot see or
    # correct is a liability: if the risk band was mapped wrongly from their words, every
    # allocation after it is wrong too, and silently so.
    _profile = current_profile(get_agent(), st.session_state.thread_id)
    st.header("Your profile")
    if _profile:
        st.success(
            f"**{_profile['horizon_years']}-year** horizon · "
            f"**{_profile['risk_band']}** risk\n\n"
            f"_band: {_profile['horizon_band']}_"
        )
        st.caption("Used for allocation questions without you restating it.")
        if st.button("Clear profile", use_container_width=True):
            clear_profile(get_agent(), st.session_state.thread_id)
            st.rerun()
        # Say what the button does. It stops the saved profile being used; it does not
        # remove what you typed from the conversation, and the assistant can still read it
        # there. Only a new chat starts from nothing.
        st.caption(
            "Clearing stops the saved profile being used. Your earlier messages still "
            "mention it — start a **new chat** to leave it behind entirely."
        )
    else:
        st.info(
            "Not set yet. Tell the assistant your **time horizon** and **risk tolerance** "
            "(conservative / balanced / growth) and it will remember them for this session."
        )

    st.divider()
    st.header("About")
    st.markdown(
        "Ask about **concepts** (TER, UCITS, diversification, rebalancing, MPT) or "
        "request **historical metrics** for a fund, a comparison, or a weighted "
        "portfolio. You can query **any** Yahoo Finance ticker — European listings "
        "need a suffix (e.g. `.DE`, `.AS`, `.L`)."
    )
    st.subheader("Quick look-up")
    classes = ["All"] + sorted({str(f.get("asset_class") or "Other") for f in EXAMPLE_FUNDS})
    asset_class = st.selectbox("Asset class", classes)
    pool = [
        f
        for f in EXAMPLE_FUNDS
        if asset_class == "All" or str(f.get("asset_class") or "Other") == asset_class
    ]
    regions = ["All"] + sorted({str(f.get("region") or "Other") for f in pool})
    region = st.selectbox("Region", regions)
    pool = [f for f in pool if region == "All" or str(f.get("region") or "Other") == region]
    pool = sorted(pool, key=lambda f: f.get("size") or -1, reverse=True)  # biggest funds first

    _by_ticker: dict[str, dict[str, Any]] = {
        str(f["ticker"]): f for f in pool if f.get("ticker")
    }
    _labels: dict[str, str] = {
        ticker: f"{ticker} — {str(f.get('name') or ticker)}"
        for ticker, f in _by_ticker.items()
    }
    fund_options: list[str] = list(_labels)

    def _format_fund_option(ticker: Any) -> str:
        key = str(ticker)
        return _labels.get(key, key)

    picked = st.selectbox(
        f"Fund ({len(pool)})",
        options=fund_options,
        index=None,
        format_func=_format_fund_option,
        placeholder="Search funds…",
    )
    if picked:
        fund = _by_ticker[picked]
        st.caption(" · ".join(t for t in (fund.get("asset_class"), fund.get("region"), fund.get("sub_type")) if t))
        meta = []
        size = fund.get("size")
        if size:
            meta.append(fund_size_display(size))
        if fund.get("ter") not in (None, ""):
            meta.append(f"TER {fund['ter']}")
        if fund.get("distribution"):
            meta.append(str(fund["distribution"]))
        if fund.get("isin"):
            meta.append(fund["isin"])
        if meta:
            st.caption(" · ".join(meta))
    period = st.selectbox("Period (used by all actions)", ["1y", "2y", "5y", "10y"], index=2, key="period")
    col_look, col_add = st.columns(2)
    look = col_look.button("Look up metrics", disabled=picked is None, width="stretch")
    col_add.button(
        "➕ Add to compare",
        disabled=picked is None,
        width="stretch",
        on_click=_add_to_compare,
        args=(picked,),
        help="Pick a fund above first, then add it to the Compare basket below.",
    )
    if look:
        block = _send_block_reason()
        if block:
            st.warning(block)
        else:
            run_turn(look_up_metrics(picked, period))
            st.rerun()
    st.caption("Any Yahoo ticker also works in chat.")

    # --- Basket: a pure session-state list (no widget owns it, so it can't be reset on
    # rerun) driving two deterministic actions — Compare (compare_funds) and Analyze
    # portfolio (analyze_portfolio), the latter using the per-fund weights. ---
    st.subheader("Compare or build a portfolio")
    _cmp_labels = {f["ticker"]: f"{f['ticker']} — {f['name']}" for f in EXAMPLE_FUNDS}
    basket = st.session_state.compare
    weights: dict[str, float] = {}
    if basket:
        st.caption("Set weights only if you'll **Analyze portfolio** (Compare ignores them):")
        for t in list(basket):
            c1, c2, c3 = st.columns([3, 2, 1])
            c1.caption(_cmp_labels.get(t, t))
            st.session_state.setdefault(f"w_{t}", equal_weights(len(basket)))
            weights[t] = c2.number_input(
                f"{t} weight %", min_value=WEIGHT_MIN, max_value=WEIGHT_MAX, step=WEIGHT_STEP,
                key=f"w_{t}", label_visibility="collapsed",
            )
            c3.button(
                "✕", key=f"rm_{t}", help="Remove from basket",
                on_click=_remove_from_compare, args=(t,),
            )
        st.caption(
            f"Weights total {total_display(sum(weights.values()))}% "
            "— normalised to 100% automatically."
        )
    else:
        st.caption("Empty — pick a fund above and click ➕ Add to compare.")
    st.caption(f"Period: **{period}** (change it under Quick look-up above).")

    too_many = len(basket) > 10
    b1, b2 = st.columns(2)
    if b1.button("Compare", type="primary", disabled=len(basket) < 2, width="stretch"):
        block = _send_block_reason()
        if too_many:
            st.warning("Please use at most 10 funds at once.")
        elif block:
            st.warning(block)
        else:
            run_turn(compare(list(basket), period))
            st.rerun()
    if b2.button("Analyze portfolio", disabled=len(basket) < 2, width="stretch"):
        block = _send_block_reason()
        if too_many:
            st.warning("Please use at most 10 funds at once.")
        elif block:
            st.warning(block)
        else:
            pf_tickers = list(basket)
            pf_weights = normalise(weights, pf_tickers)  # exact normalised fractions
            run_turn(analyze(pf_tickers, pf_weights, period))
            st.rerun()
    if basket and st.button("Clear basket"):
        st.session_state.compare = []
        st.rerun()

    if st.button("🔄 New chat"):
        st.session_state.history = []
        st.session_state.thread_id = uuid.uuid4().hex
        st.session_state.count = 0
        st.session_state.compare = []
        st.rerun()

for idx, msg in enumerate(st.session_state.history):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg["role"] == "assistant":
            _render_artifacts(msg.get("artifacts"), key=f"msg{idx}")

if prompt := st.chat_input("Ask about ETFs, fund metrics, or a portfolio…"):
    error = check_user_input(prompt) or _send_block_reason()
    if error:
        st.warning(error)
    else:
        run_turn(prompt)
        st.rerun()
