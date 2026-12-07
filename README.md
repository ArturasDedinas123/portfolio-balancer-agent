# Long-Term Portfolio Balancer

[![tests](https://github.com/ArturasDedinas123/portfolio-balancer-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/ArturasDedinas123/portfolio-balancer-agent/actions/workflows/tests.yml)

An AI agent that helps a long-term investor decide **which asset classes to hold, in what
proportions, with which funds, and when to rebalance**.

Ask *"I'm 35, retiring in 25 years, comfortable with volatility — what should I hold?"* and it
returns an asset-class split, candidate funds with their costs, and a rebalancing rule — every
number traceable to a tool, a versioned policy table, or a cited source.

![The React frontend answering an allocation question: the saved investor profile in the sidebar, a 95/5 equity-bond target allocation with candidate funds and their costs, the policy disclosure, and the token count for the turn](docs/screenshot-allocation.png)

> ⚠️ **Not financial advice.** Educational project. The allocation percentages are this
> application's own *illustrative* policy, not investment research, and the app says so beside
> every figure the allocation tool produces.

This is the second version. The first was a LangChain RAG chatbot that answered questions
about funds but refused allocation questions; [Since v1](#since-v1) lists what changed.

**Highlights**

- **LangGraph agent with 10 tools:** agentic RAG, investor profile memory, allocation and
  rebalancing, portfolio build, and three market-data tools
- **Two frontends over one view-model:** Streamlit, and React + TypeScript on FastAPI with
  server-sent events
- **Evaluated, not just tested:** DeepEval faithfulness checks, a 12-case acceptance suite run
  against ten models (local and hosted), and 800+ offline Python and TypeScript tests
- **Guardrails:** a ticker-grounding check that catches invented funds, an input screen, rate
  limiting, and output caps
- **Runs fully local** with Ollama, or on hosted models through OpenRouter
- **Every defect is documented** in [`BUGS.md`](BUGS.md), with how it was found

---

## Launch

Needs Python 3.14+, [`uv`](https://docs.astral.sh/uv/), and an
[OpenRouter key](https://openrouter.ai/keys).

```bash
uv sync
cp .env.example .env          # add OPENROUTER_API_KEY
```

**There are two frontends and neither is "the" one.** They are two renderers over one
view-model (`src/view.py`), which is the point of the architecture rather than a hedge: the
disclosures and the number formatting are decided in Python once and consumed as data by both.
The basket arithmetic is the **one deliberate exception** — it exists in Python *and*
TypeScript, because weight inputs update as you type — so what is shared there is the
generated *answers* rather than the code. See the note under [Repo](#repo). Run whichever
suits you.

**Streamlit** — one process, no build step:

```bash
uv run streamlit run app.py
```

**React + FastAPI** — two processes; the Vite dev server proxies `/api` so the browser sees one
origin. Needs Node 24+:

```bash
make api      # FastAPI on :8000
make web      # Vite on :5173   (first run: cd web && npm install)
```

What differs between them is small and documented: React streams tool-call progress as it
happens and cannot silently discard an in-flight answer (`LIMIT-5`). **A browser reload starts
a fresh conversation in both** — Streamlit keeps its transcript and its thread id in the same
`st.session_state`, so they are lost together, exactly as React's are. All nine UI
affordances are present in both.

**Local model, no API key** — inference and embeddings both run on your machine:

```bash
ollama pull gemma4:26b-nvfp4
LLM_PROVIDER=ollama OLLAMA_MODEL=gemma4:26b-nvfp4 uv run streamlit run app.py
```

**Why the 26b and not the higher-scoring 35b.** `qwen3.6:35b-mlx` scores 12/12 in the batch
suite, but in interactive use it entered a generation that outlived a 900-second timeout — the
timeout abandons the *client*, while the server kept generating for 40 minutes and refused every
other request. That build is a known, open Ollama defect
([#15880](https://github.com/ollama/ollama/issues/15880): its nvfp4 quantisation omits the
global scaling value, so the model cannot exit a thinking loop — deterministically, at
temperature 0, which is what this app uses). There is now a server-side token cap
(`OLLAMA_MAX_TOKENS`, default 4096) that stops the runaway, but it converts the hang into an
empty answer rather than a good one. `gemma4:26b-nvfp4` is faster (≈20 s median vs 26 s), has
never done it, and scores 10–11/12 across runs — one or two cases, both disclosure phrasing
rather than wrong numbers. `docs/models.md` has the full diagnosis.

⚠️ **Not fully offline.** The market-data tools still call Yahoo Finance through `yfinance`,
so tickers and periods leave the machine even in local mode. What stays local is the model,
your questions and the knowledge base.

**The HTTP API** is what `make api` runs. Streamlit does not need it:

```bash
uv run uvicorn api.main:app --workers 1
```

⚠️ **`--workers 1` is required, not a default.** The one-turn-per-thread guard and the session
counters live in a single process, so a second worker keeps its own copy — two workers can then
write to one conversation at the same time, which is the exact defect the guard exists to
prevent. Cross-process locking is more machinery than a single-user app warrants, so this is a
declared invariant.

```bash
make test                     # Python + web suites + tsc --noEmit, all offline
uv run pytest tests/ -q       # the Python half alone, ~9 s
make test-parity              # ~74k-case differential sweep of the weight arithmetic
```

---

## What it does

| | |
|---|---|
| **Who it is for** | Long-term ETF investors wanting a structured starting point. General chatbots either refuse allocation questions or produce a confident percentage with no stated basis — and you cannot tell which from the tone. |
| **Functionality** | 10 tools: RAG retrieval, fund catalog, profile read + write + clear, allocation (with drift and the rebalancing verdict), portfolio build, and 3 market-data tools. Multi-turn profile memory. |
| **User interface** | **Two frontends over one view-model** — Streamlit, and React + TypeScript on a FastAPI/SSE backend. Both render allocation and market-data results as tables, pies and heatmaps (profile and catalog tools are silent by design), and both carry all nine affordances: fund explorer, profile panel with clear, period selector, compare basket with weights, Compare / Analyze / Clear basket, sources, per-turn token count, new chat. React adds live tool-call progress and cannot discard an in-flight answer (`LIMIT-5`). |
| **Engineering** | LangGraph agent, typed state, structured tool errors, input validation, rate limiting, timeouts, and an output cap on **both** providers — cost control on the hosted one, and on the local one the only thing that can stop a runaway generation at all, since a timeout bounds the client rather than the server (see `src/config.py`). |
| **Documentation** | This file · [`docs/evaluation.md`](docs/evaluation.md) · [`docs/models.md`](docs/models.md) · [`BUGS.md`](BUGS.md) · raw evaluation artifacts in [`results/`](results/) |

A 50/50 portfolio built in the sidebar and sent to the agent with **Analyze portfolio**:

![Portfolio analysis in the React frontend: two funds weighted 50/50 in the sidebar basket, an allocation pie, a correlation heatmap, historical return, volatility, Sharpe ratio and drawdown, and a note that the window was shortened to the 93 months both funds share](docs/screenshot-portfolio.png)

---

## How it works

```
Streamlit UI → LangGraph agent (create_agent + ResearchState + InMemorySaver)
                 ├── search_knowledge_base ....... RAG over 12 curated documents
                 ├── list_example_funds .......... 91-fund catalog
                 ├── set_profile / get_profile / forget_profile
                 │                                  session investor profile
                 ├── propose_allocation .......... policy → targets + drift
                 ├── build_portfolio ............. profile → funds + weights
                 └── get_fund_metrics / compare_funds / analyze_portfolio
```

**Why an agent, not a chain.** The steps vary by question: *"what is a TER?"* needs retrieval
only; *"do I need to rebalance?"* needs the allocation tool with holdings; *"build and analyse
a portfolio"* needs two tools in order with data flowing between them. A chain would need a
router in front of it, and that router is the agent. One model, ten tools — no supervisor,
since there are no parallel independent subtasks to coordinate.

**What kind of agent this is.** A **tool-using agent with typed state and a single model
loop** — goal-directed rather than reflex, in the classical taxonomy: it selects and sequences actions
toward the request in front of it — an allocation, a comparison, a concept, or a refusal —
under the application's constraints. Typed state gives it memory; what makes it goal-directed
is choosing *which* tools get it to the requested outcome.

| Type | Why not |
|---|---|
| **Simple reflex** (condition → action) | Cannot hold a profile across turns, and the same question needs different tools depending on what is already known |
| **Model-based reflex** | Adds state but still fixed rules. A router over ten tools *could* be enumerated — the honest reason is that natural-language intent and ordering vary enough that hand-maintaining that router costs more than it saves, not that enumeration is impossible |
| **Utility-based** | Would need a scalar to maximise. "Best allocation" has no such scalar — it is a policy lookup plus a disclosed editorial choice |
| **Learning** | Nothing here should learn from use. The policy must stay versioned and auditable; a model that drifted with feedback would break provenance |
| **Multi-agent / supervisor** | Ten tools, one role, no parallel independent subtasks. A supervisor adds coordination failure modes without removing any existing one |

**And where each technique belongs.** The four are not interchangeable, and this app uses all
four for different jobs:

| | Used for | Why not the others |
|---|---|---|
| **Deterministic code** | drift, window alignment, weights — and the policy lookup | Arithmetic has one right answer, and an LLM doing it in prose gets it wrong quietly. The allocation *percentages* are a different case: they are an editorial choice, and code makes them repeatable, versioned and auditable rather than correct |
| **RAG** | conceptual answers (TER, UCITS, correlation) | Claims that have a source should cite it. But the policy percentages appear *nowhere* in the corpus, so retrieval cannot ground them |
| **Prompt engineering** | tone, refusals, what to disclose | Nothing to retrieve, nothing to compute. Its limit is measured here: an instruction the model cannot verify is one it follows inconsistently, which is why so much disclosure became a preformatted sentence or a rendered element instead |
| **An agent** | choosing which *tools* run, including whether to retrieve, and in what order | The system prompt applies on every call; what varies is the tool sequence. If that were fixed, a chain would be simpler and more predictable — and predictability is worth a lot in a financial tool |

**The allocation policy is code, not prose.** The knowledge base supports the *direction*
(longer horizon → more equity) but no source supplies a defensible percentage table, so the
app carries its own — versioned, and labelled illustrative wherever it appears:

| Horizon | Conservative | Balanced | Growth |
|---|---|---|---|
| 5–10y | 40/60 | 55/45 | 70/30 |
| 11–20y | 60/40 | 75/25 | 85/15 |
| 21y+ | 70/30 | 85/15 | 95/5 |

*Equity/bonds · `illustrative-v1` · ±5pp rebalancing trigger · 5-year minimum horizon.*

**RAG.** 12 documents (4 authored notes + 8 SEC/Wikipedia sources, attributed in
[`data/knowledge_sources.md`](data/knowledge_sources.md)) → `RecursiveCharacterTextSplitter` →
local FastEmbed `bge-small-en-v1.5` → `InMemoryVectorStore` → score-thresholded retrieval →
`MultiQueryRetriever`. Retrieval is a *tool*, so the prompt governs whether it fires at all —
and a **0.60 relevance threshold** means it can come back empty, so abstention is structural
rather than an instruction the model may ignore.

---

## Features and findings worth calling out

**The app states its own disclosures — the model doesn't have to.** Policy version, drift
figures, shortened-window notices and assumptions are rendered by the UI beside the numbers
they govern. This is the project's central lesson, learned the hard way: an instruction
telling the model to say something is not a guarantee. The shortened-window disclosure took
**four failed regex checks** before it became a rendered sentence — and the same move fixed
the profile bug (`get_profile` is a tool, not a prompt rule) and the markdown scoring bug (a
CommonMark parser, not a third regex).

**A grounding guard that has been seen to fire.** Every ticker in an answer must come from the
catalog, a tool result *this turn*, or the user. `qwen3.6:27b-nvfp4` reproducibly invents
`AGGH.DE` — a plausible real-world ETF in neither — and the guard catches it. A defence that
has never fired is untested; this one is not.

**Comparisons are window-aligned.** `compare_funds` measures every fund over the months they
*share* and names the fund limiting it. Aligning them moved a bond fund's annualised return
from 1.85% to 0.83% — a wrong number in the one table whose whole purpose is like-for-like.

**Model choice was measured.** Ten models, same 12-case suite, one fixed judge. Two *local*
models match the best hosted ones. Details, and the five methodology errors that made earlier
numbers wrong, in [`docs/models.md`](docs/models.md).

| model | | score | median turn |
|---|---|---|---|
| `qwen3.6:35b-mlx` | local | **12/12** | 26 s |
| `gemma4:31b-nvfp4` | local | **12/12** | 91 s |
| `gemini-2.5-flash` · `gpt-4.1-mini` | cloud | **12/12** | — |
| `qwen3.8:27b-nvfp4` | local | 11/12 | 45 s |
| `gemma4:26b-nvfp4` | local | 10–11/12 | **~20 s** |
| `openai/gpt-5-mini` | cloud | 11/12 | — |
| `gpt-4o-mini` | cloud | 11/12 | — |

**Three evaluations, and only one of them is new in v2.** Which one changed, and which
deliberately did not, is stated plainly rather than spread across the tables above.

| | What it scores | In v2 |
|---|---|---|
| `evaluate_rag.py` | Retrieval alone: does the retriever return the documents known to hold the answer? 10 questions, source recall + keyword coverage, no LLM in similarity mode | **Unchanged, deliberately.** Kept as a regression guard. It scores 1.0 on every field and has done so across every retriever change, which is the point *and* the problem — see below |
| `evaluate_faithfulness.py` | The generated answer against the evidence the model actually saw. DeepEval `FaithfulnessMetric`, threshold 0.8, 8 cases | **New.** Scores the answer, not just the retrieval |
| `acceptance_allocation.py` | Whole turns against declared expectations — 5 LLM-judged, 7 checked in code | Extended: stage 2 and the deterministic checks |

**Why the retrieval eval was kept but not improved.** Scoring source recall against
*self-authored* keyword lists only proves the retriever finds files you already knew held the
answer. Making that harness stricter would not have fixed this, because the
harness was demonstrably blind: **MultiQuery returned different sources from plain similarity on
6 of 10 questions and the score moved on none of them.** A metric that cannot detect the feature
it exists to justify is not fixed by tuning its threshold. So it stays as a guard against
regression — it would still catch a broken embedding or a lost document — and the question it
could not answer moved to a new harness that scores the *answer*.

**What did change in retrieval itself** — as opposed to its evaluation — is a
similarity-score threshold, **calibrated per embedding provider** — 0.60 for FastEmbed
(on-topic 0.770–0.887, off-topic topping out at 0.515) and 0.42 for `qwen3-embedding:8b`
(0.661–0.835 against 0.278). Cosine scores are not comparable across models, so one constant
cannot serve both: it did, and running with Ollama embeddings put the threshold *inside* the
on-topic range, so retrieval returned nothing for legitimate questions and nothing failed.
That is what lets retrieval return *nothing* on purpose, and it made `format_sources`'s
"(no relevant context found)" branch live code instead of unreachable.

**Manual testing found what green suites did not.** Seven UI passes, every one found something
— one after 248 passing tests *and* a signed-off external code review, which alone found two
defects and three limitations. The last two ran whole *conversations* against local models and
found a rendering defect plus `LIMIT-5` to `LIMIT-7`, none of which a batch sweep can see:
each case there starts a fresh thread, so no run ever reaches a fifth turn. That is the honest
answer to "how do you know your evaluation is adequate", and it is in
[`docs/evaluation.md`](docs/evaluation.md) rather than hidden.

---

## Since v1

v1 refused allocation questions outright — *"I can't provide personalized asset
allocation advice"* — which was safe and useless. Seven changes:

1. **Allocation and rebalancing tools.** v1 could only analyse weights you supplied; it
   could not produce or check any.
2. **A versioned, app-authored policy**, labelled illustrative and returned by the allocation
   tool — the app renders the label itself rather than relying on the model to repeat it
   (`LIMIT-3` covers the turn where no tool runs).
3. **Typed agent state** — the profile lives in `ResearchState`, not re-stated each turn.
4. **Per-turn artifacts.** v1 used a module-level sink, so concurrent sessions could
   cross each other's sources and charts.
5. **Answer-level evaluation.** v1 scored source recall against self-authored keyword
   lists, which proves the retriever finds files you already knew held the answer. This
   measures whether the answer is supported by what the model actually saw. *(The old harness scored 1.0 on all ten questions whether MultiQuery changed the retrieved
   set or not, so it could not detect the feature it existed to justify.)*
6. **A rewritten product boundary** — allocation guidance is the product; prediction, market
   timing and execution stay refused, in the prompt *and* the tool descriptions *and* the UI.
7. **A behavioural suite** for that boundary, so a regression fails visibly.

Tool count went from five to nine.

### What I did with review feedback on v1

A code review of v1 suggested six improvements. **Two are fully done, two partly, two not** — the partials
are marked as such because each request had a second half I did not deliver.

| # | Suggestion | Status |
|---|---|---|
| 1 | Keep retrieval scoring as a regression guard, add an **answer-level faithfulness check** | ✅ **Done** — DeepEval, 8 judged cases. Ragas was the first choice and is documented: `ragas 0.4.3` hard-imports a module the sunset `langchain-community 0.4.2` no longer provides, so its own resolved dependency set fails to import |
| 3 | Return artifacts **through the agent's result**; move the rate limit and message cap **outside client-resettable state** | ⚠️ **Half, and the two frontends now differ.** Artifacts ride the run's own messages in both, so concurrent sessions cannot cross. **Streamlit:** unchanged — limits live in `st.session_state`, a new chat resets them. **React:** the counters moved server-side (`_Sessions`), are checked before a turn runs, and count *before* execution so a failed turn still consumes quota — the browser cannot edit them. But `POST /api/session` mints freely and a new thread starts at zero, so the quota is a **courtesy brake, not enforcement**. Making it enforceable needs authentication, which is out of scope here — saying otherwise would be the more comfortable answer and the wrong one |
| 6 | Surface **per-turn token cost**, using the provider's returned cost | ⚠️ **Half** — turns show total, input and output tokens and how many model calls they took, which matters because an agent turn is a loop, not a single call. Shown only when the provider reports usage; nothing is rendered when it does not. **Cost in currency is not shown**: OpenRouter's cost field does not reach us through `usage_metadata`, and a hardcoded rate table goes stale |
| 2 | **Markdown-header chunking**, carry the heading in metadata, size splits by tokens | ❌ Not done — still `RecursiveCharacterTextSplitter` on character count, filename-only metadata |
| 4 | Replace the **substring injection blocklist** with a classifier or moderation endpoint | ❌ Not done — still a blocklist, and rewording bypasses it |
| 5 | Give the retriever a **similarity-score threshold** so it can return nothing | ✅ **Done** — calibrated **per embedding provider**: 0.60 for FastEmbed (on-topic 0.770–0.887 vs off-topic ≤0.515) and 0.42 for `qwen3-embedding:8b` (0.661–0.835 vs ≤0.278). A single constant served both at first and the mismatch was silent, because the calibration test only exercised whichever provider was reachable. `format_sources`'s "(no relevant context found)" branch was unreachable dead code and is now live |

**Of the two untouched, point 2 is the bigger job.** Markdown-header chunking re-embeds the whole
corpus, which invalidates every measurement in these docs; the injection classifier adds a
network call to every turn.

---

## Limitations

Full detail in [`BUGS.md`](BUGS.md).

| | |
|---|---|
| **The policy numbers are mine** | The *structure* is supported by the knowledge base; the exact percentages are an editorial choice, labelled as such. |
| **Agent memory and the transcript have different lifetimes** `LIMIT-1` | `InMemorySaver` lives in `@st.cache_resource`. When that cache is rebuilt while a session survives — a code change in development, or eviction — the transcript outlives the agent's memory of it. *Not* a browser reload: that starts a new Streamlit session and discards transcript and thread together. |
| **A sleeve can double-count** `LIMIT-2` | Nothing models fund overlap, so an equity sleeve can hold an all-world fund *and* its own components. |
| **Disclosure stops at the tool call** `LIMIT-3` | The app renders the policy version when the tool runs; a figure recalled from earlier conversation arrives bare. |
| **One diversification axis** `LIMIT-4` | Region only — no size or style split, and the catalog covers size/style for one region by accident. |
| **Typing ahead loses an answer** `LIMIT-5` | **Streamlit only.** Submitting a question while one is generating abandons the in-flight turn — silently, with nothing shown where the answer belonged. Structurally impossible in React: the composer is disabled while a turn streams, *and* the API refuses a second turn on the same thread with 409, so the guarantee does not rest on the component behaving. |
| **A reload is an unrecoverable new conversation** `LIMIT-9` | In **both** frontends. Streamlit's transcript and thread id share one `st.session_state`; React holds both in component state. **Deliberate, not an oversight:** resuming would mean persisting the thread id, and a thread id is a bearer capability — anyone holding it can continue that conversation — so that is a security decision rather than a convenience. |
| **A dropped stream leaves the profile panel behind** `LIMIT-9` | The API drains a turn to completion in a worker, but the client refreshes the profile when *its* stream ends. There is no completion signal it can receive afterwards, and the next message can be refused with 409 and trigger another premature read — so there is no bound expressible in user actions. Fixing it needs a status endpoint or polling. |
| **"Very risky" has a ceiling** `LIMIT-6` | `growth` is the top band and the horizon bands are steps, so 20y returns 85/15 and 21y returns 95/5. Correct policy, unstated to the user. |
| **History is never trimmed** `LIMIT-7` | Context grows ~1,000 tokens a turn against a 32k default — roughly 25–30 turns before the oldest messages fall out. No trimming or summarisation. |
| **Judge = agent model** | `gpt-4.1-mini` grades itself. Mitigated by moving everything checkable into code, not eliminated. |
| **No FX, no tax** | Single quotation currency; no account-type or wrapper logic. |
| **Data quality** | `yfinance` is unofficial; European listings have short or gappy history. |
| **Injection screen is one layer** | A substring blocklist, evadable by rewording. The real defences are structural — data-vs-instructions, read-only tools, deterministic grounding checks. |

## What I'd build next

1. **Authentication** — the only thing that makes the message cap *enforceable*. **This replaces what used to be item 1 here, and the change of mind is the
   interesting part.** The plan was persistent checkpointing, on the belief that the quota was
   resettable because it lived in volatile session state. Building it disproved that:
   `SqliteSaver` is implemented now, behind `CHECKPOINT_DB` (`src/config.py`), and the quota is
   *still* resettable — because `POST /api/session` mints a fresh thread for free, not because
   the counter was in memory. Durable storage moved the counter; it did not move the identity
   the counter is attached to. Nothing short of knowing *who* is asking fixes that.
2. **Markdown-header chunking** — split on `##`, carry the heading in metadata
   so citations sharpen from "which file" to "which section", size the within-section split by
   tokens since `bge-small` has a fixed limit.
3. **Per-turn cost in currency** — read the provider's returned
   cost from the raw response rather than inferring it from a rate table.
4. **An injection classifier** — the blocklist is a speed bump; a moderation
   endpoint is the next layer.
5. **A sourced policy** as `frontier-v1` beside `illustrative-v1`, so old answers stay
   attributable to the rule that produced them.
6. **A second diversification axis** — closes `LIMIT-2` and `LIMIT-4`, in two stages.
   **(a)** Extend the curated fund list to cover size and style per region, then re-run
   `enrich_catalog_justetf.py`. This is curation work, not scraping: the script only
   *enriches* a hand-written list, it never discovers funds, which is why European small-cap
   and value funds are absent despite existing. **(b)** Give the policy table a second
   dimension and teach the shortlist to balance two axes with an overlap model. (b) is the
   real work; (a) alone would only widen the gap between what the app holds and what it can
   propose.
7. **Contributions and glide paths** — a lump sum today is not how anyone invests.
8. **Cost and tax awareness** — TER drag over the horizon, wrapper rules.
9. **Observability** (LangSmith/Langfuse) — there is no per-turn trace of tool selection, the
   thing most worth watching in an agent.
10. **Deepen the acceptance suite.** Every failure any local model produced fell in the same
   three cases; the other nine passed on all five models, 45/45. It is twelve cases wide and
   three deep.

---

## Repo

```
app.py                  Streamlit frontend
api/                    FastAPI: SSE chat, profile, catalog  (main.py · schemas.py)
web/                    React + TypeScript frontend (Vite)
                          src/api/schema.ts   GENERATED from the OpenAPI schema
                          src/basket.ts       the one deliberate duplication — see below
src/
  view.py               the view-model BOTH frontends render. Pure: no streamlit,
                        no plotly, no I/O
  disclosure.py         typed disclosure facts; window_disclosure() renders them
  basket.py             weight arithmetic · limits.py rate limit and cap
  ui_prompts.py         the sentences the sidebar buttons send, in one place
  agent.py              stream_turn() generator; ask() is built on it
  state · policy · allocation · tools · retriever · catalog · security ·
  prompts · config
data/knowledge/         12 documents (+ licences in knowledge_sources.md)
data/eval/              12 acceptance · 8 faithfulness · 10 RAG questions
scripts/                acceptance harness · faithfulness eval · RAG eval ·
                        harvest_view_fixtures.py · check_basket_parity.py ·
                        offline catalog + knowledge fetchers (dev only)
tests/fixtures/         artifacts/ harvested from real runs · views/ Python-built
                        goldens consumed by BOTH test suites · basket.json
tests/                  Python suite, no network  (web/ has its own)
docs/                   evaluation.md · models.md
BUGS.md                 every defect found, and how it was found
```

**Where a decision lives, and why that matters.** Rendering may be duplicated; decisions may
not. Everything a user could see differently in the two frontends — a disclosure sentence, a
number's formatting, which holdings a chart may omit — is decided in Python: `src/view.py` for
anything derived from a tool result, `src/basket.py` for the sidebar values the client must
compute live. The one genuine exception is `web/src/basket.ts`, which re-implements that second
group because weight inputs update as you type and a round trip per keystroke would be absurd.
So the *arithmetic* exists twice and the *answers* do not: `tests/fixtures/basket.json` is generated by Python and asserted against by
the TypeScript suite, with `make test-parity` diffing ~74k cases against the real module.

That guard was not a formality. It caught nothing for two rounds because every case in it had
been chosen badly — see `BUGS.md` BUG-22 and BUG-27, which are the most useful entries in that
file.

```bash
uv run python scripts/acceptance_allocation.py --output .runs/acceptance/run.json
uv run python scripts/evaluate_faithfulness.py --output .runs/faithfulness/run.json
```

**Stack:** Python 3.14 · LangChain 1.3.14 · LangGraph 1.2.10 · Streamlit 1.60 · DeepEval 4.1.5
· pandas 3.0.5 · yfinance · plotly · FastEmbed.

## License

Code: [MIT](LICENSE). The knowledge-base documents keep their own licences (SEC public domain,
Wikipedia CC BY-SA 4.0), listed in [`data/knowledge_sources.md`](data/knowledge_sources.md).
