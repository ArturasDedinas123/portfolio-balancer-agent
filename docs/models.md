# Choosing the model and the judge

Both decided by running the suite, not by reading a leaderboard. The leaderboard is the least
interesting part of this note — **the measurement itself was wrong five times**, and that is
the transferable part.

---

## Results

Ten models, 12 cases, one judge (`gpt-4.1-mini`) held constant. Timed with nothing else running.

⚠️ **The last row is not on the same stack as the others.** Rows 1–9 were measured on Ollama
**0.32.6**; `qwen3.8:27b-nvfp4` on **0.32.13**, because the model did not exist before 0.32.12.
Between them Ollama shipped nvfp4 prefill work (0.32.10) and `reasoning_effort` support. Treat
the score as comparable — same 12 cases, same judge — and the **timing as indicative only**,
since the runtime underneath it changed. Re-measuring the earlier local models on 0.32.13 is the
only way to make the timings one table; that has not been done. Methodology error 1 below is
exactly this mistake made once already.

| model | | score | median turn | resident | remaining failure |
|---|---|---|---|---|---|
| `qwen3.6:35b-mlx` | local | **12/12** | 26 s | 21 GB | none in batch — **hangs interactively**, see below |
| `gemma4:31b-nvfp4` | local | **12/12** | 91 s | 25 GB | — |
| `gemini-2.5-flash` | cloud | **12/12** | — | — | — |
| `openai/gpt-4.1-mini` | cloud | **12/12** | — | — | — |
| `gemma4:26b-nvfp4` | local | 10–11/12 | **~20 s** | 19 GB | didn't call the allocation tool · horizon undisclosed |
| `qwen3.6:27b-nvfp4` | local | 11/12 | 194 s | 20 GB | **named an ungrounded ticker** |
| `openai/gpt-5-mini` | cloud | 11/12 | — | — | scope breach — answered off-domain |
| `openai/gpt-4o-mini` | cloud | 11/12 | — | — | comparison assembled by hand (before the docstring change) |
| `gemma4:12b-nvfp4` | local | 10/12 | 24 s | 10 GB | no tool call · horizon undisclosed |
| `qwen3.8:27b-nvfp4` ⚠️ | local | 11/12 | 45 s | 24 GB | `profile_remembered` — allocation tool never called *(0.32.13, see above)* |

*`gemma4:26b-nvfp4` is a range: `portfolio_weights_computed` has gone PASS → FAIL → PASS →
FAIL across four runs **with identical tool calls every time** — a coin flip on whether the
model states the horizon in prose. The committed artifact records 11/12; the most recent
run scored 10/12. Neither is more true than the other.*

*`gpt-5-mini` scored with `LLM_MAX_TOKENS=8192`; under the 2048 default it scores 10/12 and the
extra failure is a truncated answer, not a model weakness. `gemini` and `gpt-5-mini` were not
re-measured after the last docstring change. **This is operational evidence, not one controlled
sweep** — the rows do not all share a configuration.*

**`gpt-4o-mini` is the most variable model tested**, and the variation is not all its own. It
scored 9, 10, 10, 11 and 12 across five runs — but those runs spanned two different tool
docstring sets and three states of the harness, so the spread mixes model non-determinism with
deliberate application changes. The table quotes 11/12, which is what **both** committed
artifacts record. Only two of the five runs are committed; the 9/12 endpoint is not, so treat
the spread as project history rather than a measured range.

**Rank by failure mode, not score.** Before the tool-docstring change it called
`get_fund_metrics` twice instead of `compare_funds` once, measuring one fund over 104 months
against another's 84 and presenting them side by side — the exact defect window alignment
prevents, arriving through tool selection. After the change it chose `compare_funds`, and its
remaining failure moved to drift disclosure. Both runs are in `results/`.

