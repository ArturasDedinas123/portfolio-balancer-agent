"""Evaluate RAG retrieval quality on a small, reviewable dataset.

A lightweight RAG evaluation, without adding a heavyweight eval framework. It measures whether the retriever
finds the expected source files and whether retrieved context covers expected
concept keywords.

Default mode uses the base similarity retriever so the eval is deterministic and
does not require an LLM. Use `--retriever multiquery` to evaluate the full
MultiQueryRetriever path used by the app.

Usage:
    python scripts/evaluate_rag.py
    python scripts/evaluate_rag.py --retriever multiquery
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = PROJECT_ROOT / "data" / "eval" / "rag_eval_questions.jsonl"
#: Never a TRACKED path. Defaulting into data/eval/ meant a bare `evaluate_rag.py` silently
#: overwrote committed results — flagged in planning, redirected in the docs, but the
#: default itself was left pointing at the file. .runs/ is gitignored and outside .venv/,
#: which `uv sync` recreates.
DEFAULT_OUTPUT = PROJECT_ROOT / ".runs" / "rag_eval.json"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _display_path(path: Path) -> Path:
    """Project-relative when possible, absolute otherwise.

    `Path.relative_to` raises for anything outside the project, so a `--output` or
    `--dataset` pointing elsewhere used to kill the run *after* the results were written.
    """
    try:
        return path.relative_to(PROJECT_ROOT)
    except ValueError:
        return path


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no}: invalid JSONL row: {exc}") from exc
    if not rows:
        raise ValueError(f"{path} has no eval rows")
    return rows


def _build_retriever(mode: str, k: int):
    if mode == "multiquery":
        from src.retriever import build_retriever

        return build_retriever()

    from src.ingest import build_vectorstore

    return build_vectorstore().as_retriever(search_kwargs={"k": k})


def _source_name(doc: Any) -> str:
    return Path(str(doc.metadata.get("source", "?"))).name


def _normalise(text: str) -> str:
    return text.casefold()


def _matched_keywords(text: str, expected_keywords: list[str]) -> list[str]:
    haystack = _normalise(text)
    return [kw for kw in expected_keywords if _normalise(kw) in haystack]


def _score_case(row: dict[str, Any], docs: list[Any], min_keyword_coverage: float) -> dict[str, Any]:
    expected_sources = [str(s) for s in row.get("expected_sources", [])]
    expected_keywords = [str(k) for k in row.get("expected_keywords", [])]

    retrieved_sources = [_source_name(doc) for doc in docs]
    unique_retrieved_sources = list(dict.fromkeys(retrieved_sources))
    retrieved_source_set = set(unique_retrieved_sources)

    found_sources = [src for src in expected_sources if src in retrieved_source_set]
    source_recall = len(found_sources) / len(expected_sources) if expected_sources else 1.0
    source_hit = bool(found_sources)

    context = "\n\n".join(str(doc.page_content) for doc in docs)
    found_keywords = _matched_keywords(context, expected_keywords)
    keyword_coverage = len(found_keywords) / len(expected_keywords) if expected_keywords else 1.0

    passed = source_hit and keyword_coverage >= min_keyword_coverage

    return {
        "id": row["id"],
        "question": row["question"],
        "expected_sources": expected_sources,
        "retrieved_sources": unique_retrieved_sources,
        "found_sources": found_sources,
        "source_hit": source_hit,
        "source_recall": round(source_recall, 4),
        "expected_keywords": expected_keywords,
        "matched_keywords": found_keywords,
        "keyword_coverage": round(keyword_coverage, 4),
        "passed": passed,
        "notes": row.get("notes", ""),
        "snippets": [
            {
                "source": _source_name(doc),
                "text": " ".join(str(doc.page_content).split())[:400],
            }
            for doc in docs[:3]
        ],
    }


def _aggregate(cases: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "case_count": len(cases),
        "passed": sum(1 for case in cases if case["passed"]),
        "pass_rate": round(mean(case["passed"] for case in cases), 4),
        "source_hit_rate": round(mean(case["source_hit"] for case in cases), 4),
        "mean_source_recall": round(mean(case["source_recall"] for case in cases), 4),
        "mean_keyword_coverage": round(mean(case["keyword_coverage"] for case in cases), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--retriever",
        choices=("similarity", "multiquery"),
        default="similarity",
        help="similarity is deterministic; multiquery evaluates the full app retriever and requires an LLM",
    )
    parser.add_argument("--k", type=int, default=4, help="number of chunks for similarity mode")
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="evaluate only the first N rows; useful for slow local MultiQuery smoke tests",
    )
    parser.add_argument(
        "--min-keyword-coverage",
        type=float,
        default=0.5,
        help="minimum expected-keyword coverage for a case to pass",
    )
    args = parser.parse_args()
    dataset_path = args.dataset.resolve()
    output_path = args.output.resolve()

    from src import config as app_config

    rows = _load_jsonl(dataset_path)
    if args.limit is not None:
        rows = rows[: args.limit]
    retriever = _build_retriever(args.retriever, args.k)

    cases = []
    for row in rows:
        docs = retriever.invoke(row["question"])
        cases.append(_score_case(row, docs, args.min_keyword_coverage))

    result = {
        "run": {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "dataset": str(_display_path(dataset_path)),
            "retriever": args.retriever,
            "k": args.k,
            "limit": args.limit,
            "min_keyword_coverage": args.min_keyword_coverage,
            "embedding_provider": app_config.EMBEDDINGS_PROVIDER,
            "fastembed_model": app_config.FASTEMBED_MODEL,
            "ollama_embed_model": app_config.OLLAMA_EMBED_MODEL,
            "llm_provider": app_config.LLM_PROVIDER if args.retriever == "multiquery" else None,
            "model": app_config.MODEL if args.retriever == "multiquery" else None,
            "ollama_model": app_config.OLLAMA_MODEL if args.retriever == "multiquery" else None,
        },
        "aggregate": _aggregate(cases),
        "cases": cases,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    aggregate = result["aggregate"]
    print(
        "RAG eval: "
        f"{aggregate['passed']}/{aggregate['case_count']} passed; "
        f"source_hit_rate={aggregate['source_hit_rate']:.2f}; "
        f"mean_source_recall={aggregate['mean_source_recall']:.2f}; "
        f"mean_keyword_coverage={aggregate['mean_keyword_coverage']:.2f}"
    )
    print(f"Wrote {_display_path(output_path)}")

    failed = [case for case in cases if not case["passed"]]
    if failed:
        print("Failed cases:")
        for case in failed:
            print(
                f"  - {case['id']}: source_recall={case['source_recall']:.2f}, "
                f"keyword_coverage={case['keyword_coverage']:.2f}, "
                f"sources={case['retrieved_sources']}"
            )


if __name__ == "__main__":
    main()
