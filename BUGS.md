# Defects and limitations

Thirty-eight defects found and fixed, nine limitations left standing with reasons. Kept in the
repo because how the defects were *found* is more useful than the list itself.

**Where they came from:** 17 from manual UI passes, 22 from external code review, 4 from writing
tests, 2 from an external review of v1.

**The README used to state exact test counts, and they went stale twice** — caught by review
both times, never by a test. The durable fix was not a third correction: the numbers are gone,
because a claim that needs updating on every commit will eventually be wrong, and `make test`
prints the real ones. Same reasoning as every other fix in this file that stuck — move the
requirement somewhere it cannot be got wrong, or stop making it. **None** were found by a passing test suite
— which is the point of keeping this file.

**Six consecutive review rounds found a defect in the previous round's repair** — BUG-26,
BUG-31, BUG-33, BUG-34, BUG-35 and BUG-36 all live in code written to close an earlier finding. That is
the most transferable thing in this file: the dangerous moment is not writing the feature, it is
the confident small change that closes a known hole. Each of those repairs was locally correct
and changed a system property nobody re-derived.

**BUG-36 is where that stopped being fixable by another counter.** Four refs already coordinated
three orderings, and the sixth round found a fourth ordering — an earlier Clear against a later
accepted turn — that no client-side version number can decide, because the ordering happened on
the server and response arrival does not carry it. The fix was to *remove the interleaving*
rather than sort it out: clearing takes the same exclusion as sending, which is what Streamlit's
rerun does for free. **The lesson is about when to stop adding state**, and the signal was that
each new counter was correct and the class survived.

**BUG-22 is the sharpest instance of that.** A generated fixture pinned Python's weight
arithmetic so the TypeScript could be asserted against it — the right mechanism, built for
exactly this failure. Every case in it happened to round unambiguously, so it proved the two
implementations agreed where agreeing was easy, and stayed green through a real divergence.
The gate was complete; the *case matrix* was not.

**And the first repair was also wrong**, which is the more useful half of the story. It fixed
the reported case by detecting ties *after scaling by 10⁴* — and scaling has its own rounding
error, so it invented ties the exact value does not have (BUG-27). The replacement fixture
then failed on its own stated premise too: it searched a "step-5 grid, because that is what
the input produces", written in the same phase that established `step` enforces nothing.
**Two corrections in, the mechanism was right and the premises were still fiction.** Cases are
now chosen by the property that makes them dangerous — exact ties, and ties only a scaling
implementation would believe in — over arbitrary integer weights. Both broken implementations
now fail: `Math.round` fails 24 tests, the epsilon version fails on 63/97 among others.

---

## Fixed