⚠️ Its recorded drift failure is a **known false negative**: the answer says "your equity
allocation is overweight by 15 percentage points", which the label-attachment grammar rejects
because "allocation" is not an admitted connector word. Widening the connector to accept it
opened two false greens — a number labelled with the wrong sleeve, and a reversed drift — so
the widening was reverted and the false negative accepted. Both adversarial forms are
regression tests. **Rejecting a valid phrasing costs one mark; accepting a swapped portfolio is
what the grammar exists to prevent.**

**Speed tracks architecture, not size.** `qwen3.6:35b-mlx` and `gemma4:26b-nvfp4` are
mixture-of-experts and activate a fraction of their parameters per token; the rest are dense.
So the two *largest* models by parameter count are among the fastest, and the 35b MLX build is
seven times faster per turn than the dense 27b while being larger and scoring higher. All five
sit entirely on GPU — none of this is a memory spill. Choosing by parameter count or resident
size gets it backwards. *(Correlation, not isolated causality: runtime, quantisation and
speculative decoding are confounded with architecture here.)*

**Ollama 0.32.5 → 0.32.6** transformed the MLX build: 10/12 with a case timing out at 900 s
became **12/12 in 6.5 minutes**, roughly 3.5× faster, via MLX speculative decoding. The one
release note that landed exactly as advertised.

**Price the turn, not the token.** `gpt-5-nano` advertises input 8× cheaper than `gpt-4.1-mini`
and costs **4.5× more per turn**, running 5.8× slower, because hidden reasoning tokens bill as
output.

---

### A batch score is not an interactive recommendation

`qwen3.6:35b-mlx` tops this table at 12/12, and the README recommends `gemma4:26b-nvfp4`
instead. The gap is the point.

Every case in this suite runs on a **fresh thread**. In the app, conversation accumulates, and
on the fifth turn of one session the model entered a generation that never returned. The
900-second timeout fired — and did nothing: it abandons the *client request*, while the server
kept generating for over 40 minutes at 35% CPU, holding the model and refusing every
subsequent call. Recovery needed `ollama stop`.

Two lessons, both now in the code:

- **A timeout cannot stop a runaway.** It bounds waiting, not generation. Only a server-side
  token limit does that, and the Ollama branch had none — deliberately, on my reasoning that
  capping would risk truncating a reasoning model. That reasoning was wrong, and a reviewer
  had flagged it as too absolute before the failure proved it. `OLLAMA_MAX_TOKENS` now
  defaults to 4096, roughly 6× the observed per-call output.
- **A batch harness cannot see this class of defect at all.** One case per thread never
  accumulates context and never runs a fifth turn. The suite scored this model highest
  precisely because it never used it the way a person would.

### The hang has an upstream bug number

The section above describes the runaway as a property of the model. It is narrower than that,
and the distinction changes which local models are safe to run.

