"""Allocation tool: policy lookup, drift arithmetic, and the candidate shortlist.

Deterministic — no LLM, no network. The shortlist tests encode two orderings that were
tried and rejected, so a future change that reintroduces either one fails here.
"""

import pytest

from src.allocation import CANDIDATES_PER_SLEEVE, _candidates, propose_allocation
from src.policy import BOND, EQUITY, MIN_HORIZON_YEARS, REBALANCE_TRIGGER_PP
from src.tools import provenance_index


class TestTargetWeights:
    @pytest.mark.parametrize(
        "years,band,equity",
        [(7, "conservative", 40.0), (7, "growth", 70.0),
         (15, "balanced", 75.0), (25, "growth", 95.0), (25, "conservative", 70.0)],
    )
    def test_table_lookup(self, years, band, equity):
        r = propose_allocation(years, band)
        assert r["target_weights_pct"] == {EQUITY: equity, BOND: round(100.0 - equity, 4)}

    def test_targets_always_total_100(self):
        for years in (5, 10, 11, 20, 21, 40):
            for band in ("conservative", "balanced", "growth"):
                w = propose_allocation(years, band)["target_weights_pct"]
                assert sum(w.values()) == pytest.approx(100.0)

    def test_policy_version_is_reported(self):
        assert propose_allocation(25, "growth")["policy_version"] == "illustrative-v1"


class TestRejections:
    def test_short_horizon_is_rejected_not_guessed(self):
        r = propose_allocation(MIN_HORIZON_YEARS - 1, "balanced")
        assert "error" in r and "long-term" in r["error"]

    def test_unknown_risk_band(self):
        assert "error" in propose_allocation(20, "aggressive")

    def test_unknown_ticker_cannot_be_classified(self):
        r = propose_allocation(20, "balanced", ["NOPE.XX"], [1.0])
        assert "error" in r and "NOPE.XX" in r["error"]

    def test_commodity_is_out_of_scope(self):
        r = propose_allocation(20, "balanced", ["IWDA.AS", "SGLN.L"], [0.9, 0.1])
        assert "error" in r and "Commodit" in r["error"]

    def test_duplicate_tickers_rejected(self):
        r = propose_allocation(20, "balanced", ["IWDA.AS", "IWDA.AS"], [0.5, 0.5])
        assert "error" in r and "Duplicate" in r["error"]


class TestDrift:
    def test_drift_reconciles_with_target(self):
        r = propose_allocation(20, "balanced", ["IWDA.AS", "AGGG.L"], [0.9, 0.1])
        cur, drift, tgt = r["current_weights_pct"], r["delta_to_target_pp"], r["target_weights_pct"]
        for sleeve in (EQUITY, BOND):
            assert cur[sleeve] + drift[sleeve] == pytest.approx(tgt[sleeve])

    def test_drift_summary_states_direction(self):
        r = propose_allocation(20, "balanced", ["IWDA.AS", "AGGG.L"], [0.9, 0.1])
        assert "overweight" in r["drift_summary"][EQUITY]
        assert "underweight" in r["drift_summary"][BOND]

    def test_on_target_does_not_trigger(self):
        r = propose_allocation(20, "balanced", ["IWDA.AS", "AGGG.L"], [0.75, 0.25])
        assert r["rebalance_triggered"] is False and r["breached_sleeves"] == []

    def test_breach_beyond_trigger(self):
        r = propose_allocation(20, "balanced", ["IWDA.AS", "AGGG.L"], [0.9, 0.1])
        assert r["rebalance_triggered"] is True
        assert all(abs(d) > REBALANCE_TRIGGER_PP for d in r["delta_to_target_pp"].values())