| | Defect | Why it mattered |
|---|---|---|
| 1 | Ambiguous horizon pinned to the lowest value, undisclosed | "10 years or more" became 10; one year across a band boundary moves equity 15 points |
| 2 | Per-fund weights invented by the model | Every metric computed from them inherited a guess |
| 3 | History window shrank silently on short data | A "10-year" result was quietly a 7-year one |
| 4 | Credit-risky bond funds offered as the defensive sleeve | High-yield is not what a bond sleeve is for |
| 5 | Answer contradicted itself about which funds were included | — |
| 6 | "Create a portfolio for me" asked a question instead of acting | Request acknowledged, then dropped |
| 7 | Even splitting produced unusably small holdings | Now a 5% floor, with dropped funds named |
| 8 | `compare_funds` compared funds over *different* windows | Aligning moved one fund's return from 1.85% to 0.83% |
| 9 | `get_fund_metrics` did not flag a short history | — |
| 10–11 | Broken grammar; assumptions a wall of text leaking internal vocabulary | Disclosure nobody finishes reading is not disclosure |
| 12 | Prose claimed the full period over a shortened window — **and my check passed it** | The trim removed `window` before the model saw it |
| 13 | Same fund, different figures in one conversation, unexplained | Reads as the app contradicting itself |
| 14 | App stopped working with credit remaining | Uncapped requests reserve full output capacity → 402 |
| 15 | A fund request was acknowledged and then dropped | — |
| 16 | After "Clear profile" the assistant answered from the transcript | Fixed by making the profile readable *through a tool* |
| 17 | Ranked funds by trailing return, named one "better" | — |
| 18 | Comparison view withheld the mandate → a **bond** fund ranked against an **equity** fund | The model had two numbers and nothing else |
| 19 | Comparison view withheld volatility → redundant fetches, contradictory tables | It fetched what it was told to discuss but not given |
| 20 | **"Clear my profile" cleared nothing** — the assistant said it had, with no tool able to | The profile stayed in state, so the next allocation would silently use the one the user believed they removed |
| 21 | **Two parallel `set_profile` calls killed the whole turn** — `profile` was a `LastValue` channel | One contradictory sentence produced two writes in a step; the user was told the assistant was unavailable for a request it had understood |
| 22 | **The two frontends rounded weights differently** — Python's `round()` is half-to-**even**, `Math.round` is half-away-from-zero | A 65/95 basket was analysed as `0.4062` in Streamlit and `0.4063` in React. The parity fixture existed precisely to prevent this and had **no tie case in it**, so all 162 web tests passed |
| 23 | **`min`/`max` on the weight input enforced nothing** | They are validity *hints*; the buttons are `type="button"`, so no form validation ever ran and `-5` and `150` were sent to the agent as real allocations. Streamlit's `number_input` clamps, so identical typing produced different portfolios |
| 24 | **The profile panel had no request identity, and read a failure as an absence** | Two reads in flight across a New chat could land out of order and show the *previous* conversation's horizon and risk band as the current one. Separately, a failed read rendered "Not set yet", inviting the user to restate a profile the agent already held |
| 25 | **New chat cleared the transcript before knowing a new thread existed** | A failed mint — server down, or `MAX_SESSIONS` reached — left the user with no thread and no conversation, unrecoverable by refresh |
| 26 | **The repair for 25 opened a cross-thread race** — minting began without changing any state, so the composer stayed live | Submit during the mint and the turn ran on the *old* thread; the mint then switched threads and the old answer landed in the new thread's transcript. An answer from agent state no later message shares — the exact screen/agent disagreement the gate exists to exclude |
| 27 | **`roundHalfEven` was still wrong after BUG-22** — the tie test scaled by 10⁴ | `63/160` is not a dyadic rational: the double sits below `0.39375` and Python rounds down, but the product rounds *up* to exactly `3937.5`, so any scaled tie test manufactures a tie that isn't there. No epsilon fixes it; the test has to be exact on the original value |
| 28 | **`clearProfile` had no request identity** | The BUG-24 fix gave it to the GET and stopped. A clear in flight across a New chat applied its outcome to the *new* thread — a late failure painted it "unavailable", a late success would overwrite a profile since established |
| 29 | **The mount mint bypassed the session claim added for BUG-26** | With a slow initial request, New chat could start a second mint; thread B activated and answered a question, then the original mount mint resolved and switched to thread A — leaving B's answer above a conversation the agent holds as A. Session ownership has to cover *every* mint, not the ones added last |
| 30 | **A profile *refresh* cancelled a pending *clear*** | Clear, then send: the API returns 409 because the clear owns the writer claim, and `send`'s `finally` bumps `profileVersion`. The refresh invalidated the in-flight clear and read the still-old profile; the clear then succeeded and its response was discarded as obsolete. The user saw a profile the server had already removed. Reads and writes are not symmetric — only a thread change may invalidate both |
| 31 | **A read issued before a clear could land after it** | Found by a test written for BUG-30's *other* ordering. Suppressing reads only while a clear is in flight is not enough: a read that resolves once the clear has completed sails through and writes the old profile back over the cleared one. Arrival order is not freshness order |
| 32 | **A failed mint's error was never retracted** | `fatal` was set on failure and never cleared on a later success, so the app worked while still displaying "Could not start a new chat" — a worse state than either message being true, because nothing on screen says which one is |
| 38 | **Fund size was formatted twice, and the two could disagree** | BUG-37's twin, found by reading the two sidebars side by side. Python `f"{s:.1f}"` is half-even, `toFixed(1)` is half-away-from-zero: a 1250m fund reads **€1.2bn** in Streamlit and **€1.3bn** in React. No fund in today's catalog reaches a tie — but the catalog is regenerated from real data, so "currently identical" was luck, not a property. `src/basket.py` owns it now |
| 36 | **A completed Clear could overwrite a newer profile** | The server clears the profile and releases its writer claim, but the HTTP response is delayed; the composer knows nothing about the pending clear, so the user sets a new profile and the API *accepts* it; the older clear response then lands and installs "not set" over a profile the agent is holding. **No client-side versioning could fix this** — the ordering that matters happened on the server, and arrival order does not carry it. Clearing is now mutually exclusive with sending, which makes the interleaving unreachable |
| 37 | **The basket total was formatted twice, and the two disagreed** | Python `f"{t:.0f}"` is half-even; `toFixed(0)` is half-away-from-zero. A reachable 12.5% total read **12%** in Streamlit and **13%** in React. BUG-22 one layer up: rounding was treated as arithmetic and gated, formatting was treated as presentation and was not |
| 34 | **Retry lost the intent it was retrying** | The BUG-33 repair added one Retry that always minted *without* reset. Retrying a failed **New chat** therefore adopted a fresh thread and left the old transcript on screen: conversation A displayed, the next message running on empty thread B. `inFlight` stops two mints overlapping; it cannot remember which operation is being retried, and that is a separate fact that has to be stored |
| 35 | **Two ordinary profile reads on one thread had no ordering** | Turn 1 changes the profile and refresh A starts; turn 2 changes it again and refresh B lands; refresh A arrives last and satisfies every check, so the panel reverts to the older profile while the agent holds the newer one. Nothing makes a user wait for a refresh before sending again, so this needs no unusual timing — only a slow response |
| 33 | **A failed *first* mint left the app unusable** | The BUG-29 repair disabled New chat until a thread exists — correct in itself, but with the mount mint failed there is no thread, so New chat and the composer were both disabled and nothing on screen could start one. Open the page a second before the API is up and the only way back was reloading. The alert carries a Retry now, routed through the same claim so it cannot reopen concurrent minting |

