"""Run the acceptance benchmark across models sequentially and summarize the model scores."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from urllib.request import urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[1]
JUDGE = "openai/gpt-4.1-mini"
MODELS = (
    ("ollama", "muse-glimmer:30b-mlx"),
    ("ollama", "gemma4:31b-nvfp4"),
    ("ollama", "qwen3.8:27b-nvfp4"),
    ("ollama", "gemma4:26b-nvfp4"),
    ("openrouter", "google/gemini-3.8-flash"),
    ("openrouter", "openai/gpt-4.1-mini"),
    ("openrouter", "openai/gpt-5-mini"),
    ("openrouter", "openai/gpt-4o-mini"),
    # This build has stalled the Ollama runner before. Give the other models their turns first.
    ("ollama", "qwen3.6:35b-mlx"),
)
CLOUD_MAX_TOKENS = "8192"


def _read_ollama(base_url: str, endpoint: str) -> dict:
    with urlopen(f"{base_url}/api/{endpoint}", timeout=5) as response:
        return json.load(response)


def _result_row(model: str, provider: str, output: Path, returncode: int) -> tuple[str, bool]:
    try:
        aggregate = json.loads(output.read_text(encoding="utf-8"))["aggregate"]
    except (OSError, ValueError, KeyError):
        return f"| `{model}` | {provider} | — | — | — | no readable result |", False

    complete = aggregate["complete"] and returncode == 0
    score = f"{aggregate['passed']}/{aggregate['case_count']}"
    seconds = (aggregate.get("timing") or {}).get("median_turn_s")
    median = f"{seconds:.1f} s" if seconds is not None else "—"
    errors = aggregate["errored"]
    status = "complete" if complete else f"incomplete (exit {returncode})"
    return f"| `{model}` | {provider} | {score} | {median} | {errors} | {status} |", complete and not errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("all", "local", "cloud"), default="all")
    parser.add_argument("--check", action="store_true", help="verify readiness without running cases")
    parser.add_argument("--exclusive", action="store_true", help="mark timings as taken on an idle machine")
    args = parser.parse_args()

    sys.path.insert(0, str(PROJECT_ROOT))
    from src import config

    selected_provider = {"local": "ollama", "cloud": "openrouter"}.get(args.scope)
    models = [entry for entry in MODELS if selected_provider is None or entry[0] == selected_provider]
    if not os.getenv("OPENROUTER_API_KEY"):
        parser.exit(1, "OPENROUTER_API_KEY is required for the fixed acceptance judge.\n")

    required = {model for provider, model in models if provider == "ollama"}
    if config.EMBEDDINGS_PROVIDER == "ollama":
        required.add(config.OLLAMA_EMBED_MODEL)
    ollama_info = {}
    if required:
        try:
            installed = {
                entry["name"]: entry for entry in _read_ollama(config.OLLAMA_BASE_URL, "tags")["models"]
            }
            ollama_version = _read_ollama(config.OLLAMA_BASE_URL, "version")["version"]
        except (OSError, ValueError, KeyError) as exc:
            parser.exit(1, f"Could not read the configured Ollama server: {exc}\n")
        missing = sorted(required - installed.keys())
        if missing:
            parser.exit(1, f"Waiting for Ollama models: {', '.join(missing)}\n")
        ollama_info = {
            "version": ollama_version,
            "digests": {model: installed[model]["digest"] for model in sorted(required)},
        }

    dataset = "data/eval/allocation_acceptance.jsonl"
    cases = sum(bool(line.strip()) for line in (PROJECT_ROOT / dataset).read_text(encoding="utf-8").splitlines())
    print(f"Ready for {len(models)} models, {cases} cases each, judge {JUDGE}.", flush=True)
    if args.check:
        for provider, model in models:
            print(f"  {provider}: {model}")
        return 0

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = PROJECT_ROOT / ".runs" / "acceptance" / timestamp
    run_dir.mkdir(parents=True)
    inputs = ("uv.lock", "data/catalog.json", dataset, "scripts/acceptance_allocation.py")
    manifest = {
        "python": sys.version.split()[0],
        "dependencies": {package: version(package) for package in ("langchain", "langchain-openai", "openai")},
        "ollama": ollama_info,
        "models": models,
        "judge": JUDGE,
        "embeddings_provider": config.EMBEDDINGS_PROVIDER,
        "embedding_model": config.OLLAMA_EMBED_MODEL if config.EMBEDDINGS_PROVIDER == "ollama" else config.FASTEMBED_MODEL,
        "ollama_max_tokens": config.OLLAMA_MAX_TOKENS,
        "cloud_max_tokens": int(CLOUD_MAX_TOKENS),
        "timings_exclusive": args.exclusive,
        "input_sha256": {name: hashlib.sha256((PROJECT_ROOT / name).read_bytes()).hexdigest() for name in inputs},
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Results directory: {run_dir.relative_to(PROJECT_ROOT)}", flush=True)

    summary = [
        "| Model | Provider | Score | Median turn | Errors | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    succeeded = True
    for provider, model in models:
        output = run_dir / f"{model.replace('/', '_').replace(':', '_')}.json"
        env = os.environ | {"LLM_PROVIDER": provider, "CHECKPOINT_DB": "", "PYTHONUNBUFFERED": "1"}
        if provider == "ollama":
            env["OLLAMA_MODEL"] = model
        else:
            env.update(MODEL=model, LLM_MAX_TOKENS=CLOUD_MAX_TOKENS)
        command = [
            sys.executable, "scripts/acceptance_allocation.py",
            "--judge-model", JUDGE, "--output", str(output),
        ]
        if args.exclusive:
            command.append("--exclusive")
        print(f"\nRunning {model}", flush=True)
        result = subprocess.run(command, cwd=PROJECT_ROOT, env=env, check=False)
        row, completed_without_errors = _result_row(model, provider, output, result.returncode)
        succeeded &= completed_without_errors
        summary.append(row)
        (run_dir / "summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")

    print("\n" + "\n".join(summary))
    return 0 if succeeded else 1


if __name__ == "__main__":
    sys.exit(main())