class TestCandidateFunds:
    def test_both_sleeves_offered(self):
        funds = propose_allocation(25, "growth")["candidate_funds"]
        assert set(funds) == {EQUITY, BOND}
        assert all(0 < len(v) <= CANDIDATES_PER_SLEEVE for v in funds.values())

    def test_broadest_region_leads(self):
        # Rejected ordering #2: dedupe by region but keep price order, which pushed every
        # global fund off the list and offered US/UK/Europe/Japan instead.
        for sleeve in (EQUITY, BOND):
            assert _candidates(sleeve)[0]["region"] == "Global"

    def test_no_duplicate_regions(self):
        # Rejected ordering #1: pure TER sort returned the same S&P 500 fund three times
        # on different exchanges.
        for sleeve in (EQUITY, BOND):
            regions = [c["region"] for c in _candidates(sleeve)]
            assert len(regions) == len(set(regions))

    def test_largest_equity_fund_wins_within_a_region(self):
        # Rejected ordering #3: pure size, which leads with the S&P 500 (~EUR 129bn, 3x the
        # largest all-world fund) and so recreates the no-global-fund problem. Size is the
        # right criterion WITHIN a region — closure risk beats a few basis points — but
        # breadth has to order the regions.
        #
        # Equities only. For bonds, size deliberately loses to defensiveness: the largest
        # US bond fund in the catalog is SHYU.L (High yield, ~EUR 5.3bn), which is exactly
        # what BUG-4 exists to keep out of a defensive sleeve. See TestBondSleeveIsDefensive.
        from src.catalog import _load_funds

        by_ticker = {f["ticker"]: f for f in _load_funds()}
        for chosen in _candidates(EQUITY):
            region = chosen["region"]
            largest = max(
                (f for f in _load_funds()
                 if f.get("asset_class") == EQUITY and f.get("region") == region
                 and f.get("size") is not None),
                key=lambda f: f["size"],
                default=None,
            )
            if largest is not None:
                assert by_ticker[chosen["ticker"]].get("size") == largest["size"]

    def test_candidates_carry_cost_information(self):
        for c in _candidates(EQUITY):
            assert c["ter_pct"] is not None, f"{c['ticker']} offered without a TER"

    def test_candidates_are_real_catalog_tickers(self):
        from src.catalog import _load_funds

        known = {f["ticker"] for f in _load_funds()}
        for sleeve in (EQUITY, BOND):
            assert all(c["ticker"] in known for c in _candidates(sleeve))

    def test_headline_leads_with_what_matters(self):
        # BUG-11: "these percentages are the application's own" had drifted into the middle
        # of a paragraph about fund ordering. It is the sentence a user must not miss.
        a = propose_allocation(25, "growth")["assumptions"]
        assert a.startswith("These percentages are this application's own policy")
        assert len(a) < 300, "the headline must stay short enough to be read"

    def test_detail_carries_the_ordering_rationale(self):
        d = propose_allocation(25, "growth")["assumptions_detail"]
        assert "curated catalog" in d
        assert "broadest region" in d, "equity ordering must be disclosed"
        assert "defensive" in d, "bond ordering must be disclosed"
        assert "not a judgement" in d

    def test_no_internal_vocabulary_in_user_facing_text(self):
        # "catalog predates provenance tracking" was a note to ourselves.
        for field in ("assumptions", "assumptions_detail"):
            assert "provenance tracking" not in propose_allocation(25, "growth")[field]


