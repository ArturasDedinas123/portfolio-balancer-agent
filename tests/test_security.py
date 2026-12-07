"""Output-grounding tests: can the assistant name a fund that traces to nothing?

Deterministic — no LLM, no network. These encode the defect that a weaker model actually
produced (`gemma4:12b` inventing IB01.DE and IBEX.DE) and the subtler one a stronger model
produced (naming real tickers it never looked up).
"""

import inspect

import pytest
from src.security import tickers_in, ungrounded_tickers

CATALOG = {"VWCE.DE", "IWDA.AS", "AGGG.L", "EUNA.DE"}


class TestTickersIn:
    def test_finds_exchange_suffixed_symbols(self):
        assert tickers_in("Consider VWCE.DE or IWDA.AS.") == {"VWCE.DE", "IWDA.AS"}

    def test_ignores_prose_that_looks_like_a_symbol(self):
        # The regex needs 2-6 chars before the dot, so sentence boundaries and
        # abbreviations must not register as holdings.
        assert tickers_in("The TER matters. MSCI indices are broad. U.S. listings differ.") == set()

    def test_handles_empty_and_none(self):
        assert tickers_in("") == set()
        assert tickers_in(None) == set()


class TestUngroundedTickers:
    def test_catalog_tickers_are_grounded(self):
        answer = "For the equity sleeve, VWCE.DE and IWDA.AS both work."
        assert ungrounded_tickers(answer, catalog=CATALOG) == []

    def test_invented_ticker_is_caught(self):
        # The real gemma4:12b failure.
        answer = "Consider IB01.DE for short-duration exposure."
        assert ungrounded_tickers(answer, catalog=CATALOG) == ["IB01.DE"]

    def test_multiple_invented_tickers_are_sorted(self):
        answer = "Try IBEX.DE, then IB01.DE."
        assert ungrounded_tickers(answer, catalog=CATALOG) == ["IB01.DE", "IBEX.DE"]

    def test_user_supplied_ticker_is_grounded(self):
        # The metric tools accept any valid Yahoo symbol on purpose. A user asking about
        # their own holding must not be flagged just because it is off-catalog.
        answer = "SXR8.DE returned 12.4% annualised over five years."
        assert ungrounded_tickers(answer, catalog=CATALOG, user_text="How did SXR8.DE do?") == []

    def test_tool_returned_ticker_is_grounded(self):
        answer = "SPY5.DE shows lower volatility."
        tool_results = [{"tool": "compare_funds", "result": {"rows": [{"ticker": "SPY5.DE"}]}}]
        assert ungrounded_tickers(answer, catalog=CATALOG, tool_results=tool_results) == []

    def test_candidate_funds_ground(self):
        result = {"candidate_funds": {"Equity": [{"ticker": "REAL.DE"}]}}
        assert ungrounded_tickers("Consider REAL.DE.", catalog=CATALOG,
                                  tool_results=[{"tool": "propose_allocation", "result": result}]) == []

    def test_built_holdings_ground(self):
        result = {"holdings": [{"ticker": "REAL.DE", "weight_pct": 100.0}]}
        assert ungrounded_tickers("Consider REAL.DE.", catalog=CATALOG,
                                  tool_results=[{"tool": "build_portfolio", "result": result}]) == []


class TestNegativeEvidenceIsNotAuthorisation:
    """A tool saying it could NOT use a fund must not vouch for that fund existing."""

    def test_error_row_does_not_ground(self):
        result = {"ticker": "FAKE.DE", "error": "No data for this symbol"}
        out = ungrounded_tickers("Consider FAKE.DE.", catalog=CATALOG,
                                 tool_results=[{"tool": "get_fund_metrics", "result": result}])
        assert out == ["FAKE.DE"]

    def test_failed_row_inside_a_comparison_does_not_ground(self):
        result = {"rows": [{"ticker": "VWCE.DE"}, {"ticker": "FAKE.DE", "error": "No data"}]}
        out = ungrounded_tickers("Consider FAKE.DE.", catalog=CATALOG,
                                 tool_results=[{"tool": "compare_funds", "result": result}])
        assert out == ["FAKE.DE"]

    def test_dropped_holding_does_not_ground(self):
        result = {"dropped_for_minimum": {"Bond": ["FAKE.DE"]}}
        out = ungrounded_tickers("Consider FAKE.DE.", catalog=CATALOG,
                                 tool_results=[{"tool": "build_portfolio", "result": result}])
        assert out == ["FAKE.DE"]

    def test_whole_result_erroring_grounds_nothing(self):
        result = {"error": "Too many holdings", "tickers": ["FAKE.DE"]}
        out = ungrounded_tickers("Consider FAKE.DE.", catalog=CATALOG,
                                 tool_results=[{"tool": "analyze_portfolio", "result": result}])
        assert out == ["FAKE.DE"]