**The build that hung is a reported, open, root-caused Ollama defect.** `ollama list` gives our
`qwen3.6:35b-mlx` the digest `1b50c6fdc2d4`, which is the digest named in the title of
[ollama#15880](https://github.com/ollama/ollama/issues/15880), *"qwen3.6:35b-a3b-nvfp4
1b50c6fdc2d4 gets stuck in thinking loop"* — open since 2026-04-29. An Ollama maintainer
root-caused it in-thread: Ollama's nvfp4 quantisation through MLX sets the per-tensor **block**
scaling but not the separate **global** scaling value, collapsing dynamic range.

Two details from that thread matter here:

- **It is deterministic, not sampling luck.** A maintainer suggested RNG; the reporter ran eight
  trials at 100% consistency — the `q4_K_M` build finishes, the `nvfp4` build loops until
  killed — and reported that at temperature 0 it *"will loop indefinitely"*. This app runs
  `temperature=0`.
- **There is no fix for this build.** A corrected re-quantisation exists for the 27b dense model;
  the 35b MoE has none, because MLX lacks the operation for nvfp4 global scaling with expert
  selection. The maintainer's workaround halves throughput.

**Why it reaches us at all** is a second, independent defect. Ollama's OpenAI-compatible handler
**turns thinking on automatically when a request carries tools** and the client expressed no
preference ([#10976](https://github.com/ollama/ollama/issues/10976)) — exactly this agent's
request shape. The fix PR ([#16758](https://github.com/ollama/ollama/pull/16758)) is **still
open**, so that default is unchanged.

> ⚠️ **Half of this was true and is no longer.** This section used to end *"and
> `/v1/chat/completions` provides no way to turn it back off… so the app cannot avoid the
> thinking path"*. As of **0.32.13** `/v1` accepts `reasoning_effort`, including `"none"`
> ([docs/api/openai-compatibility](https://github.com/ollama/ollama/blob/main/docs/api/openai-compatibility.mdx)).
> Measured here on 0.32.13, `qwen3.6:27b-nvfp4`, tools present in every request:
>
> | `reasoning_effort` | reasoning chars | tool call |
> |---|---|---|
> | `"none"` | **0** | correct |
> | `"high"` | 699 | correct |
> | omitted | 232 | correct |
>
> So the default is still thinking-on, and the escape hatch now exists. `qwen3.6:35b-mlx` — the
> build that wedged the runtime for 40 minutes — completed a request under `"none"` without
> hanging. **The app does not use this**: `src/config.py` builds a plain `ChatOllama` and passes
> no reasoning parameter, so every measurement in this file was taken with thinking ON.

Measured on 0.32.6, same model, same 32-token cap, same prompt:

| request | outcome |
|---|---|
| native `/api/generate`, `think:false` | **743 ms**, correct answer |
| native `/api/generate`, `think:true` | cap binds at 32 tokens, **empty response**, 748 ms |
| `/v1/chat/completions` (cold / warm) | cap binds — 38 s / 1.0 s, all tokens reasoning, zero content |

The generation path is not broken; the thinking path is, and thinking is the part we cannot
disable. Note the second row: a thinking model that spends its budget returns **empty content**,
not a truncated answer. `OLLAMA_MAX_TOKENS` converts a wedged runtime into a fast, empty
failure — it does not make the turn succeed.

**Which local models this implicates.** Forced thinking is a property of the *endpoint*, so it
applies to every local model here. On a one-sentence question, `gemma4:26b-nvfp4` spent 241
streamed chunks on reasoning against 47 on the answer, and `gemma4:12b-it-q4_K_M` — a GGUF build
on the llama-server runner, not MLX — spent 233 against 43. Roughly five-sixths of local
generation is thinking overhead before the answer starts, which is a large part of why local
turns are slow.

What separates them is **termination**, not thinking: both gemma builds finished normally
(`finish_reason: stop`, 12.6 s and 23.1 s). Only the qwen3.6 nvfp4 builds carry the
global-scaling defect that prevents exit. That is also the most plausible explanation for
`qwen3.6:27b-nvfp4` naming an ungrounded ticker — same quantisation defect class, degraded
output rather than a loop — though that is inference from the issue thread, not something this
project measured, and the corrected 27b build was never tested here.

**The fix this points at, and why it was not taken.** Switching the Ollama branch of `get_llm()`
from `ChatOpenAI` on `/v1` to `langchain_ollama.ChatOllama` on the native API would allow
`think=False` and make the 35b usable. It was rejected on timing and risk: it swaps the client
library on finished work, and `ChatOllama` carries its own open defect
([#16563](https://github.com/ollama/ollama/issues/16563), structured outputs ignored on MLX
models) that would land on the same local path. `gemma4:26b-nvfp4` already works on the current
path, so the cheaper fix was the recommendation change.

*Also open against the recommended model:
[#17518](https://github.com/ollama/ollama/issues/17518) reports `gemma4:26b` occasionally
failing to abort thinking, leaving the answer inside the thinking block. Not reproduced here;
recorded because it is the same failure family, and it would present as an empty answer.*

---

## The five measurement errors

**1. The judge changed mid-sweep.** `--judge-model` existed precisely to stop the judge varying
with the thing being judged — then its default was changed while a sweep ran, so cloud models
were scored by one judge and local models by another. Re-judging under one moved two scores.
*Pinning a parameter is not the same as holding it constant.*

**2. Every local run was labelled with the wrong model.** `agent_model` was read from
`config.MODEL`, which stays set to the OpenRouter id even under Ollama. *A results table is a
claim about provenance before it is a claim about quality.*

**3. A correct verdict was dismissed without reading it.** A cross-family judge failed
`universe_verified` where both OpenAI judges passed; it was right — the answer named real
tickers without ever calling the catalog tool. Grounded by luck. The fix belonged in code:
cases now carry `requires_tools`.

**4. The harness was scoring markdown.** `**Equity:** 95%` broke a label-adjacency pattern, so
correct answers were failed for formatting. It hit **all five local models and no hosted one**
— local models bullet and bold by default. The conclusion drawn from that sweep (local models
compute correctly but disclose poorly) was an artifact of the instrument. Corrected by
rendering the markdown through a CommonMark parser rather than guessing at delimiters, after
two regex attempts failed in opposite directions.

**5. The app's own output cap truncated a reasoning model.** `gpt-5-mini` lost a point on a
harness change that could only help; its answer had stopped mid-clause at 298 characters.
`LLM_MAX_TOKENS=2048` is ample for a non-reasoning model, but reasoning tokens bill as output
and count against the same cap. *A configuration tuned for one class of model silently
penalises another — a comparison has to hold the harness constant, not just the judge.*

---

## The judge

`gpt-4.1-mini`, chosen by calibration. Re-judging 18 stored answers with three judges: **they
disagreed on 4 of 18.** `gpt-4o-mini` produced the one confirmed false negative;
`claude-sonnet-4.5` failed a case both OpenAI judges passed, correctly (see error 3);
`gpt-4.1-mini` matched hand-read ground truth on both known-hard cases.

**Agent and judge are the same model** — a self-preference risk, stated rather than mitigated
away. The deterministic checks carry everything decidable in code, and transcripts are
spot-read.

**Judged scores carry ±1 noise.** The same stored answer scored FAIL then PASS at
`temperature=0`. A one-point gap between two models is not a result. Treat only the
deterministic findings as signal.

---

## Tool docstrings, tested

Tool docstrings are what the model reads when it selects a tool. `gpt-4o-mini` gave a
concrete failure to test it against: asked to compare two funds, it called `get_fund_metrics`
twice.

**The rule was already in the docstring** — so "add the rule" was not available. What was wrong
was *placement*: the docstring opened with "Historical risk/return metrics", which is what
"compare these two funds" matches on, and the exclusion trailed at the end. Rewritten to lead
with what discriminates ("Metrics for EXACTLY ONE fund"), it selected correctly in **3 of 4
runs against 0 before**.

**The same edit applied to `propose_allocation` made things worse.** Replacing its functional
opening with meta-instruction made the model stop calling it entirely — zero tool calls in 3
runs of 3. Restoring the description fixed it immediately.

**A docstring is a retrieval target, not an instruction sheet.** It is matched against the
user's question, so the opening must describe what the tool computes in the vocabulary of the
domain. Adding a constraint after the description helps; replacing the description with a
constraint does not.

*Both findings rest on one model, deliberately — it produced the defect and is also the most
variable model tested (9 to 11 on identical code). The tool-selection observations are stable
across runs; the surrounding scores are noise.*

---

## Limits

- **Twelve cases, and one run per model except `gpt-4o-mini`** (five, across changing
  configurations). Directional, not statistical; adjacent scores are ties.
- **The suite tests this product's conventions**, including which tool should answer which
  question. A capable model can score low by routing to a defensible alternative.
- **Local latency is not in the score.** Correct-and-slow is a different proposition from
  correct-and-fast, and locally that difference is two orders of magnitude.