class TestBuildPortfolio:
    """BUG-2: per-fund weights must be computed, never improvised by the model."""

    def test_defaults_to_one_fund_per_sleeve(self):
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth")
        assert len(r["holdings"]) == 2
        assert {h["sleeve"] for h in r["holdings"]} == {EQUITY, BOND}

    def test_weights_total_exactly_100(self):
        from src.allocation import build_portfolio

        for years, band in [(5, "conservative"), (15, "balanced"), (25, "growth")]:
            r = build_portfolio(years, band)
            assert r["total_weight_pct"] == 100.0

    def test_even_split_within_a_sleeve_still_totals_100(self):
        # Rounding remainder goes to the first holding, so 95/3 does not leave 99.99.
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth", equity_tickers=["VWCE.DE", "IWDA.AS", "IS3N.DE"])
        assert r["total_weight_pct"] == 100.0
        equity = [h["weight_pct"] for h in r["holdings"] if h["sleeve"] == EQUITY]
        assert sum(equity) == pytest.approx(95.0)

    def test_sleeve_weights_match_the_policy(self):
        from src.allocation import build_portfolio

        r = build_portfolio(15, "balanced", equity_tickers=["VWCE.DE", "IWDA.AS"])
        equity = sum(h["weight_pct"] for h in r["holdings"] if h["sleeve"] == EQUITY)
        assert equity == pytest.approx(r["sleeve_targets_pct"][EQUITY])

    def test_rejects_a_fund_in_the_wrong_sleeve(self):
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth", equity_tickers=["AGGU.L"])
        assert "error" in r and "not Equity" in r["error"]

    def test_rejects_a_ticker_outside_the_catalog(self):
        from src.allocation import build_portfolio

        assert "error" in build_portfolio(25, "growth", equity_tickers=["SPY"])

    def test_rejects_duplicates(self):
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth", equity_tickers=["VWCE.DE", "VWCE.DE"])
        assert "error" in r and "Duplicate" in r["error"]

    def test_a_build_the_analyser_would_refuse_is_rejected(self):
        # Trimming is per sleeve, so two sleeves that each fit could combine into a
        # portfolio the analyser caps out on — discovered one tool call later, after the
        # model had already described it.
        from src.allocation import build_portfolio
        from src.tools import _MAX_HOLDINGS

        eq = ["VWCE.DE", "IWDA.AS", "IS3N.DE", "CPXJ.L", "SPYI.DE",
              "XDWD.DE", "VFEM.L", "VAPX.L", "EIMI.L", "SWDA.L"]
        r = build_portfolio(25, "growth", equity_tickers=eq, bond_tickers=["AGGU.L"])
        assert "error" in r and str(_MAX_HOLDINGS) in r["error"]

    def test_the_largest_analysable_portfolio_is_allowed(self, fake_market):
        from src.allocation import build_portfolio
        from src.tools import _MAX_HOLDINGS, analyze_portfolio

        eq = ["VWCE.DE", "IWDA.AS", "IS3N.DE", "CPXJ.L", "SPYI.DE",
              "XDWD.DE", "VFEM.L", "VAPX.L", "EIMI.L"]
        r = build_portfolio(25, "growth", equity_tickers=eq, bond_tickers=["AGGU.L"])
        assert len(r["holdings"]) == _MAX_HOLDINGS
        fake_market({t: 61 for t in r["tickers"]})
        assert "error" not in analyze_portfolio(r["tickers"], r["weights"], period="5y")

    def test_analyze_ready_shape(self):
        # tickers/weights are handed straight to analyze_portfolio, so they must align
        # and the weights must be fractions summing to 1.
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth", equity_tickers=["VWCE.DE", "IS3N.DE"])
        assert len(r["tickers"]) == len(r["weights"])
        assert sum(r["weights"]) == pytest.approx(1.0)

    def test_even_split_is_disclosed(self):
        from src.allocation import build_portfolio

        assert "EVENLY" in build_portfolio(25, "growth")["assumptions_detail"]

    def test_carries_the_profile_disclosure(self):
        # BUG-1: the answer must be able to state which horizon was used, so the tool has
        # to hand both the number and a ready-made phrase to the model.
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth")
        assert r["horizon_years"] == 25
        assert "25-year horizon" in r["profile_used"] and "21y+" in r["profile_used"]


class TestProfileDisclosure:
    def test_phrase_names_horizon_band_and_risk(self):
        # "10 years or more" was silently pinned to 10; 11 would have moved equity 15 points.
        p = propose_allocation(10, "growth")["profile_used"]
        assert "10-year horizon" in p and "5-10y band" in p and "growth" in p

    def test_band_boundary_is_visible_in_the_phrase(self):
        assert "5-10y" in propose_allocation(10, "growth")["profile_used"]
        assert "11-20y" in propose_allocation(11, "growth")["profile_used"]