Two reports were investigated and found **not** to be defects: a `set_profile` call believed
not to have fired (it had), and a cleared profile reported as amnesia (correct behaviour). Both
are recorded rather than deleted — a misdiagnosis is worth keeping.

### The pattern worth transferring

**BUG-12, 18 and 19 are the same defect in the same function, three times.** `_compare_model_view`
trims tool results to save tokens, and each time it removed something the system prompt
*required* the model to say. Its docstring has said "anything the model is REQUIRED to say must
survive this function" since the first fix — which shipped without a test, so the class came
back twice.

**And every durable fix moved a requirement out of the prompt:**

| Problem | What failed | What held |
|---|---|---|
| Cleared profile recited | prompt rule about invisible state | `get_profile` as a tool |
| Clearing announced, never done | no tool could do it, so prose filled the gap | `forget_profile` as a tool |
| Disclosure omitted | instruction to disclose | ready-made sentence in the tool result |
| Markdown mis-scored | three regex versions | a CommonMark parser |
| Window shortfall unstated | **four** regex checks | render the tool's sentence in the UI |

Not one durable fix was a better rule.

---

## Limitations, left standing

### LIMIT-1 · Agent memory and the transcript have different lifetimes

`InMemorySaver` lives inside `@st.cache_resource`. When that cache is rebuilt while the
session survives — a code change in development, or eviction — `st.session_state.history`
outlives the agent's memory of it, so the UI shows a conversation the assistant can no longer
read. **Fix:** a persistent checkpointer.

⚠️ **"Reload" was the wrong word here and it made two documents contradict each other.** A
browser reload starts a *new* Streamlit session, which discards `history` and `thread_id`
together — both are `st.session_state.setdefault(...)` in `_init_state()`, so they are created
and destroyed as one. So a browser reload loses the transcript in **both** frontends, and this
limitation is about the cached agent outliving a surviving session, not about reloading.

