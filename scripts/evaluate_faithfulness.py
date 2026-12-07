"""Answer-level faithfulness: is the answer supported by what the app actually retrieved?

A review of v1 pointed out that measuring source recall against
self-authored keyword lists proves the retriever finds files you already knew held the
answer — not that the generated answer is faithful to the retrieved text. This scores the
generation side.

**Two kinds of grounding, and conflating them would fail correct answers.** A concept
answer must be supported by the knowledge base. An allocation answer rests on percentages
that appear *nowhere* in the corpus — they are the application's own policy — so scoring it
against retrieved passages alone would mark a correct, properly disclosed answer as
unsupported. The context therefore includes the serialised tool results alongside the
retrieved passages: the answer must be faithful to what the app actually had in front of
it, which is exactly the claim worth making.

    uv run python scripts/evaluate_faithfulness.py --output .venv/faithfulness/run.json

Uses DeepEval rather than Ragas. Ragas was the first
choice, but ragas 0.4.3 hard-imports `langchain_community.chat_models.vertexai`, which the
now-sunset langchain-community 0.4.2 no longer provides — its own resolved dependency set
fails to import.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_DATASET = PROJECT_ROOT / "data" / "eval" / "faithfulness_questions.jsonl"


def _display_path(path: Path) -> Path:
    try:
        return path.relative_to(PROJECT_ROOT)
    except ValueError:
        return path


def _build_judge(model: str):
    from deepeval.models import DeepEvalBaseLLM
    from langchain_openai import ChatOpenAI
    from pydantic import SecretStr

    from src import config as app_config

    class _Judge(DeepEvalBaseLLM):
        def __init__(self) -> None:
            self._model = model
            self._llm = ChatOpenAI(
                model=model,
                base_url=app_config.OPENROUTER_BASE_URL,
                api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
                temperature=0,
                timeout=90,
                max_retries=2,
                # Capped for the same reason as everywhere else: an uncapped request
                # reserves the model's full output capacity against the key's balance.
                max_tokens=2048,
            )

        def load_model(self):
            return self._llm

        def generate(self, prompt: str, schema=None):
            text = self._llm.invoke(prompt).content
            if schema is None:
                return text
            # DeepEval asks for structured output; the judge returns JSON in a fence.
            cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
            return schema.model_validate_json(cleaned.strip())

        async def a_generate(self, prompt: str, schema=None):
            return self.generate(prompt, schema)

        def get_model_name(self) -> str:
            return self._model

    return _Judge()


def _contexts(artifacts: dict) -> list[str]:
    """What the MODEL had in front of it when it answered — not what the app had.

    Retrieved passages in FULL — the artifact refactor preserves them rather than the
    300-character UI snippet, which would have left faithfulness scoring almost nothing to
    score against. Plus each tool result, because the allocation percentages are the
    application's own policy and appear nowhere in the corpus.

    **Tool output is the model's view, deliberately.** The app trims results before handing
    them to the model — correlation and covariance matrices are dropped, comparison rows are
    reduced to ticker, return and Sharpe — so the stored artifact holds strictly more than
    the model ever saw. Scoring against the artifact let an answer be judged faithful to
    figures it could not have used, including region and volatility on comparison rows, and
    made "supported" partly circular where the artifact echoed model-supplied inputs such as
    portfolio weights (Gate E). `model_content` is the tool's content verbatim, so this
    measures support against evidence the model actually had.
    """
    contexts = [s["content"] for s in artifacts.get("sources", []) if s.get("content")]
    for entry in artifacts.get("tool_results", []):
        seen = entry.get("model_content")
        if not seen:  # older artifacts, or a tool that returned no content
            seen = json.dumps(entry["result"], ensure_ascii=False, default=str)
        contexts.append(f"Tool `{entry['tool']}` returned: {seen}")
    return contexts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--judge-model", default="openai/gpt-4.1-mini")
    parser.add_argument("--threshold", type=float, default=0.8)
    args = parser.parse_args()

    from deepeval.metrics import FaithfulnessMetric
    from deepeval.test_case import LLMTestCase

    from src import config as app_config
    from src.agent import ask, build_agent

    rows = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    agent = build_agent()
    judge = _build_judge(args.judge_model)
    metric = FaithfulnessMetric(threshold=args.threshold, model=judge, include_reason=True)

    results = []
    for row in rows:
        thread = f"faith-{row['id']}"
        for prior in row.get("setup_turns", []):
            ask(agent, prior, thread_id=thread)
        answer, artifacts = ask(agent, row["question"], thread_id=thread)
        contexts = _contexts(artifacts)

        if not contexts:
            # No context means nothing to be faithful TO. Scoring it would be meaningless,
            # so it is reported as unmeasurable rather than quietly counted as a pass.
            results.append({**row, "answer": answer, "score": None,
                            "reason": "no retrieved context or tool output to score against"})
            print(f"  {'SKIP':8s} {row['id']:24s} no context")
            continue

        case = LLMTestCase(input=row["question"], actual_output=answer, retrieval_context=contexts)
        metric.measure(case)
        results.append({
            "id": row["id"],
            "kind": row.get("kind"),
            "question": row["question"],
            "answer": answer,
            "n_contexts": len(contexts),
            "score": metric.score,
            "reason": metric.reason,
            "passed": bool(metric.score is not None and metric.score >= args.threshold),
        })
        print(f"  {metric.score:.2f}     {row['id']:24s} {(metric.reason or '')[:60]}")

    scored = [r for r in results if r.get("score") is not None]
    mean = sum(r["score"] for r in scored) / len(scored) if scored else None
    payload = {
        "run": {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "agent_model": (app_config.OLLAMA_MODEL if app_config.LLM_PROVIDER == "ollama"
                            else app_config.MODEL),
            "judge_model": args.judge_model,
            "threshold": args.threshold,
            "dataset": str(_display_path(args.dataset)),
        },
        "aggregate": {
            "case_count": len(results),
            "scored": len(scored),
            "mean_faithfulness": round(mean, 4) if mean is not None else None,
            "passed": sum(1 for r in scored if r["passed"]),
        },
        "cases": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nFaithfulness: mean {mean:.3f} over {len(scored)} scored "
          f"({payload['aggregate']['passed']} at or above {args.threshold}) "
          f"— wrote {_display_path(args.output)}")


if __name__ == "__main__":
    main()