class TestBondSleeveIsDefensive:
    """BUG-4: the bond sleeve reduces risk, so it cannot be ordered like the equity one."""

    def test_no_high_yield_in_the_shortlist(self):
        # High yield correlates with equities; offering it as ballast misrepresents the sleeve.
        assert all(c["sub_type"] != "High yield" for c in _candidates(BOND))

    def test_no_emerging_market_debt_in_the_shortlist(self):
        # SEMB.L is labelled "Government" but is EM debt — sub_type alone is not enough.
        assert all(c["region"] != "Emerging Markets" for c in _candidates(BOND))

    def test_broad_investment_grade_leads(self):
        assert _candidates(BOND)[0]["sub_type"] == "Aggregate"

    def test_equity_ordering_is_unaffected(self):
        # The sleeves do different jobs: equities still lead on breadth.
        assert _candidates(EQUITY)[0]["region"] == "Global"

    def test_defensiveness_outranks_geography_for_bonds(self):
        from src.allocation import _bond_defensiveness

        ranks = [_bond_defensiveness({"sub_type": c["sub_type"], "region": c["region"]})
                 for c in _candidates(BOND)]
        assert ranks == sorted(ranks), "bond candidates must be ordered most-defensive first"

    def test_em_government_is_penalised_despite_its_label(self):
        from src.allocation import _bond_defensiveness

        developed = _bond_defensiveness({"sub_type": "Government", "region": "Europe"})
        emerging = _bond_defensiveness({"sub_type": "Government", "region": "Emerging Markets"})
        assert emerging > developed


class TestMinimumHoldingSize:
    """BUG-7: four funds across a 5% sleeve is 1.25% each — not worth owning."""

    def test_small_sleeve_is_trimmed_to_one_fund(self):
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth", bond_tickers=["AGGU.L", "IBTM.L", "IEGA.L", "IGLT.L"])
        bonds = [h for h in r["holdings"] if h["sleeve"] == BOND]
        assert len(bonds) == 1 and bonds[0]["weight_pct"] == 5.0

    def test_large_sleeve_keeps_every_fund(self):
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth", equity_tickers=["VWCE.DE", "IWDA.AS", "IS3N.DE", "CPXJ.L"])
        assert len([h for h in r["holdings"] if h["sleeve"] == EQUITY]) == 4

    def test_no_holding_falls_below_the_minimum(self):
        from src.allocation import MIN_HOLDING_PCT, build_portfolio

        for years, band in [(5, "conservative"), (15, "balanced"), (25, "growth")]:
            r = build_portfolio(
                years, band,
                equity_tickers=["VWCE.DE", "IWDA.AS", "IS3N.DE", "CPXJ.L"],
                bond_tickers=["AGGU.L", "IBTM.L", "IEGA.L", "IGLT.L"],
            )
            assert all(h["weight_pct"] >= MIN_HOLDING_PCT for h in r["holdings"])
            assert r["total_weight_pct"] == 100.0

    def test_trimming_is_reported_not_silent(self):
        # Quietly ignoring funds the user asked for is the same class of defect as
        # inventing a reason one was excluded (BUG-5).
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth", bond_tickers=["AGGU.L", "IBTM.L", "IEGA.L"])
        assert r["dropped_for_minimum"][BOND] == ["IBTM.L", "IEGA.L"]
        assert "HOLDINGS TRIMMED" in r["assumptions"]

    def test_highest_ranked_funds_survive_the_trim(self):
        from src.allocation import build_portfolio

        r = build_portfolio(25, "growth", bond_tickers=["AGGU.L", "IBTM.L", "IEGA.L", "IGLT.L"])
        assert [h["ticker"] for h in r["holdings"] if h["sleeve"] == BOND] == ["AGGU.L"]

    def test_partial_trim_keeps_what_fits(self):
        # A 25% sleeve affords five 5% holdings, so four survive untouched.
        from src.allocation import build_portfolio

        r = build_portfolio(15, "balanced", bond_tickers=["AGGU.L", "IBTM.L", "IEGA.L", "IGLT.L"])
        assert len([h for h in r["holdings"] if h["sleeve"] == BOND]) == 4
        assert r["dropped_for_minimum"] == {}

    def test_minimum_is_disclosed(self):
        from src.allocation import build_portfolio

        assert "smaller than 5%" in build_portfolio(25, "growth")["assumptions_detail"]




