# Raw evaluation artifacts

Committed so the headline numbers can be checked rather than taken on trust. **This is not a
complete audit trail** — see the gaps below, which are stated because a partial record
presented as a full one is worse than an honest partial one.

## What is here

| File | Backs |
|---|---|
| `faithfulness.json` | mean **0.921**, 6 of 8 above threshold — every answer, score and judge reason |
| `acceptance_<model>.json` | the 12-case scores, per-case verdicts, tool calls and full transcripts |
| `acceptance_gpt-4o-mini_{before,after}-docstrings.json` | the qualitative tool-docstring result in [`../docs/models.md`](../docs/models.md) — one run each side. **Both record 11/12**; they do not evidence the 9–12 spread or the 3-of-4 frequency |

**Only the five local runs carry instrumentation.** They record per-case timings, per-turn
token counts, resident memory and `timings_exclusive`. The cloud artifacts predate that work
and contain none of it, which is why no cloud latency is quoted anywhere.

⚠️ `llm_max_tokens: 2048` in the local files records the *environment variable*, not the
effective setting — the Ollama branch deliberately does not pass a cap (see `src/config.py`).

## What is NOT here

- The **0.906** and **0.961** faithfulness runs. Only the final 0.921 measurement is committed;
  the earlier two are described in [`../docs/evaluation.md`](../docs/evaluation.md) but not
  reproducible from this directory.
- The **gpt-5-mini run under the 2048 cap** (10/12). Only the 8192 run is here.
- The **18-answer judge calibration**, the **three-run scope reproduction**, the **Ollama
  0.32.5 baseline**, and the **gpt-5-nano cost comparison**. All are cited in the docs and none
  are committed.
- **Three of the five `gpt-4o-mini` runs**, including the 9/12 endpoint. The two committed
  files support the *qualitative* docstring finding — `get_fund_metrics` twice before,
  `compare_funds` after — but not the stated 9–12 spread.
- The **four runs behind "selected correctly in 3 of 4 runs"** and the **three behind the
  `propose_allocation` 0-of-3 regression**. The frequencies in the docstring section are
  reported from runs that are not in this directory.

## How to read them

**Read the transcripts before trusting a score.** The judge produced four distinct defects
while this suite was built, in both directions. Seven of the twelve cases are settled by
deterministic code and never reach it.

⚠️ **These are single runs.** Judged verdicts carry ±1 noise, so adjacent scores are ties.
`gpt-4o-mini` alone scored 9, 10, 10, 11 and 12 across five runs on the same suite.

⚠️ **Verdicts are as-recorded.** The deterministic checks have been corrected since some of
these ran; re-applying the current checks to a stored transcript can move a verdict. Where
that happens the docs say so rather than silently restating the number.