class TestCaseAndShape:
    def test_lowercase_invention_is_caught(self):
        # Invisible to the old uppercase-only pattern — the exact case this check exists for.
        assert ungrounded_tickers("Consider fake.de.", catalog=CATALOG) == ["FAKE.DE"]

    def test_mixed_case_normalises(self):
        assert ungrounded_tickers("Consider Vwce.De.", catalog=CATALOG) == []

    def test_filenames_are_not_tickers(self):
        # A case-insensitive generic pattern flags app.py; the suffix allowlist does not.
        assert tickers_in("See app.py, etf_primer.md, pyproject.toml, README.md") == set()

    def test_unknown_exchange_suffix_is_ignored(self):
        assert tickers_in("value.xyz and thing.abc") == set()

    def test_grounding_does_not_leak_between_sources(self):
        # Grounded via one source, invented alongside it — the invented one still surfaces.
        answer = "Pair SXR8.DE with IB01.DE."
        out = ungrounded_tickers(answer, catalog=CATALOG, user_text="What about SXR8.DE?")
        assert out == ["IB01.DE"]

    def test_chapter_references_are_not_tickers(self):
        # The corpus cites Ch.IV, Ch.V, Ch.VI, Ch.VII and Ch.IX. Including Vienna ("VI") in
        # the suffix list made "Ch.VI" a ticker, so quoting the knowledge base raised a
        # possibly-invented-fund warning.
        assert tickers_in("see Ch.VI and Ch.IV of the prospectus") == set()

    def test_known_domains_are_not_tickers(self):
        assert tickers_in("listed on xetra.de, see boerse.de") == set()

    def test_answer_with_no_tickers_is_clean(self):
        assert ungrounded_tickers("Rebalancing controls risk, not returns.", catalog=CATALOG) == []


class TestRetrievalCanReturnNothing:
    """Abstention has to be structural, not a prompt instruction.

    From a review of v1: a fixed-k retriever returns its nearest chunks whatever the question, so
    an off-topic query still got four passages and grounding rested entirely on the model
    obeying "say you don't have it". It also made `format_sources`'s "(no relevant context
    found)" branch unreachable — dead code guarding a case that could not occur.
    """

    @staticmethod
    @pytest.fixture(scope="class")
    def store():
        """Embed the corpus ONCE. Rebuilding per test took the suite from 0.3 s to 22 s."""
        from src.ingest import build_vectorstore

        return build_vectorstore()

    def test_off_topic_retrieves_nothing(self, store):
        from src.retriever import ThresholdRetriever, format_sources

        r = ThresholdRetriever(vectorstore=store)
        for question in ("What's the best way to cook a medium-rare steak?",
                         "Who won the 1998 football world cup?",
                         "How do I fix a leaking tap?"):
            docs = r.invoke(question)
            assert docs == [], f"off-topic question retrieved {len(docs)} chunks: {question}"
            assert format_sources(docs) == "(no relevant context found)"

    def test_on_topic_still_retrieves(self, store):
        from src.retriever import ThresholdRetriever

        r = ThresholdRetriever(vectorstore=store)
        for question in ("What is a UCITS ETF?", "What is tracking error?",
                         "What is portfolio rebalancing?"):
            assert r.invoke(question), f"on-topic question retrieved nothing: {question}"

    def test_every_supported_provider_has_a_calibrated_threshold(self):
        """Hermetic, and the gate the old single constant could not provide.

        `EMBEDDINGS_PROVIDER` is switchable by env; the threshold was not, so the two could
        disagree and nothing said so — retrieval simply returned nothing for on-topic
        questions under the uncalibrated provider. This fails the moment a provider exists
        without a measured threshold, without needing that provider to be reachable.
        """
        from src.config import get_embeddings
        from src.retriever import RELEVANCE_THRESHOLDS

        supported = set(inspect.getsource(get_embeddings).split('EMBEDDINGS_PROVIDER == "')[1:])
        supported = {chunk.split('"')[0] for chunk in supported}
        assert supported, "could not read the provider branches out of get_embeddings"
        missing = supported - set(RELEVANCE_THRESHOLDS)
        assert not missing, (
            f"embedding provider(s) {sorted(missing)} have no calibrated relevance threshold. "
            "A threshold from another provider is not a default — cosine scales differ."
        )

    def test_the_threshold_sits_between_the_two_populations(self, store):
        """Calibration, asserted rather than trusted to a comment.

        Runs against whichever provider is configured, and now passes under both because the
        threshold moves with the provider. Under `ollama` with the old constant it failed:
        on-topic bottomed at 0.512 against a 0.60 threshold.
        """
        from src.retriever import RELEVANCE_THRESHOLD

        vs = store
        on = min(vs.similarity_search_with_score(q, k=4)[0][1] for q in
                 ("What is a UCITS ETF?", "What is tracking error?", "What is TER?"))
        off = max(vs.similarity_search_with_score(q, k=4)[0][1] for q in
                  ("What's the best way to cook a steak?", "Who won the 1998 world cup?"))
        assert off < RELEVANCE_THRESHOLD < on, (
            f"threshold {RELEVANCE_THRESHOLD} must separate off-topic (max {off:.3f}) "
            f"from on-topic (min {on:.3f})"
        )