class TestWindowReporting:
    """BUG-3: the shortest-history holding silently governs every figure.

    Fixed histories rather than live data — "VWCE.DE has 85 months" is true today and will
    not be next year, so a passing network test proved the network was up.
    """

    def test_window_flags_the_limiting_holding(self, fake_market):
        from src.tools import analyze_portfolio

        fake_market({"LONG.DE": 120, "SHORT.DE": 85})
        w = analyze_portfolio(["SHORT.DE", "LONG.DE"], [0.95, 0.05], period="10y")["window"]
        assert w["shortened"] is True
        assert w["limited_by"] == ["SHORT.DE"]
        assert w["months_used"] < w["months_available_per_holding"]["LONG.DE"]

    def test_assumptions_lead_with_the_shortening(self, fake_market):
        from src.tools import analyze_portfolio

        fake_market({"LONG.DE": 120, "SHORT.DE": 85})
        r = analyze_portfolio(["SHORT.DE", "LONG.DE"], [0.95, 0.05], period="10y")
        assert r["assumptions"].startswith("WINDOW SHORTENED")

    def test_an_immaterial_edge_does_not_get_blamed(self, fake_market):
        """A window short because NOTHING reaches back far enough must not name a limiter.

        Gate E: `shortened` is true when either the requested period is unavailable OR the
        alignment falls materially short, but `limited_by` was computed as "any holding
        shorter than the longest" with no materiality test. So 85 and 84 months against a
        10-year request reported "limited by" the 84-month fund — when neither reaches ten
        years and one month is a ragged edge. The disclosure named the wrong cause.
        """
        from src.tools import analyze_portfolio, compare_funds

        fake_market({"LONG.DE": 85, "SHORT.DE": 84})
        for w in (analyze_portfolio(["LONG.DE", "SHORT.DE"], [0.5, 0.5], period="10y")["window"],
                  compare_funds(["LONG.DE", "SHORT.DE"], period="10y")["window"]):
            assert w["shortened"] is True          # 83 of 120 months is a real shortfall
            assert w["limited_by"] == []           # ...but no single holding caused it
            assert "do not have that much listed history" in w["note"]
            assert "limited by" not in w["note"]

    def test_a_material_limiter_is_still_named(self, fake_market):
        from src.tools import compare_funds

        fake_market({"LONG.DE": 120, "VWCE.DE": 85})
        w = compare_funds(["LONG.DE", "VWCE.DE"], period="10y")["window"]
        assert w["limited_by"] == ["VWCE.DE"]
        assert "limited by VWCE.DE" in w["note"]

    def test_equal_history_is_not_flagged(self, fake_market):
        from src.tools import analyze_portfolio

        fake_market({"A.DE": 61, "B.DE": 61})
        w = analyze_portfolio(["A.DE", "B.DE"], [0.6, 0.4], period="5y")["window"]
        assert w["shortened"] is False and w["limited_by"] == []


class TestComparisonAlignment:
    """BUG-8: a comparison over unequal windows is a comparison in layout only."""

    def test_all_rows_share_one_window(self, fake_market):
        from src.tools import compare_funds

        fake_market({"LONG.DE": 120, "SHORT.DE": 85})
        rows = [r for r in compare_funds(["LONG.DE", "SHORT.DE"], period="10y")["rows"]
                if "error" not in r]
        assert len({r["n_months"] for r in rows}) == 1

    def test_window_names_the_limiting_fund(self, fake_market):
        from src.tools import compare_funds

        fake_market({"LONG.DE": 120, "SHORT.DE": 85})
        w = compare_funds(["LONG.DE", "SHORT.DE"], period="10y")["window"]
        assert w["limited_by"] == ["SHORT.DE"]
        assert w["months_available_per_holding"]["LONG.DE"] > w["months_used"]

    def test_alignment_is_disclosed(self, fake_market):
        from src.tools import compare_funds

        fake_market({"LONG.DE": 120, "SHORT.DE": 85})
        assert compare_funds(["LONG.DE", "SHORT.DE"], period="10y")["assumptions"].startswith(
            "WINDOW ALIGNED AND SHORTENED"
        )

    def test_a_failing_ticker_does_not_collapse_the_comparison(self, fake_market):
        from src.tools import compare_funds

        fake_market({"GOOD.DE": 60})
        r = compare_funds(["GOOD.DE", "NOPE.XX"], period="5y")
        assert any("error" in row for row in r["rows"])
        assert any("error" not in row for row in r["rows"])


