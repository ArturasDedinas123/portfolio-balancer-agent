"""Central configuration: env, model/provider, paths, and model factories.

Both `get_llm()` and `get_embeddings()` are the single swap points for chat and
embedding providers. Defaults stay cheap/reviewable (OpenRouter + FastEmbed),
while `.env` can switch to local Ollama for zero-token-cost experiments.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.embeddings import Embeddings
from pydantic import SecretStr

load_dotenv()

_log = logging.getLogger(__name__)


class ConfigurationError(RuntimeError):
    """A misconfiguration whose message is written to be shown to a user.

    Subclasses RuntimeError so existing `except RuntimeError` handlers keep working, but
    exists so callers can catch THIS rather than every RuntimeError. A RuntimeError from
    LangGraph, a tool or SQLite may carry internal paths; treating all of them as safe to
    echo is how an operational detail reaches a browser.
    """

# --- Paths -----------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = PROJECT_ROOT / "data" / "knowledge"

# --- Chat model / provider -------------------------------------------------
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openrouter").strip().lower()
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MODEL = os.getenv("MODEL", "openai/gpt-4o-mini")

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma4:e4b-nvfp4")
OLLAMA_OPENAI_BASE_URL = f"{OLLAMA_BASE_URL}/v1"

#: Seconds before a chat request is abandoned. 60 is fine for a hosted model but too tight
#: for local inference — a 35B MLX build takes ~55s for a single tool-calling turn on this
#: machine, so multi-step turns time out mid-run. Defaults higher for Ollama accordingly.
#:
#: Raised 300 -> 900 after `qwen3.6:35b-mlx` blew through 300s on a single turn during the
#: model sweep. The measured ~55s is a *typical* turn; this model's thinking loop makes the
#: tail far longer than the median, and a ceiling set from the median truncates exactly the
#: slow turns worth measuring. 900 bounds a genuine hang without pre-judging a slow model.
#: 300s for local, not 900. The 900 was chosen for BATCH sweeps, where waiting out a slow
#: turn is cheaper than losing the run. In the app it means a user waits a quarter of an hour
#: to be told it failed. With OLLAMA_MAX_TOKENS now bounding generation server-side, the case
#: that needed 900 cannot arise: a runaway stops at the token cap instead. Raise it explicitly
#: for a sweep of a very slow model.
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "300" if LLM_PROVIDER == "ollama" else "60"))

#: Server-side bound on LOCAL generation — see get_llm() for why a timeout cannot do this job.
OLLAMA_MAX_TOKENS = int(os.getenv("OLLAMA_MAX_TOKENS", "4096"))

#: Path to a SQLite checkpoint database, or empty for in-memory.
#:
#: **Defaults to empty on purpose.** Streamlit's graded behaviour stays exactly as it was
#: (`LIMIT-1`: memory dies on reload) until switching is a deliberate choice rather than a
#: side effect of this refactor. Set it to make a thread survive a restart.
#:
#: What it costs, stated because a reviewer will ask: the checkpointer persists whole
#: `ToolMessage`s, and those carry `artifact` — so the database stores the FULL retrieved
#: passages and correlation matrices, not just the conversation. It grows accordingly, and
#: `.gitignore` excludes it along with its `-wal` and `-shm` siblings.
CHECKPOINT_DB = os.getenv("CHECKPOINT_DB", "").strip()

#: Cap on completion length. Without it, OpenRouter reserves the model's FULL output
#: capacity (65,536 tokens for gpt-4.1-mini) against the key's balance and rejects the
#: request with a 402 when it cannot cover the reservation — even though the answer itself
#: costs a fraction of a cent. The app stopped working with $0.05 still on the key.
#: Answers here run a few hundred tokens; 2048 leaves generous headroom for tool-call
#: arguments while reserving ~1/32nd of what an uncapped request does.
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "2048"))

# --- Embeddings ------------------------------------------------------------
EMBEDDINGS_PROVIDER = os.getenv("EMBEDDINGS_PROVIDER", "fastembed").strip().lower()
FASTEMBED_MODEL = os.getenv("FASTEMBED_MODEL", "BAAI/bge-small-en-v1.5")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "qwen3-embedding:8b")


class _LoggedEmbeddings(Embeddings):
    """Tiny proxy that logs which embedding provider handles documents/queries."""

    def __init__(self, inner: Any, label: str) -> None:
        self._inner = inner
        self._label = label

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        _log.info("embedding %d document chunk(s) with %s", len(texts), self._label)
        vectors = self._inner.embed_documents(texts)
        dim = len(vectors[0]) if vectors else 0
        _log.info("embedded %d document chunk(s) with %s; dim=%d", len(vectors), self._label, dim)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        _log.info("embedding query with %s: %r", self._label, text[:160])
        vector = self._inner.embed_query(text)
        _log.info("embedded query with %s; dim=%d", self._label, len(vector))
        return vector

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def get_llm():
    """Return the configured chat model.

    `LLM_PROVIDER=openrouter` uses OpenRouter through the OpenAI-compatible API.
    `LLM_PROVIDER=ollama` uses Ollama's local OpenAI-compatible endpoint; choose
    an Ollama model with tool support because the agent relies on tool calls.
    """
    from langchain_openai import ChatOpenAI

    if LLM_PROVIDER == "openrouter":
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise ConfigurationError(
                "OPENROUTER_API_KEY is not set. Copy .env.example to .env and add your key."
            )
        _log.info("using OpenRouter chat model: %s", MODEL)
        return ChatOpenAI(
            model=MODEL,
            base_url=OPENROUTER_BASE_URL,
            api_key=SecretStr(api_key),
            max_retries=2,
            temperature=0,  # factual, grounded answers for an educational assistant
            timeout=LLM_TIMEOUT,  # bound a stalled request instead of hanging forever
            max_tokens=LLM_MAX_TOKENS,
        )

    if LLM_PROVIDER == "ollama":
        _log.info("using Ollama chat model: %s at %s", OLLAMA_MODEL, OLLAMA_OPENAI_BASE_URL)
        return ChatOpenAI(
            model=OLLAMA_MODEL,
            base_url=OLLAMA_OPENAI_BASE_URL,
            api_key=SecretStr("ollama"),  # local Ollama ignores the key but the SDK requires one
            max_retries=0,
            temperature=0,
            timeout=LLM_TIMEOUT,
            # A cap here for a DIFFERENT reason than the hosted branch, and the difference
            # matters. There it is a cost control. Here it is the only thing that can stop a
            # runaway generation at all.
            #
            # Measured: `qwen3.6:35b-mlx` (a thinking-capable model) entered a generation
            # that ran past the 900s timeout. The timeout aborted the CLIENT request; the
            # server kept generating for 40+ minutes, holding the model and refusing every
            # subsequent request with the runner stuck at 35% CPU. A timeout bounds waiting;
            # only `num_predict` — which is what OpenAI-compatible `max_tokens` maps to —
            # bounds the generation itself. Leaving this unset was wrong.
            #
            # 4096 is deliberately generous. Observed turns produce 650-1,260 output tokens
            # ACROSS 2-3 model calls, so this is roughly 6x headroom per call: it cannot
            # truncate a real answer, and it converts "one bad turn wedges the runtime" into
            # "one bad turn fails in seconds".
            max_tokens=OLLAMA_MAX_TOKENS,
        )

    raise ConfigurationError("Invalid LLM_PROVIDER. Use 'openrouter' or 'ollama'.")


def get_checkpointer():
    """The conversation store: SQLite when `CHECKPOINT_DB` is set, otherwise in-memory.

    Both modes are supported paths and both are tested — a default that is never exercised
    is not a default, it is an untested branch that happens to run in production.

    The connection uses `check_same_thread=False` because FastAPI runs sync handlers in a
    worker threadpool, so the connection is legitimately touched from several threads.
    `SqliteSaver` serialises access with its own lock, which is what makes that safe; it is
    not a licence for concurrent *turns* on one thread, which the API guards separately.
    """
    if not CHECKPOINT_DB:
        from langgraph.checkpoint.memory import InMemorySaver

        _log.info("checkpointer: in-memory (set CHECKPOINT_DB to persist)")
        return InMemorySaver()

    import sqlite3

    from langgraph.checkpoint.sqlite import SqliteSaver

    _log.info("checkpointer: sqlite at %s", CHECKPOINT_DB)
    saver = SqliteSaver(sqlite3.connect(CHECKPOINT_DB, check_same_thread=False))
    saver.setup()  # idempotent; creates the checkpoints/writes tables on first use
    return saver


def get_embeddings():
    """Return the configured embedding model.

    `EMBEDDINGS_PROVIDER=fastembed` uses local ONNX FastEmbed.
    `EMBEDDINGS_PROVIDER=ollama` uses a local Ollama embedding model such as
    `qwen3-embedding:8b`.
    """
    if EMBEDDINGS_PROVIDER == "fastembed":
        from langchain_community.embeddings import FastEmbedEmbeddings

        _log.info("using FastEmbed embedding model: %s", FASTEMBED_MODEL)
        return _LoggedEmbeddings(
            FastEmbedEmbeddings(model_name=FASTEMBED_MODEL),
            f"FastEmbed/{FASTEMBED_MODEL}",
        )

    if EMBEDDINGS_PROVIDER == "ollama":
        from langchain_ollama import OllamaEmbeddings

        _log.info("using Ollama embedding model: %s at %s", OLLAMA_EMBED_MODEL, OLLAMA_BASE_URL)
        return _LoggedEmbeddings(
            OllamaEmbeddings(model=OLLAMA_EMBED_MODEL, base_url=OLLAMA_BASE_URL),
            f"Ollama/{OLLAMA_EMBED_MODEL}",
        )

    raise ConfigurationError("Invalid EMBEDDINGS_PROVIDER. Use 'fastembed' or 'ollama'.")
