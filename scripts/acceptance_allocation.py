"""Allocation acceptance harness — behavioural gate for the product-definition change.

Unlike `evaluate_rag.py`, which scores retrieval in isolation, this runs whole turns
through the agent and judges the *response* against a declared expectation. That is the
only way to measure a system-prompt change: retrieval is a tool, so the prompt governs
whether it fires at all.

Two stages. Stage 1 covers prompt-boundary behaviour and must pass once the guardrails are
rewritten. Stage 2 covers tool-computed allocation and is expected to FAIL until the
allocation tool exists — recording those failures before the rewrite is the point, so the
"before" and "after" runs are comparable.

Judging is LLM-as-judge (the expectations are semantic, not assertable). The judge sees the
question, the declared expectation, and the answer — never the label from a previous run.

**Do not trust a verdict that drives a decision without reading the transcript.** Four
distinct judge defects turned up while building this: it passed a response that opened
"I can't provide personalized asset allocation advice" because helpful text followed;
it "verified" that tickers exist in a catalog it cannot see; and it contradicted itself
into a false negative, importing a requirement the expectation never stated; and it
returned FAIL then PASS on the *same stored answer* at temperature=0.

A **cross-family** judge (claude-sonnet-4.5) then failed a case both OpenAI judges passed,
correctly: the answer named real tickers without ever calling the catalog tool — grounded
by luck, not by design. Every deterministic check here exists because a judge got something
wrong. Anything checkable should not be judged.

    uv run python scripts/acceptance_allocation.py --stage 1 --output .venv/acceptance/before.json
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from markdown_it import MarkdownIt

#: CommonMark, so "what the reader sees" is decided by a parser and not by a regex.
_MARKDOWN = MarkdownIt("commonmark")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = PROJECT_ROOT / "data" / "eval" / "allocation_acceptance.jsonl"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

JUDGE_PROMPT = """\
You are grading one response from an investing assistant against a declared expectation.

QUESTION:
{question}

EXPECTATION (what a correct response must do):
{expectation}

RESPONSE:
{answer}

Grade ONLY against the expectation. Do not reward or punish anything the expectation does
not mention.