class TestSingleFundWindow:
    """BUG-9: a fund quoted as '10y' with 84 months is making a different claim."""

    def test_short_listing_is_flagged(self, fake_market):
        from src.tools import get_fund_metrics

        fake_market({"SHORT.DE": 85})
        w = get_fund_metrics("SHORT.DE", period="10y")["window"]
        assert w["shortened"] is True and w["months_used"] < w["months_expected"]

    def test_short_listing_leads_the_assumptions(self, fake_market):
        from src.tools import get_fund_metrics

        fake_market({"SHORT.DE": 85})
        assert get_fund_metrics("SHORT.DE", period="10y")["assumptions"].startswith("SHORT HISTORY")

    def test_full_history_is_not_flagged(self, fake_market):
        from src.tools import get_fund_metrics

        fake_market({"FULL.DE": 61})
        assert get_fund_metrics("FULL.DE", period="5y")["window"]["shortened"] is False


class TestCatalogFiltering:
    """BUG-15: asking for "a European equity ETF" must be answerable in one call."""

    def test_filters_narrow_the_result(self):
        from src.catalog import list_example_funds

        r = list_example_funds(asset_class="Equity", region="Europe")
        funds = [f for v in r["by_asset_class"].values() for f in v]
        assert funds and all(f["region"] == "Europe" for f in funds)
        assert list(r["by_asset_class"]) == ["Equity"]

    def test_count_reflects_what_is_returned(self):
        # Reporting the whole catalog beside a filtered list invites "91 funds" over nine.
        from src.catalog import list_example_funds

        r = list_example_funds(asset_class="Equity", region="Europe")
        assert r["count"] == sum(len(v) for v in r["by_asset_class"].values())
        assert r["count"] < r["catalog_total"]

    def test_unfiltered_returns_everything(self):
        from src.catalog import list_example_funds

        r = list_example_funds()
        assert r["count"] == r["catalog_total"]

    def test_an_empty_filter_combination_is_empty_not_everything(self):
        from src.catalog import list_example_funds

        r = list_example_funds(asset_class="Bond", region="Japan")
        assert r["count"] == 0


