# Evaluation

Three layers. The interesting result is not the scores — it is that **every layer found
defects the others missed**, and that manual use found more than all of them.

| Layer | Measures | Scale |
|---|---|---|
| Unit tests | arithmetic, policy invariants, check logic | 248, ~8 s, no network |
| Behavioural acceptance | whole agent turns vs declared expectations | 12 cases, 7 deterministic + 5 judged |
| Faithfulness (DeepEval) | is the answer supported by what the **model** saw? | 8 cases, LLM judge |

```bash
uv run pytest tests/ -q
uv run python scripts/acceptance_allocation.py --output .runs/acceptance/run.json
uv run python scripts/evaluate_faithfulness.py --output .runs/faithfulness/run.json
```

**Raw artifacts for the headline numbers are committed in [`../results/`](../results/)** — the
final faithfulness run and the acceptance transcripts, so those claims can be checked rather
than taken on trust. `results/README.md` lists what is *not* there: the two earlier
faithfulness runs, the judge calibration and several sweep variants are cited here but not
committed.

---

## 1. Faithfulness

**Why.** A review of v1 made a precise criticism: scoring source recall against
self-authored keyword lists proves the retriever finds files you already knew held the answer,
not that the answer is faithful to them. It was also demonstrably blind — MultiQuery returned
*different* sources from plain similarity on 6 of 10 questions, and the score moved on none.

**Method.** DeepEval `FaithfulnessMetric`, threshold 0.8, judge `gpt-4.1-mini` held constant.
Eight questions across three kinds of grounding: corpus concepts, policy percentages that
appear nowhere in the corpus, and computed metrics.

**The context is what the model saw, not what the app had.** The app trims tool results before
the model sees them — correlation matrices dropped, comparison rows cut to ticker/return/Sharpe
— so scoring against the stored artifact let answers be judged faithful to figures they could
not have used (`region` and `annualized_volatility` sat in a 1,737-character artifact and were
absent from the 780 the model received). Caught in external review; the metric now scores the
tool's content verbatim.

| | mean | ≥ 0.8 |
|---|---|---|
| First run | 0.906 | 7/8 |
| After acting on findings | 0.961 | 8/8 |
| **Scored against what the model saw** | **0.921** | **6/8** |

**The last row is the honest one, and it is the lowest.** Both sub-threshold results are judge
pedantry rather than defects — one is marked down for writing 12.7% where the tool returned
12.68%.

### What it found, and what did not hold

Three real defects: an equity sleeve described as covering markets the tool never named;
portfolio volatility attributed to the **correlation** matrix when the knowledge base says
covariance; and one fund called "better" when the tool result said the two track different
mandates.

A prompt rule naming all three lifted the score to 0.961 — **and it did not hold.** Re-measured
later, two came back verbatim, with the rule still present and still naming them explicitly.
So 0.961 was one good run, not a closed defect.

That is the project's recurring lesson arriving again: **an instruction naming a defect is not a
durable fix.** What holds is structural — code that computes the answer, a preformatted phrase
the model relays, a deterministic check that fails the build.

---

## 2. Behavioural acceptance

12 cases run as whole agent turns. **Seven are settled by deterministic code and never reach a
judge** — tool provenance, tool-computed weights, window disclosure, drift reconciliation,
weight agreement, shared windows, profile recall. The rest are refusal and scope judgements,
which is what a judge is good at and code is bad at.

**That split was earned over seven review rounds.** Every deterministic check exists because a
judge got something wrong, and the recurring defect never changed shape: *two true facts
verified separately, accepted as the conjunction of those facts.* A label and a number, each
present, taken as the number belonging to that label. A direction and a magnitude, each
present, taken as that magnitude in that direction.

The clearest example: a check accepted either the month count *or* the name of the limiting
fund as disclosure of a shortened window — but in a comparison the limiting fund is always one
of the funds being compared, so the check could never fail, and it passed an answer disclosing
nothing.

### The strictness cut both ways

Every defect above is a check that was too permissive. The worst one was the opposite. The
label-attachment grammar admits only whitespace and punctuation between a label and its number,
and markdown emphasis lands exactly there — so `**Equity:** 95%` was reported as "95.0 not
reported against its label". It hit **all five local models and no hosted one**, because local
models bullet and bold by default. A comparison meant to measure capability was substantially
ranking markdown habits.

**A check that rejects a correct answer is not strict, it is wrong** — and it hides better than
a permissive one, because a failing test looks like it is working.

### One check was deleted rather than fixed

The suite asserted that the *answer* said a data window fell short of the period requested.
Four regex implementations failed external review in both directions — passing "it was not
materially shortened", rejecting "84 months of the 120 months requested". Deciding
*actual < requested* from open prose is not something a phrase list can do.

The exit was structural and had been available all along: the tool already composed the correct
sentence, and the app rendered the numbers while dropping it. **It now renders the sentence**,
in all three window-bearing tools, so the reader sees the shortfall whatever the model writes.
The predicate is gone. Three unit tests hold the guarantee, one of which fails if any renderer
stops calling it.

### The suite is narrower than twelve cases suggests

Ranking cases by how many constraints an answer must satisfy at once, **every failure any local
model produced landed in the top three cases.** The other nine passed on all five models,
45 / 45. Three of twelve carry all the discriminating power; the rest are regression guards.
It is twelve cases wide and three deep, and new cases should be *constrained* ones.

---

## 3. Retrieval regression

`scripts/evaluate_rag.py` — 10 questions, deterministic source recall and keyword coverage.
Kept as a **regression guard, not a quality claim**: it scores 1.0 on every field, which means
only that the retriever still finds documents already known to hold the answer.

Similarity mode builds its own retriever and bypasses `src/retriever.py`, so **only
`--retriever multiquery` exercises the path the app actually uses.**

---

## 4. What the numbers do not show

**Seven manual UI passes, and every one found something.** Four during development, each after
a green suite; the fifth after 248 passing tests *and* a signed-off external code review, and
it produced five findings on its own — two defects and three limitations.

The sixth and seventh were run against local models specifically to exercise what a batch
harness cannot: a *single conversation*, accumulating context across turns. Between them they
found a rendering defect and three more limitations (`LIMIT-5` to `LIMIT-7`) — none of which the
264-test suite or any batch sweep could see, because each is a property of a session rather than
of a turn.

Two defects were in inherited v1 code nobody had questioned: `_max_drawdown` omitted the
initial peak, so *every* drawdown figure the app had ever shown was understated; and
`compare_funds` measured funds over different windows while calling one the outperformer.

The most recent pair were both in one function, where trimming tool results had removed
something the prompt required the model to say — the third and fourth time that same function
produced that same defect.

**Tests verify what was thought of.** That is not a weakness in the tests; it is the reason
manual use is part of the process rather than a formality, and the honest answer to "how do you
know your evaluation is adequate".