*(An earlier version of this note cited `app.py:499` as where the two are set. That line is the
**New chat** handler, which resets them — the same fact, the wrong evidence. Cited from memory
instead of from the file.)*

### LIMIT-2 · A sleeve can hold the same companies twice

Asked to build a portfolio, the app split the equity sleeve evenly across a global all-world
fund, a developed-world fund, an emerging-markets fund and an Asia-Pacific fund. The first
contains the other three, so global large-caps are held roughly three times over.

The arithmetic and disclosure are correct — weights total 100%, the even split is declared a
choice rather than a derivation, the dropped bond funds are named. What is missing is any
notion that two funds hold the same companies. `propose_allocation` offers candidates as
*alternatives*, one per region; the model used them as a basket.

**A four-fund sleeve is defensible — this one was assembled rather than chosen**, and its
geographic tilt is an accident of how many candidates the shortlist held. A good answer from
reasoning that would also produce a bad one is not a good answer.

*Confirmed across models.* `build_portfolio` uses the funds it is given and defaults to one per
sleeve when none are named, so **the same request produces a different portfolio depending on
which model answers it**. Asked "build me a very risky portfolio for 20 years":

| model | equity sleeve | bond sleeve |
|---|---|---|
| `qwen3.6:35b-mlx` | 1 fund at 85% | 1 fund at 15% |
| `openai/gpt-4.1-mini` | 4 funds at 21.25% | 3 funds at 5%, `IGLT.L` dropped |

Both are internally correct, fully disclosed, and total 100%. Neither followed from policy — the
number of holdings is decided by whether the model passed the candidate list on, which is the
sharpest available statement of the problem: *the diversification of the portfolio is currently a
property of the model, not of the product.*

*Second-order:* the model called the result "moderate diversification within the equity sleeve"
from an average correlation of 0.62 — but four near-duplicate funds correlate at ~0.95, and
0.62 is that averaged with the bond pairs. It could not have known: the correlation matrix is
trimmed to a single scalar. The UI heatmap shows what the model could not.

**Fix:** a region-subsumption model. Not attempted before submission — it is domain modelling,
and the alternative (a prompt rule) is the class of fix that failed four times above.

### LIMIT-3 · Rendered disclosure stops at the tool call

Told "I'm investing for 25 years, comfortable with volatility" — a statement, not a question —
the assistant replied that the allocation "is about 95% equity and 5% bonds". Correct numbers,
recalled from a `propose_allocation` result earlier in the thread. But no tool ran that turn,
so no block rendered and no `policy_version` was named.

**This is the boundary of the rendering guarantee.** The app prints the policy version *because
the tool ran*. A figure recalled from conversation produces no tool call, so nothing renders
beside it — and what is left is the prompt rule, which already exists and was not followed.

**Not fixed:** the alternatives are that same prompt rule, or having the app scan the model's
prose for percentages — which is what four failed attempts at the window check argued against.

### LIMIT-4 · Diversification is modelled on one axis

Asked for a European small-cap or value ETF, the assistant correctly reported that the catalog
holds none. Two separate problems sit behind that.

**The catalog was curated on (asset class × region)**, so style coverage happened for one
region and nowhere else:

| region | equity sub-types |
|---|---|
| **Developed World** | Large/Mid, **Momentum, Quality, Small cap, Value** |
| Europe | Large cap, Large/Mid cap |
| everything else | Large cap / Large-Mid, scattered Dividend |

European small-cap and value UCITS ETFs are readily available — they were never pulled in.
**Cheap to fix:** `enrich_catalog_justetf.py` only *enriches* a hand-written list, it never
discovers funds, so this is curation work.

**The allocation engine has no second axis, and a fuller catalog would not give it one.**
`_candidates` picks one fund per *region*. Even with European small-cap present, nothing could
propose it. Splitting a sleeve by size or style is standard practice and this product cannot
express it.

**Not fixed:** needs the policy table to gain a dimension and `LIMIT-2` answered first — a
World Small Cap fund and a World fund overlap in a way region alone cannot express.