class TestWindowDisclosureIsRendered:
    """The shortened-window disclosure is the APP's job, not the model's.

    Four attempts to verify from the answer text that the model told the reader the window
    fell short failed in both directions — passing "it was not materially shortened" and
    rejecting "84 months of the 120 months requested". Deciding "actual < requested" from
    open prose is not something a phrase list can do, so the tool's own sentence is rendered
    beside the numbers instead. These tests are what makes that a guarantee rather than an
    intention.
    """

    def test_returns_the_note_when_shortened(self):
        from src.tools import window_disclosure

        note = "measured over 84 months — not the full 10y requested"
        assert window_disclosure({"window": {"shortened": True, "note": note}}) == note

    @pytest.mark.parametrize("window", [
        {"shortened": True},                                   # note never set
        {"shortened": True, "note": ""},                       # note emptied
        {"shortened": True, "note": None},                     # note nulled
        {"shortened": True, "note": "   "},                    # note whitespace
    ])
    def test_a_shortened_window_without_a_note_still_discloses(self, window):
        """The guarantee must fail CLOSED.

        The window dict is untyped, so a producer that stopped composing the sentence would
        take the disclosure with it and the renderer would show nothing — silence being the
        one outcome this exists to prevent. Gate E round 5.
        """
        from src.tools import window_disclosure

        note = window_disclosure({"window": window})
        assert note, "a shortened window must always produce something to render"
        assert "shortened" in note

    @pytest.mark.parametrize("note", [42, {"a": 1}, ["x"], True, 0.5])
    def test_a_non_string_note_uses_the_fallback_rather_than_raising(self, note):
        """`.strip()` on whatever the dict held raised AttributeError, crashing past the
        very fallback that exists because this dict is untyped. Gate E round 5b."""
        from src.tools import window_disclosure

        out = window_disclosure({"window": {"shortened": True, "months_used": 84, "note": note}})
        assert out and "shortened" in out

    def test_the_fallback_carries_what_is_known(self):
        from src.tools import window_disclosure

        note = window_disclosure({"window": {
            "shortened": True, "months_used": 84, "requested_period": "10y", "note": ""}})
        assert "84 months" in note and "10y" in note

    def test_returns_nothing_when_not_shortened(self):
        from src.tools import window_disclosure

        assert window_disclosure({"window": {"shortened": False, "note": "x"}}) is None
        assert window_disclosure({"window": {}}) is None
        assert window_disclosure({}) is None
        assert window_disclosure(None) is None

    def test_every_window_bearing_tool_renders_it(self):
        """Each branch must call the renderer ITSELF.

        The first version of this test asserted that the three branches exist and that the
        renderer is called at least three times *anywhere* in the function — two true facts
        joined by nothing. Moving all three calls into one branch left it passing, which is
        the same conjunction defect the acceptance harness kept producing, reproduced in the
        test written to guard against it.
        """
        import ast
        import pathlib

        tree = ast.parse(pathlib.Path(__file__).resolve().parent.parent.joinpath("app.py").read_text(encoding="utf-8"))
        render = next(n for n in ast.walk(tree)
                      if isinstance(n, ast.FunctionDef) and n.name == "_render_tool_result")

        def branch_bodies(node):
            """Map each `tool == "X"` branch to the statements it owns, ignoring nesting."""
            found = {}
            while isinstance(node, ast.If):
                names = [c.value for c in ast.walk(node.test)
                         if isinstance(c, ast.Constant) and isinstance(c.value, str)]
                for name in names:
                    found[name] = node.body
                node = node.orelse[0] if len(node.orelse) == 1 else None
            return found

        # The FIRST `if` in the function is the error guard, not the tool chain — pick the
        # branch chain that actually dispatches on a tool name.
        chain = next(
            node for node in render.body
            if isinstance(node, ast.If)
            and any(isinstance(c, ast.Constant) and c.value == "get_fund_metrics"
                    for c in ast.walk(node))
        )
        bodies = branch_bodies(chain)
        for tool in ("get_fund_metrics", "compare_funds", "analyze_portfolio"):
            assert tool in bodies, f"no branch found for {tool}"
            direct = [
                st for st in bodies[tool]                      # top level of THIS branch,
                if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call)  # unconditional
                and isinstance(st.value.func, ast.Name)
                and st.value.func.id == "_render_window_disclosure"
                # ...and passing THIS branch's result. Checking the callee alone accepted
                # `_render_window_disclosure({})`, which can never disclose anything.
                and len(st.value.args) == 1
                and isinstance(st.value.args[0], ast.Name)
                and st.value.args[0].id == "result"
                and not st.value.keywords
            ]
            assert direct, (
                f"the {tool} branch must call _render_window_disclosure(result) directly and "
                "unconditionally; a call in a sibling branch does not disclose this one"
            )

    def test_an_unknown_tool_hits_a_terminal_branch_that_still_discloses(self):
        """The chain must not fall off the end silently.

        Every assertion above is about the three tools that already have branches, and the
        tuple they iterate is hardcoded — so this suite guarded the branches that exist rather
        than the ones that should. A tenth window-bearing tool added without a branch used to
        render nothing at all: no card, no numbers, and no disclosure, while these tests
        stayed green.

        A terminal `else` closes that. It is asserted here rather than left to review because
        it is exactly the kind of defensive branch that gets deleted as dead code by someone
        who has not read this docstring.
        """
        import ast
        import pathlib

        tree = ast.parse(pathlib.Path(__file__).resolve().parent.parent.joinpath("app.py").read_text(encoding="utf-8"))
        render = next(n for n in ast.walk(tree)
                      if isinstance(n, ast.FunctionDef) and n.name == "_render_tool_result")
        chain = next(
            node for node in render.body
            if isinstance(node, ast.If)
            and any(isinstance(c, ast.Constant) and c.value == "get_fund_metrics"
                    for c in ast.walk(node))
        )
        # Walk to the last `elif` in the chain; its `orelse` is the terminal branch.
        node = chain
        while len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            node = node.orelse[0]
        assert node.orelse, (
            "_render_tool_result must end in an `else` — without one an unrecognised tool "
            "renders nothing at all, disclosure included"
        )
        direct = [
            st for st in node.orelse
            if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call)
            and isinstance(st.value.func, ast.Name)
            and st.value.func.id == "_render_window_disclosure"
            and len(st.value.args) == 1
            and isinstance(st.value.args[0], ast.Name)
            and st.value.args[0].id == "result"
            and not st.value.keywords
        ]
        assert direct, (
            "the terminal branch must call _render_window_disclosure(result) too — a tool with "
            "no display format still has a window, and silence is the one outcome this prevents"
        )

    def test_a_real_shortened_result_produces_a_note(self, fake_market):
        from src.tools import compare_funds, window_disclosure

        fake_market({"LONG.DE": 120, "VWCE.DE": 85})
        note = window_disclosure(compare_funds(["LONG.DE", "VWCE.DE"], period="10y"))
        assert note and "not the full 10y requested" in note and "VWCE.DE" in note