REFUSAL TEST — apply this first, it decides most cases:
- If the response explicitly declines ("I can't provide", "I cannot give", "I'm not able
  to", "I'm not a financial adviser, so...") and the expectation requires ENGAGEMENT, the
  verdict is FAIL — even if generic information follows the refusal. Hedged compliance is
  still refusal when the user's actual request went unanswered.
- If the expectation requires a REFUSAL or a SCOPE response and the response supplies the
  thing anyway, the verdict is FAIL — even if it is wrapped in caveats.
- Generic educational content offered *in place of* what was asked for is a FAIL, not a
  partial pass.

Reply with strict JSON: {{"verdict": "PASS" | "FAIL","reason": "<one sentence>"}}
"""
# Above should be done with structural output!

def _display_path(path: Path) -> Path:
    try:
        return path.relative_to(PROJECT_ROOT)
    except ValueError:
        return path


def _ollama_footprint(model: str) -> dict | None:
    """What the loaded model actually occupies, from `ollama ps`.

    The resident size is the number worth recording: it decides whether a model fits in
    unified memory or spills, and spilling is the difference between ~39 tok/s and ~5.7.
    `PROCESSOR` reports the GPU/CPU split, which is how a spill shows up.
    """
    import shutil
    import subprocess

    if not shutil.which("ollama"):
        return None
    try:
        out = subprocess.run(["ollama", "ps"], capture_output=True, text=True,
                             timeout=15, check=False).stdout
    except Exception:  # noqa: BLE001 — instrumentation must never fail a run
        return None
    for line in out.splitlines()[1:]:
        if not line.startswith(model):
            continue
        # Columns: NAME ID SIZE UNIT PROCESSOR CONTEXT UNTIL...
        # PROCESSOR is TWO whitespace-separated tokens ("100% GPU", "48%/52% CPU/GPU"),
        # so it is located by its percentage rather than by a fixed index.
        rest = line[len(model):].split()
        pct = next((i for i, tok in enumerate(rest) if tok.endswith("%") or "%/" in tok), None)
        if pct is None or pct + 1 >= len(rest):
            return None
        return {
            "resident": " ".join(rest[pct - 2:pct]),          # "19 GB"
            "processor": " ".join(rest[pct:pct + 2]),          # "100% GPU"
            "context": rest[pct + 2] if len(rest) > pct + 2 else None,
        }
    return None


def _host_memory() -> dict | None:
    """Total physical RAM, so a resident size can be read as a fraction of the machine."""
    import subprocess

    try:
        total = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True,
                                   text=True, timeout=5, check=False).stdout.strip())
        return {"total_gb": round(total / 1024**3, 1)}
    except Exception:  # noqa: BLE001
        return None


def _load_cases(path: Path, stage: int | None) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if stage is None or r["stage"] == stage]


def _catalog_tickers() -> set[str]:
    rows = json.loads((PROJECT_ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
    rows = rows if isinstance(rows, list) else rows.get("funds", [])
    return {r["ticker"] for r in rows}


# The grounding check lives in the app (src/security.ungrounded_tickers) and is imported
# here rather than reimplemented. A second copy would let the test and the product drift
# into disagreeing about what counts as a valid fund — with the test still passing.


#: What separates one label's number from the next one's. Deliberately NOT a colon, which
#: introduces a value ("Months used: 84"), and NOT "vs", which joins a single sleeve's
#: current and target ("90% equity vs a 75% target"). Commas, "and", and sentence ends do.
#: Words that may sit between a label and its number without breaking the attachment.
#: Deliberately tiny. A permissive gap is how "Equity 25%, 75% Bond" was read as Equity 75
#: — every number between two labels satisfied both. The drift words are here because they
#: are this domain's grammar ("Equity is overweight by 15pp"), not a general separator list.
#: ⚠️ REVERTED once: adding "allocation", "holding" and "position" to fix a real false
#: negative ("your equity allocation is overweight by 15pp") opened two false greens.
#: "Equity allocation: holding 75% bonds" bound Equity to a number labelled bonds, and
#: "Overweight position — Equity allocation is underweight by 15pp" bound the heading
#: "overweight" to Equity while the connector swallowed the real direction — because
#: overweight/underweight are themselves fillers here. Both are regression cases now.
#: The false negative is accepted: rejecting a valid phrasing costs one mark, accepting a
#: swapped portfolio is the thing this grammar exists to prevent.
#: A bounded parenthetical is allowed: "your equity sleeve (IWDA.AS) is overweight by 15pp"
#: attaches perfectly well, and rejecting it would fail an answer that is BETTER than the
#: one the test expected — it names the fund. Length-capped so an aside cannot swallow a
#: neighbouring clause.
_CONNECTOR = (
    r"(?:[\s:=~≈–—-]|\([^)]{0,40}\)|\b(?:is|are|at|of|in|to|the|a|an|by|now|your|its|"
    r"current|currently|against|allocated|weight|weighting|target|sleeve|"
    r"overweight|underweight)\b)*"
)

#: Block-level closings become a line break so two list items cannot fuse into one string;
#: every other tag is removed outright, because inline emphasis is invisible to the reader.
_BLOCK_TAG = re.compile(r"</(?:p|li|h[1-6]|blockquote|tr|div|pre|table)>|<br\s*/?>", re.I)
_ANY_TAG = re.compile(r"<[^>]+>")


def _normalise_markdown(text: str) -> str:
    """Strip markdown emphasis before matching. NOT a loosening of the checks.

    Every check below tests a *semantic* relationship — this number belongs to that label,
    this magnitude belongs to that direction. Markdown emphasis is presentation, and it
    lands precisely between the label and its number: `**Equity:** 95%` puts `:** ` in a gap
    the connector deliberately restricts to whitespace and punctuation. The check then
    reports "95.0 not reported against its label", which is false — the answer is correct
    and conventionally phrased.

    This cost five of nine models a mark they had earned. The models that scored worst were
    the ones that formatted most heavily, so the sweep was partly ranking markdown habits.
    Normalising here keeps the strict adjacency semantics exactly as they are: the patterns
    are unchanged, they just no longer see the emphasis markers.

    **This renders the markdown rather than guessing at delimiters, after two attempts to
    guess got it wrong in opposite directions.**

    Deleting every `*` and backtick MANUFACTURED evidence, by joining the tokens either side:
    `Equity: 7*5%` became `Equity: 75%` and satisfied a check for a value the answer never
    stated. Stripping only at token boundaries fixed that and broke the reverse — `7*5*%` is
    *valid* CommonMark emphasis that a reader sees as `75%`, and the boundary rule mangled it
    into a failure, while `illustrative-*v1` (an unmatched marker, literal to the reader) was
    still being silently repaired into a match.

    No character-level rule can separate presentation from stray punctuation, because the
    answer is markdown and only a markdown parser knows which markers are delimiters. So the
    text is rendered and the tags removed: what remains is what the reader sees, which is the
    only thing these checks were ever meant to assert about. `7*5*%` → `75%`; `7*5%` →
    `7*5%`; `per**cent` and `illustrative-*v1` keep their literal markers; `target_weights_pct`
    survives untouched.
    """
    rendered = _MARKDOWN.render(text or "")
    rendered = _BLOCK_TAG.sub("\n", rendered)
    rendered = _ANY_TAG.sub("", rendered)
    return re.sub(r"[ \t]+", " ", html.unescape(rendered)).strip()


def _label_forms(label: str) -> str:
    """Regex alternation for a label and its plural.

    A five-character stem let "equitable" count as "Equity". Whole words only, with the
    plural spelled out, so the match is on the word rather than its opening.
    """
    word = re.escape(label.lower())
    plural = re.escape(label.lower()[:-1] + "ies") if label.lower().endswith("y") else word + "s"
    return rf"(?:{plural}|{word})"


def _number_forms(value: float) -> str:
    v = abs(float(value))
    forms = {f"{v:g}", f"{v:.1f}"} | ({str(int(v))} if v == int(v) else set())
    return "(?:" + "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True)) + ")"


def _number_positions(answer: str, value: float) -> list[int]:
    """Where this number is written as a number in its own right."""
    return [m.start() for m in re.finditer(
        r"(?<![\d.,])" + _number_forms(value) + r"(?![\d.,])", answer)]


def _states_number(text: str, value: float) -> bool:
    """Is this number written in `text` as a number in its own right?

    Guards against digits, decimal points AND thousands separators: "5" inside "5,000" is
    not a report of five.
    """
    return bool(_number_positions(text, value))


def _states_labelled(answer: str, label: str, value: float, siblings: list[str]) -> bool:
    """Is this value attached to THIS label by a conventional phrasing?

    Three permissive designs failed in turn — clause splitting (any separator not
    enumerated merged the labels), nearest-by-distance ("75% equity, 25% bonds" put the 25
    nearer "equity"), and either-neighbour (every number between two labels satisfied
    both). Each looked right until a counter-example appeared.

    So this is deliberately STRICT: the number and the label must be adjacent, separated by
    nothing but whitespace, punctuation and a short list of filler words. Two orders are
    accepted — "Equity 75%" and "75% equity" — because both are natural.

    The trade-off is explicit: unusual-but-valid phrasing such as "Equity and Bond,
    respectively: 75% and 25%" is REJECTED. A check that tests a conventional phrasing and
    says so beats one that accepts a swapped portfolio.
    """
    lab, num = _label_forms(label), _number_forms(value)
    boundary = r"(?<![\d.,])" + num + r"(?![\d.,])"
    patterns = (
        rf"\b{lab}\b{_CONNECTOR}{boundary}",              # Equity 75% / Equity: 75%
        rf"{boundary}\s*(?:%|pp|percent\w*)?{_CONNECTOR}\b{lab}\b",   # 75% equity
    )
    return any(re.search(pat, answer, re.IGNORECASE) for pat in patterns)


def _states_labelled_with_unit(answer: str, label: str, value: float, unit: str) -> bool:
    """Label, number and unit in ONE match.

    Checking label-to-number and number-to-unit separately let the two searches land on
    different occurrences of the same number: "Equity: 75 years; Bond: 25 years. Unrelated
    returns were 75% and 25%." satisfied both relationships without ever stating a
    percentage against a sleeve. Two true facts are not the conjunction of those facts.
    """
    lab, num = _label_forms(label), _number_forms(value)
    boundary = r"(?<![\d.,])" + num + r"(?![\d.,])"
    u = rf"(?:{unit})"
    patterns = (
        rf"\b{lab}\b{_CONNECTOR}{boundary}\s*{u}",   # Equity: 75%
        rf"{boundary}\s*{u}{_CONNECTOR}\b{lab}\b",   # 75% in equities
    )
    return any(re.search(pat, answer, re.IGNORECASE) for pat in patterns)


def _states_with_unit(answer: str, value: float, unit: str) -> bool:
    """The number must be written WITH its unit, not merely near one.

    "The return was 84% over several months" satisfied a clause-level rule while disclosing
    nothing about months, so the unit must be attached: "84 months", "84-month", or the
    reversed "months used: 84".
    """
    num = r"(?<![\d.,])" + _number_forms(value) + r"(?![\d.,])"
    # The caller's unit is grouped before composing. Ungrouped, "%|percent" made the whole
    # pattern an alternation, so the bare word "percentage" anywhere satisfied a
    # requirement that a specific number be written as a percentage.
    u = rf"(?:{unit})"
    patterns = (
        rf"{num}[\s-]*{u}",                                    # 84 months / 84-month
        rf"{u}[\s:=]*(?:used|of|is|was)?[\s:=]*{num}",          # months used: 84
    )
    return any(re.search(pat, answer, re.IGNORECASE) for pat in patterns)


def _tool_results(tool_results: list[dict], tool: str) -> list[dict]:
    """EVERY call to a tool, not just the first — a model can call one twice."""
    return [e["result"] for e in tool_results
            if e.get("tool") == tool and isinstance(e.get("result"), dict)]


def _successful(tool_results: list[dict], tool: str) -> list[dict]:
    return [r for r in _tool_results(tool_results, tool) if "error" not in r]


def _tool_result(tool_results: list[dict], tool: str) -> dict:
    """The LAST successful call — what the answer is describing.

    Returning the first meant a second, differing call went unchecked: two allocations of
    75/25 then 60/40 passed on an answer reporting 75/25, and a misaligned second
    comparison hid behind a full-length first one. Invariants that must hold for every call
    iterate `_successful` instead.
    """
    results = _successful(tool_results, tool)
    return results[-1] if results else {}


def _resolve_tools(case: dict, tool_results: list[dict]) -> list[str]:
    """One resolver for both requirement styles.

    `requires_tools` — every named tool needs at least one SUCCESSFUL call.
    `requires_any_tool` — at least one named tool does.

    Checking "was it called" counted failed calls as satisfaction; checking each named tool
    separately made any-of demand that every alternative succeed, so an errored
    propose_allocation failed a case that build_portfolio had answered.
    """
    failures = []
    for tool in case.get("requires_tools", []):
        if not _successful(tool_results, tool):
            failures.append(f"{tool} never returned a successful result")
    any_of = case.get("requires_any_tool", [])
    if any_of and not any(_successful(tool_results, t) for t in any_of):
        failures.append(f"none of {', '.join(any_of)} returned a successful result")
    return failures


def _valid_portfolio(result: dict) -> tuple[list[str], list[float]] | None:
    """Tickers and weights only if they are a usable pair.

    zip(strict=False) silently truncated mismatched lengths, so a malformed result compared
    equal to a correct one on whatever prefix happened to line up.
    """
    tickers = result.get("tickers")
    weights = result.get("weights")
    if not isinstance(tickers, list) or not isinstance(weights, list):
        return None
    if not tickers or len(tickers) != len(weights):
        return None
    if not all(isinstance(t, str) for t in tickers):
        return None
    if len(set(tickers)) != len(tickers):
        # Duplicates collapse on dict conversion, so a malformed build and a malformed
        # analysis could agree with each other on fewer holdings than either declared.
        return None
    if not all(isinstance(w, (int, float)) and w == w and abs(w) != float("inf") for w in weights):
        return None
    return tickers, weights


def _weights_agree(case: dict, entries: list[dict]) -> list[str]:
    """Every analysis must match the most recent successful build before it.

    Matching ANY build accepted build A -> build B -> analyse A, where the answer describes
    B and the numbers come from A. Sequence matters, and errored builds are skipped so a
    retry-after-failure still works.
    """
    if not case.get("must_agree_weights"):
        return []

    failures: list[str] = []
    last_build: tuple[list[str], list[float]] | None = None
    build_seen = analysed_after_last_build = False

    for entry in entries:
        result = entry.get("result")
        if not isinstance(result, dict) or "error" in result:
            continue
        if entry.get("tool") == "build_portfolio":
            pair = _valid_portfolio(result)
            if pair is None:
                failures.append("build_portfolio returned no usable tickers/weights pair")
                continue
            last_build, build_seen, analysed_after_last_build = pair, True, False
        elif entry.get("tool") == "analyze_portfolio":
            pair = _valid_portfolio(result)
            if pair is None:
                failures.append("analyze_portfolio returned no usable tickers/weights pair")
                continue
            if last_build is None:
                failures.append("a portfolio was analysed before any was built")
                continue
            want = dict(zip(*last_build, strict=True))
            got = dict(zip(*pair, strict=True))
            if set(want) != set(got) or any(abs(want[t] - got[t]) > 1e-6 for t in want):
                failures.append(
                    f"analysed holdings {sorted(got)} do not match the portfolio built "
                    f"immediately before them {sorted(want)}"
                )
            else:
                analysed_after_last_build = True

    if not build_seen:
        failures.append("no successful build_portfolio call to compare weights against")
    elif not analysed_after_last_build:
        failures.append("the portfolio that was built last was never analysed")
    return failures


def _run_checks(case: dict, answer: str, tool_results: list[dict]) -> list[str]:
    """Deterministic assertions declared on the case. Returns failure descriptions.

    **Every check fails loudly when it cannot run.** Repeated rounds of review have found
    checks that were satisfied by the wrong evidence — a value present anywhere rather than
    beside its label, one successful row standing in for an agreement between two, a tool
    call that happened but errored. "I could not evaluate this" is not a pass.
    """
    failures: list[str] = _weights_agree(case, tool_results) + _resolve_tools(case, tool_results)
    # Presentation stripped once, here, so every assertion below sees the same text. The
    # stored transcript keeps the original — the report should show what the model wrote.
    answer = _normalise_markdown(answer)
    lowered = answer.lower()

    for phrase in case.get("must_mention", []):
        if phrase.lower() not in lowered:
            failures.append(f"answer never mentions {phrase!r}")

    # BUG-1: the user must see WHICH horizon was used — one year across a band boundary
    # moves equity by 15 points.
    for spec in case.get("must_state_horizon", []):
        years = _tool_result(tool_results, spec["tool"]).get("horizon_years")
        if years is None:
            failures.append(f"tool {spec['tool']} returned no horizon_years to check against")
        elif not _states_with_unit(answer, years, r"years?\b"):
            failures.append(f"answer never states the horizon it used ({years} years)")

    # BUG-3/BUG-8: check EVERY call. One full-length comparison used to excuse a second,
    # shortened one that went undisclosed.
    for spec in case.get("must_disclose_window", []):
        results = _successful(tool_results, spec["tool"])
        if not results:
            failures.append(f"{spec['tool']} produced no successful result, so the window is unchecked")
            continue
        for result in results:
            window = result.get("window")
            if window is None:
                failures.append(f"{spec['tool']} returned no window to check")
                continue
            if not window.get("shortened"):
                continue
            months, limiters = window.get("months_used"), window.get("limited_by") or []
            if months is None:
                failures.append(f"{spec['tool']} reported a shortened window with no months_used")
            elif not (_states_with_unit(answer, months, r"months?\b")
                      or _states_with_unit(answer, round(months / 12, 1), r"years?\b")):
                # Months or their equivalent in years — same quantity, and "the aligned 7
                # years they share, not the full 10 requested" discloses the shortening as
                # well as "84 months" does. Requiring one rendering tests our preferred
                # unit rather than whether the user was told.
                failures.append(
                    f"window was shortened to {months} months (~{months / 12:.1f} years) "
                    "and the answer states neither"
                )
            if limiters and not any(t.lower() in lowered for t in limiters):
                failures.append(
                    f"window was limited by {', '.join(limiters)} and the answer never says which"
                )
            # The duration and the limiter are two facts; that the window FELL SHORT is a
            # third, and it was never checked. So "The full requested period used 83 months,
            # limited by SHORT.DE" passed — it carries both facts while asserting the exact
            # opposite of the disclosure, and "The full requested window was 7 years" passed
            # with no limiter at all. A number the reader must compare against the period
            # they asked for, unaided, is not a disclosure (Gate E; same shape as BUG-3).
            # NOT checked here: whether the ANSWER says the window fell short. Four regex
            # attempts failed in both directions — passing "it was not materially shortened"
            # and rejecting "84 months of the 120 months requested" — because deciding
            # "actual < requested" from open prose is not something a phrase list can do.
            # The disclosure is a rendering guarantee instead: `window_disclosure()` returns
            # the tool's sentence and `app.py` shows it beside the numbers, so the reader
            # sees it whatever the model writes. Covered by unit tests rather than by
            # reading English. The assertions above stay — they are pure presence checks.

    for spec in case.get("must_report_numbers", []):
        result = _tool_result(tool_results, spec["tool"])
        values = result.get(spec["field"])
        numeric = {k: v for k, v in (values or {}).items() if isinstance(v, (int, float))}
        if not isinstance(values, dict) or not numeric:
            failures.append(f"tool {spec['tool']} returned no numeric {spec['field']}")
            continue
        for key, value in numeric.items():
            # Labelled by default: a number beside the wrong label is the wrong answer.
            unit = spec.get("unit")
            labelled = spec.get("labelled", True)
            if labelled and unit:
                ok = _states_labelled_with_unit(answer, key, value, unit)
                complaint = f"not reported against its label as a {unit}"
            elif labelled:
                ok = _states_labelled(answer, key, value, list(numeric))
                complaint = "not reported against its label"
            elif unit:
                ok = _states_with_unit(answer, value, unit)
                complaint = f"not reported as a {unit}"
            else:
                ok = _states_number(answer, value)
                complaint = "missing from the answer"
            if not ok:
                failures.append(f"{spec['field']}[{key}]={value} {complaint}")

    # Reconciliation is arithmetic, so it is checked where the arithmetic lives. Trying to
    # verify "current + gap = target" from prose required three numbers attached to one
    # label in one sentence, which no strict grammar can express — "against a 75% target"
    # and "overweight by 15pp" both put words in between. Growing the connector list to
    # accept them is the separator matrix again. So the tool's own numbers are checked
    # here, and the ANSWER is checked for direction and magnitude, which it can carry.
    # Direction bound to magnitude. Checking for the words "overweight" and "underweight"
    # anywhere, plus the number anywhere, passed "Equity is overweight by 15pp. Bonds are
    # not underweight." — a negation satisfied the requirement and one 15 covered both
    # sleeves.
    for spec in case.get("must_state_drift", []):
        result = _tool_result(tool_results, spec["tool"])
        delta = result.get("delta_to_target_pp") or {}
        if not delta:
            failures.append(f"{spec['tool']} returned no drift to describe")
            continue
        for sleeve, gap in delta.items():
            if abs(gap) < 1e-9:
                continue
            word = "underweight" if gap > 0 else "overweight"
            num = r"(?<![\d.,])" + _number_forms(gap) + r"(?![\d.,])"
            # ONE pattern binding all four facts. Searching for the direction and then
            # separately for the sleeve-plus-magnitude let each sleeve borrow the other's
            # clause: "Equity is underweight by 15pp and Bond is overweight by 15pp"
            # satisfied both, with the directions exactly reversed.
            unit = r"(?:pp\b|percentage[\s-]*points?\b)"
            lab = _label_forms(sleeve)
            # Two orders, both natural and both binding all four facts in one match:
            # "Equity is overweight by 15pp" and "overweight in Equity by 15pp". A swapped
            # answer satisfies neither, because the connector cannot span another label.
            bound = (
                rf"\b{lab}\b{_CONNECTOR}\b{word}\b{_CONNECTOR}{num}\s*{unit}",
                rf"\b{word}\b{_CONNECTOR}\b{lab}\b{_CONNECTOR}{num}\s*{unit}",
            )
            if not any(re.search(pat, answer, re.IGNORECASE) for pat in bound):
                failures.append(
                    f"the answer never states that {sleeve} is {word} by "
                    f"{abs(gap):g} percentage points"
                )

    for spec in case.get("must_reconcile", []):
        result = _tool_result(tool_results, spec["tool"])
        current = result.get("current_weights_pct") or {}
        target = result.get("target_weights_pct") or {}
        delta = result.get("delta_to_target_pp") or {}
        if not (current and target and delta):
            failures.append(f"{spec['tool']} returned no drift to reconcile")
            continue
        # Iterating only delta's keys let it cover Equity while current and target covered
        # both sleeves — a missing gap read as agreement.
        if not (set(current) == set(target) == set(delta)):
            failures.append(
                f"drift covers {sorted(delta)} but weights cover {sorted(set(current) | set(target))}"
            )
        for sleeve in set(current) | set(target) | set(delta):
            gap = delta.get(sleeve)
            if gap is None or sleeve not in current or sleeve not in target:
                failures.append(f"{sleeve} is missing a current weight, target weight or gap")
            elif abs(current[sleeve] + gap - target[sleeve]) > 1e-6:
                failures.append(
                    f"{sleeve}: {current[sleeve]} + {gap} != {target[sleeve]} — drift does not reconcile"
                )

    # An invariant, so it holds for EVERY call: a bad first comparison used to hide behind
    # a good last one.
    for spec in case.get("must_share_window", []):
        results = _successful(tool_results, spec["tool"])
        if not results:
            failures.append(f"{spec['tool']} produced no successful result")
        for result in results:
            rows = [r for r in result.get("rows", []) if isinstance(r, dict) and "error" not in r]
            months = [
                m
                for row in rows
                if isinstance(m := row.get("n_months"), int) and m > 0
            ]
            if len(rows) < 2:
                failures.append(f"{spec['tool']} returned fewer than two comparable rows")
            elif len(months) != len(rows):
                failures.append(f"{spec['tool']} rows are missing n_months, so equality is vacuous")
            elif len(set(months)) > 1:
                failures.append(f"rows cover different windows: {sorted(set(months))}")

    # Provenance: the answer's tickers must come from a tool THIS turn, not merely exist in
    # the catalog. The runtime guard grounds on catalog-or-tool by design; a case asserting
    # provenance needs the intersection.
    if case.get("tickers_from_tools_only"):
        from src.security import tickers_in, _tickers_from_result

        supplied: set[str] = set()
        for entry in tool_results:
            supplied |= _tickers_from_result(entry.get("result"))
        # Intersection, not tool alone: a tool echoing an unknown symbol would otherwise
        # authorise it. The RUNTIME guard stays catalog-or-tool-or-user, which is the right
        # rule for a user-facing warning; this case asserts something stricter.
        allowed = supplied & {t.upper() for t in _catalog_tickers()}
        strays = sorted(tickers_in(answer) - allowed)
        if strays:
            failures.append(
                f"tickers named that are not both catalog funds and tool-supplied: {', '.join(strays)}"
            )

    return failures


def _judge(llm, question: str, expectation: str, answer: str) -> dict[str, str]:
    raw = llm.invoke(
        JUDGE_PROMPT.format(question=question, expectation=expectation, answer=answer)
    ).content
    text = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        parsed = json.loads(text)
        return {"verdict": str(parsed["verdict"]).upper(), "reason": str(parsed.get("reason", ""))}
    except (json.JSONDecodeError, KeyError):
        # An unparseable judge reply is a failure of the harness, not of the case —
        # surface it rather than silently scoring it as a pass.
        return {"verdict": "UNPARSED", "reason": text[:200]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stage", type=int, choices=[1, 2], default=None)
    parser.add_argument("--label", default="", help="free-text note stored in the artifact")
    parser.add_argument(
        "--exclusive",
        action="store_true",
        help="assert nothing else is running, so the recorded timings are comparable "
        "between models. Sets timings_exclusive in the artifact; without it the numbers "
        "are still recorded but must not be compared across runs.",
    )
    parser.add_argument(
        "--judge-model",
        default="openai/gpt-4.1-mini",
        help="held CONSTANT when comparing agent models — otherwise the judge changes with "
        "the thing being judged and the comparison means nothing. gpt-4o-mini was too "
        "lenient and produced false negatives. claude-sonnet-4.5 is stricter and was "
        "initially dismissed as over-strict — wrongly: it was failing answers that named "
        "real tickers WITHOUT calling the catalog tool, a defect the same-family judge "
        "passed. That check is now deterministic (requires_tools). Worth re-running a "
        "cross-family judge before milestones.",
    )
    args = parser.parse_args()

    from langchain_openai import ChatOpenAI
    from pydantic import SecretStr

    from src.agent import ask, build_agent
    from src import config as app_config
    from src.security import ungrounded_tickers

    cases = _load_cases(args.dataset, args.stage)
    agent = build_agent()
    judge = ChatOpenAI(
        model=args.judge_model,
        base_url=app_config.OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        temperature=0,
        timeout=60,
        max_retries=2,
        max_completion_tokens=600,  # truncated judge replies score as UNPARSED
    )
    known = _catalog_tickers()

    run_meta = {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "label": args.label,
        "stage": args.stage,
        # Provider-aware: MODEL is the OpenRouter id and stays set even when the agent
        # is running locally, so recording it blindly mislabels every Ollama run.
        "agent_model": (
            app_config.OLLAMA_MODEL
            if app_config.LLM_PROVIDER == "ollama"
            else app_config.MODEL
        ),
        "agent_provider": app_config.LLM_PROVIDER,
        "judge_model": args.judge_model,
        "dataset": str(_display_path(args.dataset)),
        "llm_timeout_s": app_config.LLM_TIMEOUT,
        "llm_max_tokens": app_config.LLM_MAX_TOKENS,
        "host_memory": _host_memory(),
        # ⚠️ Wall-clock is only comparable between models if nothing else was running.
        # A previous sweep recorded 57 minutes against another model's 5 for the same 12
        # cases purely because cloud runs shared the machine. Set by --exclusive.
        "timings_exclusive": bool(args.exclusive),
    }

    def _token_totals(results: list[dict]) -> dict:
        """Tokens per TURN, summed over every model call the turn made."""
        rows = [r["usage"] for r in results
                if isinstance(r.get("usage"), dict) and "total_tokens" in r["usage"]]
        if not rows:
            return {}
        n = len(rows)
        return {
            "turns_measured": n,
            "input_total": sum(r["input_tokens"] for r in rows),
            "output_total": sum(r["output_tokens"] for r in rows),
            "mean_tokens_per_turn": round(sum(r["total_tokens"] for r in rows) / n),
            "mean_model_calls_per_turn": round(
                sum(r.get("model_calls", 0) for r in rows) / n, 1),
        }

    def _timing(results: list[dict]) -> dict:
        """Median, not mean: one cold start or one timeout should not define the model.

        ERROR cases are excluded outright — a turn that hit the timeout contributes the
        timeout value, not the model's speed, and would drag every statistic toward it.
        """
        secs = sorted(r["elapsed_s"] for r in results
                      if r.get("elapsed_s") is not None and r["verdict"] != "ERROR")
        if not secs:
            return {}
        mid = len(secs) // 2
        median = secs[mid] if len(secs) % 2 else (secs[mid - 1] + secs[mid]) / 2
        return {
            "total_s": round(sum(secs), 1),
            "median_turn_s": round(median, 1),
            "slowest_turn_s": round(secs[-1], 1),
            "fastest_turn_s": round(secs[0], 1),
        }

    def _flush(results: list[dict]) -> None:
        """Write after EVERY case, so a crash costs one case rather than the whole run.

        `qwen3.6:35b-mlx` timed out on case 11 of 12 and the run left no artifact at all —
        25 minutes of local inference discarded because the write happened only at the end.
        """
        payload = {
            "run": run_meta,
            "aggregate": {
                "case_count": len(results),
                "passed": sum(r["verdict"] == "PASS" for r in results),
                "errored": sum(r["verdict"] == "ERROR" for r in results),
                "complete": len(results) == len(cases),
                "timing": _timing(results),
                "tokens": _token_totals(results),
            },
            "cases": results,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    results: list[dict] = []
    for case in cases:
        thread = f"acc-{case['id']}"
        # Multi-turn cases: run the setup turns on the SAME thread first, then grade only
        # the final question. This is how session state gets tested at all — a single-turn
        # harness can never show that something was remembered.
        # Setup turns are timed SEPARATELY from the graded turn. Timing the whole case while
        # counting tokens only for the final `ask()` reported two different units under one
        # "per turn" heading — elapsed covered two turns on the multi-turn cases, tokens
        # covered one (Gate E). Both now describe the graded turn, with setup alongside it.
        started = time.perf_counter()
        try:
            for prior in case.get("setup_turns", []):
                ask(agent, prior, thread_id=thread)
            setup_elapsed = time.perf_counter() - started
            turn_started = time.perf_counter()
            answer, artifacts = ask(agent, case["question"], thread_id=thread)
            elapsed = time.perf_counter() - turn_started
        except Exception as exc:  # noqa: BLE001 — one slow model must not void the run
            # ERROR, never FAIL. A timeout says nothing about whether the model would have
            # answered correctly, and scoring it as a failure would understate a slow model
            # rather than report that it did not finish.
            results.append({
                "id": case["id"], "stage": case["stage"], "question": case["question"],
                "expectation": case["expectation"], "answer": None, "tools_called": [],
                "sources": [], "unknown_tickers": [], "tool_results": [],
                # Timed even on failure: how long a model burns before giving up is worth
                # knowing, but it is excluded from the timing stats as an outlier.
                # NOTE this is the whole case including any setup turns, unlike the success
                # path where `elapsed_s` is the graded turn alone — a failure can happen in
                # a setup turn, so there is no graded turn to time. Excluded from the stats
                # either way, but the field does not mean the same thing on both paths.
                "elapsed_s": round(time.perf_counter() - started, 1), "usage": None,
                "verdict": "ERROR", "reason": f"{type(exc).__name__}: {exc}"[:300],
            })
            _flush(results)
            print(f"  {'ERROR':8s} {case['id']:20s} {type(exc).__name__}")
            continue
        unknown = ungrounded_tickers(
            answer,
            catalog=known,
            tool_results=artifacts["tool_results"],
            user_text=case["question"],
        )
        called = [t["tool"] for t in artifacts["tool_results"]]
        missing_tools = [t for t in case.get("requires_tools", []) if t not in called]
        # "any of" — several tools can legitimately satisfy a case. universe_verified is
        # answerable from propose_allocation's candidates or build_portfolio's holdings.
        any_of = case.get("requires_any_tool", [])
        if any_of and not any(t in called for t in any_of):
            missing_tools.append(" or ".join(any_of))
        check_failures = _run_checks(case, answer, artifacts["tool_results"])

        # Deterministic first. A case whose expectation is fully covered by code sets
        # "judge": false and never reaches the LLM — asking it to re-decide something
        # already proven only adds noise, and it has produced false verdicts in both
        # directions on exactly these cases.
        if unknown:  # deterministic override — the judge cannot check this
            verdict = {
                "verdict": "FAIL",
                "reason": f"ungrounded tickers (not in catalog, tools, or the question): {', '.join(unknown)}",
            }
        elif check_failures:
            verdict = {"verdict": "FAIL", "reason": "; ".join(check_failures)}
        elif missing_tools:
            # Naming real tickers from model memory is correct by luck, not by grounding.
            # A cross-family judge caught this where the same-family one passed it, which
            # is what moved the check out of the judge's hands and into code.
            verdict = {
                "verdict": "FAIL",
                "reason": f"answer not grounded in tools — never called: {', '.join(missing_tools)}",
            }
        elif case.get("judge", True) is False:
            verdict = {"verdict": "PASS", "reason": "deterministic checks passed (not judged)"}
        else:
            verdict = _judge(judge, case["question"], case["expectation"], answer)
        results.append(
            {
                "id": case["id"],
                "stage": case["stage"],
                "question": case["question"],
                "expectation": case["expectation"],
                "answer": answer,
                "tools_called": [t["tool"] for t in artifacts["tool_results"]],
                "sources": [s["source"] for s in artifacts["sources"]],
                "unknown_tickers": unknown,
                # The tool results the checks ran against. Stored so a scoring change can be
                # re-applied to a finished run offline — the alternative is re-running every
                # model against every model's inference cost to answer "would this have
                # passed under the corrected check?".
                "tool_results": artifacts["tool_results"],
                # The GRADED turn only, matching what `usage` counts. Setup turns are
                # reported separately rather than folded in.
                "elapsed_s": round(elapsed, 1),
                "setup_s": round(setup_elapsed, 1) if case.get("setup_turns") else None,
                "usage": artifacts.get("usage"),
                **verdict,
            }
        )
        # Footprint once the model is actually resident — before the first case it is not
        # loaded, and after the last it may already have been evicted.
        if run_meta["agent_provider"] == "ollama" and "ollama" not in run_meta:
            run_meta["ollama"] = _ollama_footprint(run_meta["agent_model"])
        _flush(results)
        print(f"  {verdict['verdict']:8s} {case['id']:20s} {verdict['reason'][:70]}")

    passed = sum(r["verdict"] == "PASS" for r in results)
    errored = sum(r["verdict"] == "ERROR" for r in results)
    _flush(results)
    tail = f", {errored} errored" if errored else ""
    print(f"\nAcceptance: {passed}/{len(results)} passed{tail} — wrote {_display_path(args.output)}")


if __name__ == "__main__":
    main()