*Also noted:* the assistant offered to "search for such ETFs outside this curated list". It has
no search — it can price a fund you name, it cannot find one.

### LIMIT-5 · A new question silently discards the answer being generated

Observed in a `qwen3.6:35b-mlx` session. Turn 2 asked for `EUNK.DE` metrics; the log shows the
prompt, one model call, and `tool call: get_fund_metrics` — then the next user prompt five
seconds later and **no second model call**. Every other turn logged two or more. The tool ran,
the answer was never written, and the UI showed nothing where the answer belonged:

```
00:27:45  user prompt: Show the historical metrics for EUNK.DE over 10y.
00:27:48  HTTP 200 OK
00:27:48  tool call: get_fund_metrics
00:27:53  user prompt: Compare these funds over 10y…      ← no second model call
```

Streamlit re-runs the script on new input, so submitting a question while one is generating
abandons the in-flight turn. **It fails silently** — no error, no partial answer, no marker in
the transcript. A user who types ahead loses an answer and is given no reason to suspect it.

The turn is not wasted in the agent's memory — the tool result stays in the thread, which is why
the *following* comparison turn still worked. Only the visible answer is lost.

**Not fixed:** the honest fix is to disable the input while a turn is running, or to queue the
next message rather than replace it. Both are small; neither was attempted this late.

### LIMIT-6 · "Very risky" has a ceiling, and a cliff at the band edge

The risk bands are `conservative | balanced | growth` — three, with no level above `growth`. So
"make it very risky" maps to the most aggressive band available and stops there, which is correct
behaviour with an incorrect silence: nothing in the answer says the request has hit a ceiling.

The horizon bands add a second surprise. Measured:

| horizon, `growth` | equity | bond |
|---|---|---|
| 5y | 70% | 30% |
| 15y | 85% | 15% |
| **20y** | **85%** | **15%** |
| 25y | 95% | 5% |

A 20-year horizon sits at the top of the 11–20y band, so "20 years, very risky" returns 85/15
while 21 years returns 95/5. The policy is a step function and the step is invisible to the user.

**Not fixed:** deliberate. The bands are the disclosed policy and interpolating between them
would invent precision the knowledge base does not support (see the provenance note the app
renders). What is missing is a *sentence* — that this is the most aggressive allocation the
policy offers at the stated horizon — not a different number.

### LIMIT-9 · The two frontends keep session state in different places

Streamlit holds the transcript, the message counters and the compare basket in
`st.session_state`; React holds them in component state and the server holds the thread. The
*behaviour* is now matched, but it had to be matched deliberately three times, and each gap
was invisible until someone used the app:

| State | How it diverged |
|---|---|
| Profile | React would have mirrored it. Fixed by reading it from the agent every turn, so there is only one copy — the same reasoning that produced `get_profile` as a tool. |
| Compare basket | New chat cleared the transcript and minted a new thread while the basket kept its holdings. The next "Analyze portfolio" would have run them against a conversation the agent no longer had — correct numbers, wrong context. |
| Refresh | **Not a difference, which is why this row is worth keeping.** An earlier version claimed Streamlit survived a browser reload and React did not. It does not: `history` and `thread_id` are both created by `st.session_state.setdefault(...)` in `_init_state()`, so a reload discards them together, exactly as React's component state is discarded. `LIMIT-1` is a different event — the cached agent rebuilt while a session survives. One wrong word there propagated into three documents. |

**Refresh is *not* where they differ** — and two versions of this note claimed it was. A
browser reload discards transcript and thread together in both frontends. `LIMIT-1` is a
different event entirely: the cached Streamlit agent being rebuilt while its session state
survives, which no amount of reloading produces.

What genuinely differs is narrower: after a **dropped stream**, React's profile panel can lag
the agent, because the client refreshes when its own stream ends while the worker keeps
draining.

*That is narrower than two earlier versions of this claim.* The first said "there is no state
in which the screen and the agent disagree"; the second conceded a dropped stream but called
the gap "brief". Both were wrong, and the second was wrong in the more misleading direction,
because it named the right case and then understated it:

**A dropped stream can leave the panel behind indefinitely, not briefly.** The API drains the
turn to completion in a worker so a browser disconnect cannot abandon it (`LIMIT-8`). The
client, meanwhile, refreshes the profile when *its* stream ends — which on a disconnect is
before the worker finishes. There is no later completion signal, so if that turn set a
profile, the panel keeps showing the previous one.

**And "until the next user action" — the previous wording here — is still too generous.** The
next action does not necessarily fix it: sent while the worker is still draining, it is
refused with 409 and its `finally` triggers *another* premature read. The panel is correct
only after a refresh that happens to occur once the worker has finished, or after a new chat.
There is no bound expressible in user actions at all.

Fixing it needs a completion signal the client can receive after its stream is gone — a
per-thread status endpoint, or polling — and both are new API surface. Documented rather than
built, deliberately, at this deadline. The cost is that a refresh is an
unrecoverable new conversation: with `CHECKPOINT_DB` set the old thread survives in the
database but nothing can reach it again, because the id lived only in the page.

**Not fixed:** resuming a thread across a reload means putting the id somewhere durable —
a URL fragment or local storage — and a thread id is a bearer capability (`api/main.py`), so
persisting it is a security decision rather than a convenience. Deferred deliberately.

### LIMIT-8 · A server restart can cut a turn in half

The HTTP API owns each turn in a background worker so that a **browser** disconnect cannot
abandon it midway — without that, cancelling the stream stops the agent between steps and
leaves a checkpoint holding, say, a tool call with no tool result.

**Server shutdown is a different case and is not covered.** The worker is a daemon thread and
nothing tracks or joins it, so process exit can kill it mid-write. What `CHECKPOINT_DB` buys is
therefore *checkpoint persistence*, not *atomic completion of an in-flight turn*: restart during
a turn can leave that thread partially written.

**Not fixed:** joining the worker means holding shutdown open for a turn that can legitimately
run 300 seconds against a local model, which is lifecycle machinery a single-user educational
app does not need. Stated instead, because the distinction between "your conversation is saved"
and "your interrupted turn is intact" is one a reviewer is entitled to ask about.

*Related:* the API must run with `--workers 1`. The one-turn-per-thread guard and the session
counters are per process, so a second worker keeps its own copy and two workers can write to the
same conversation at once. Declared in the README launch command, the module docstring and the
startup log rather than enforced, since cross-process locking is out of proportion here.

### LIMIT-7 · Conversation grows without bound; nothing trims it

The thread accumulates every turn and the app has no trimming, summarisation or windowing.
Per-model-call context measured across one six-turn local session:

| turn | 1 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|
| tokens per call | 4,875 | 5,809 | 6,580 | 7,742 | 8,963 |

Roughly 1,000 tokens per turn, against an Ollama context that defaults to 32,768 — a
VRAM-derived default (`OLLAMA_CONTEXT_LENGTH` documents "4k/32k/256k based on VRAM"), not a
chosen one. A session of this shape has room for something like 25–30 turns, after which the
oldest messages fall out of the window.

Two things were checked rather than assumed. **The prompt is not being truncated early:**
[ollama#17427](https://github.com/ollama/ollama/issues/17427) reports the usable prompt window
being silently `num_ctx/2`, which would bite at 16,386 — a marker placed at the start of an
18,536-token prompt was still recalled, so that defect does not apply here. And **the app cannot
set the window itself:** it talks to Ollama's OpenAI-compatible endpoint, which accepts no
`num_ctx`. Raising it is a deployment step, not a code change:

```bash
printf 'FROM gemma4:26b-nvfp4\nPARAMETER num_ctx 65536\n' > Modelfile
ollama create gemma4-26b-64k -f Modelfile     # verified: ollama ps reports CONTEXT 65536
```

Measured cost of that on this machine: none visible — 17 GB resident and 100% GPU at both
32,768 and 65,536, though `ollama ps` rounds to whole GB, so a delta under ~0.5 GB would not show.

**Not fixed:** more context postpones the ceiling, it does not manage the conversation. The real
fix is trimming or summarising history, which pairs with the persistent checkpointing already
listed under `LIMIT-1`.