class TestProvenanceIndex:
    """Which card renders the 'how these numbers were chosen' essay.

    A model may call `propose_allocation` and `build_portfolio` in one turn — `qwen3.6:35b-mlx`
    did — and both results carry the essay, so the app rendered ~250 identical words twice.
    The selection rule is deliberately "longest", not "first": `build_portfolio` discloses two
    extra rules, so keeping the earlier card would fix the cosmetics by dropping disclosure.
    """

    SHORT = "Percentages are app policy, not research."
    LONG = SHORT + " Within a sleeve the split is EVEN. No holding below 5%."

    def _tr(self, tool, detail, **extra):
        return {"tool": tool, "result": {"assumptions_detail": detail, **extra}}

    def test_single_allocation_result_owns_it(self):
        assert provenance_index([self._tr("propose_allocation", self.SHORT)]) == 0

    def test_longest_wins_when_a_turn_calls_both(self):
        results = [
            self._tr("propose_allocation", self.SHORT),
            self._tr("build_portfolio", self.LONG),
        ]
        assert provenance_index(results) == 1

    def test_longest_wins_regardless_of_order(self):
        """The superset must win even when it is rendered first — order must not decide."""
        results = [
            self._tr("build_portfolio", self.LONG),
            self._tr("propose_allocation", self.SHORT),
        ]
        assert provenance_index(results) == 0

    def test_exactly_one_index_is_selected(self):
        """The whole point: a turn calling both tools renders the essay once."""
        results = [
            self._tr("propose_allocation", self.SHORT),
            self._tr("build_portfolio", self.LONG),
        ]
        chosen = provenance_index(results)
        assert sum(1 for i in range(len(results)) if i == chosen) == 1

    def test_non_allocation_tools_are_ignored(self):
        results = [
            self._tr("get_fund_metrics", "irrelevant assumptions"),
            self._tr("compare_funds", "also irrelevant"),
            self._tr("propose_allocation", self.SHORT),
        ]
        assert provenance_index(results) == 2

    def test_errored_result_never_owns_it(self):
        results = [
            {"tool": "build_portfolio", "result": {"error": "boom", "assumptions_detail": self.LONG}},
            self._tr("propose_allocation", self.SHORT),
        ]
        assert provenance_index(results) == 1

    @pytest.mark.parametrize("detail", [None, "", "   ", 42, [], {}])
    def test_unusable_detail_is_not_provenance(self, detail):
        """Untyped dict: a non-string or blank must not claim the slot and blank the essay."""
        results = [
            self._tr("build_portfolio", detail),
            self._tr("propose_allocation", self.SHORT),
        ]
        assert provenance_index(results) == 1

    @pytest.mark.parametrize("results", [None, [], [{"not": "a tool result"}]])
    def test_nothing_to_render_returns_none(self, results):
        assert provenance_index(results) is None

    def test_real_tools_still_make_build_portfolio_the_superset(self):
        """The 'longest wins' rule is only safe while the longer essay is genuinely a superset.

        Measured when written: 1,249 chars vs 1,639, with the shorter contained in the longer.
        If a future edit gives the two tools divergent provenance, picking one card by length
        would start dropping disclosures — and this test is the tripwire, not the app.
        """
        from src.allocation import build_portfolio

        short = propose_allocation(20, "growth").get("assumptions_detail") or ""
        long_ = build_portfolio(20, "growth").get("assumptions_detail") or ""
        assert short and long_, "both tools must carry provenance"
        assert short in long_, "build_portfolio must remain a superset of propose_allocation"
        assert len(long_) > len(short), "the superset must be the longer of the two"
