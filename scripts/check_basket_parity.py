"""Exhaustively diff the TypeScript weight arithmetic against Python's.

**Why this exists alongside `tests/fixtures/basket.json`.** The fixture pins a readable set of
cases and runs in the normal suite; this compares tens of thousands and runs on demand. The
fixture is the gate, and it was not enough on its own — twice. Both times the mechanism was
right and the *case selection* was fiction: first eight hand-picked cases that all happened to
round unambiguously, then a step-5 grid justified by an input `step` that enforces nothing.

A sampled fixture can only prove agreement where someone thought to look. This is a much wider
differential sweep — but it is **not** exhaustion of the reachable input space, and saying so
matters more than the number it prints:

* Up to ten holdings, which is the tool's maximum — but only a sampled set of weightings
  at each size, not every combination.
* Arbitrary finite decimals are pasteable. This covers integers, tenths, and a few families
  chosen to be awkward — not the decimals a person might paste.
* Order is exercised, but only because the cases below shuffle it. A sweep whose every
  `order` matched object insertion order would pass even if `normalise` ignored `order`
  entirely.
* Mutation of the caller's `weights`/`order` is checked here explicitly; a differential on
  return values alone would not see it.

So a clean run is strong evidence of agreement, not a proof of equivalence.

    uv run python scripts/check_basket_parity.py

Exits non-zero on any divergence, and prints the first few. Requires Node with TypeScript
stripping (Node 23+), because it imports `web/src/basket.ts` itself — a re-implementation here
would test the re-implementation.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CHECKER = """
import { readFileSync } from "node:fs";
const { normalise, equalWeights } = await import(process.argv[3]);
const data = JSON.parse(readFileSync(process.argv[2], "utf8"));
const bad = [];
// `order` comes from the case, and is NOT rebuilt here. Deriving it from the weights array
// was the whole problem: every generated order then matched object insertion order, so the
// sweep passed even when `normalise` ignored `order` entirely — verified by mutation.
for (const { weights: obj, order, expected } of data.normalise) {
  const frozenWeights = JSON.stringify(obj);
  const frozenOrder = JSON.stringify(order);
  const got = normalise(obj, order);
  if (got.length !== expected.length || got.some((v, i) => v !== expected[i])) {
    bad.push({ weights: obj, order, python: expected, typescript: got });
  } else if (JSON.stringify(obj) !== frozenWeights || JSON.stringify(order) !== frozenOrder) {
    // Same answer, mutated inputs. The sidebar passes its own state straight in, so this
    // would corrupt the basket while every value assertion stayed green.
    bad.push({ weights: obj, order, mutated: true });
  }
}
for (const [n, want] of Object.entries(data.equal)) {
  const got = equalWeights(Number(n));
  if (got !== want) bad.push({ n: Number(n), python: want, typescript: got });
}
console.log(JSON.stringify({ total: data.normalise.length + Object.keys(data.equal).length,
                             bad: bad.length, examples: bad.slice(0, 5) }));
"""


def build_cases() -> dict:
    """A wide sample, chosen by shape rather than by what seemed interesting.

    NOT every shape a basket can reach — an earlier version of this line said that, which
    contradicted the module docstring two screens above it. The limits are listed there and
    they are real: sampled weightings above three holdings, and one decimal family rather than
    the arbitrary decimals a paste can produce.
    """
    from src.basket import equal_weights, normalise

    cases: list[dict] = []

    def add(weights: dict[str, float], order: list[str]) -> None:
        cases.append({"weights": weights, "order": order,
                      "expected": normalise(weights, order)})

    for a in range(101):  # integer pairs
        for b in range(101):
            if a + b:
                add({"A": float(a), "B": float(b)}, ["A", "B"])
    # Bigger baskets, up to the tool's actual maximum. The first version stopped at three,
    # which left the sizes a user is most likely to build entirely unswept.
    for n in range(4, 11):
        for offset in range(0, 40, 3):
            values = [float((i * 7 + offset) % 97 + 1) for i in range(n)]
            keys = [chr(65 + i) for i in range(n)]
            add(dict(zip(keys, values)), keys)
    for tenth in range(1001):  # one decimal place: nothing enforces integers
        x, y = tenth / 10.0, 100.0 - tenth / 10.0
        if x + y:
            add({"A": x, "B": y}, ["A", "B"])
    for a in range(1, 101, 2):  # three holdings
        for b in range(1, 101, 3):
            for c in range(1, 101, 7):
                add({"A": float(a), "B": float(b), "C": float(c)}, ["A", "B", "C"])
    # Every case again with `order` REVERSED against insertion order. Without these the sweep
    # passes when `normalise` ignores `order`; with them it does not. Mutation-verified.
    for case in list(cases):
        if len(case["order"]) > 1:
            add(case["weights"], list(reversed(case["order"])))
    return {"normalise": cases, "equal": {n: equal_weights(n) for n in range(51)}}


def main() -> int:
    data = build_cases()
    with tempfile.TemporaryDirectory() as tmp:
        cases_path = pathlib.Path(tmp) / "cases.json"
        script_path = pathlib.Path(tmp) / "check.mjs"
        cases_path.write_text(json.dumps(data), encoding="utf-8")
        script_path.write_text(CHECKER, encoding="utf-8")
        module = ROOT / "web" / "src" / "basket.ts"
        proc = subprocess.run(
            ["node", str(script_path), str(cases_path), str(module)],
            capture_output=True, text=True,
        )
    if proc.returncode:
        print(proc.stderr.strip() or "node failed", file=sys.stderr)
        return 2

    report = json.loads(proc.stdout)
    ok = report["total"] - report["bad"]
    print(f"{ok}/{report['total']} TypeScript results match Python exactly")
    if report["bad"]:
        print(f"\n{report['bad']} DIVERGENCES. First few:\n")
        for example in report["examples"]:
            print(f"  {example}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
