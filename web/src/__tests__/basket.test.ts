/**
 * The basket arithmetic must agree with Python, exactly.
 *
 * These assert against `tests/fixtures/basket.json`, which Python GENERATES from
 * `src/basket.py`. The two implementations are unavoidable — weight inputs update live — but
 * the answers are not allowed to differ, and a rounding divergence would otherwise make the
 * weights a user sees disagree with the weights actually analysed, silently.
 */
import { describe, expect, it } from "vitest";

import {
  WEIGHT_MAX, WEIGHT_MIN, WEIGHT_STEP, clampWeight, equalWeights, fundSizeDisplay, normalise,
  totalDisplay,
} from "../basket";
import { MAX_BASKET, PERIODS } from "../components/Sidebar";
import rawFixture from "../../../tests/fixtures/basket.json";

/** TypeScript infers a narrow literal union from a JSON import; the fixture is data. */
const fixture = rawFixture as unknown as {
  equal_weights: Record<string, number>;
  normalise: { weights: Record<string, number>; order: string[]; expected: number[] }[];
  periods: string[];
  total_display: Record<string, string>;
  fund_size_display: Record<string, string | null>;
  max_basket: number;
  weight_range: { min: number; max: number; step: number };
};

describe("equal split matches Python", () => {
  it.each(Object.entries(fixture.equal_weights))("n=%s → %s", (n, expected) => {
    expect(equalWeights(Number(n))).toBe(expected);
  });

  it("an empty basket does not divide by zero", () => {
    expect(equalWeights(0)).toBe(0);
    expect(Number.isFinite(equalWeights(0))).toBe(true);
  });
});

describe("normalisation matches Python", () => {
  it.each(fixture.normalise.map((c, i) => [i, c] as const))("case %i", (_i, c) => {
    expect(normalise(c.weights, c.order)).toEqual(c.expected);
  });

  it("an all-zero basket yields zeros rather than NaN", () => {
    expect(normalise({ A: 0, B: 0 }, ["A", "B"])).toEqual([0, 0]);
  });

  it("preserves the requested order, not insertion order", () => {
    expect(normalise({ A: 70, B: 30 }, ["B", "A"])).toEqual([0.3, 0.7]);
  });

  it("reproduces the display/analysis gap rather than silently fixing it", () => {
    // 3 holdings display 33.3% each and analyse at 33.33%. That gap is Streamlit's current
    // behaviour, documented in src/basket.py — the port must not quietly close it, because
    // parity means both frontends showing the same thing.
    const each = equalWeights(3);
    expect(each).toBe(33.3);
    expect(normalise({ A: each, B: each, C: each }, ["A", "B", "C"])[0]).toBe(0.3333);
  });
});

describe("clampWeight", () => {
  // `min`/`max`/`step` on a number input are validity hints, not enforcement. Codex confirmed
  // -5, 150 and off-step values all stayed in the input and reached the send path, while
  // Streamlit's `number_input` clamps for real — so the two frontends accepted different
  // baskets from the same typing.
  it.each([
    [-5, 0],
    [150, 100],
    [0, 0],
    [100, 100],
    [37.5, 37.5],
  ])("clamps %p to %p", (raw, want) => {
    expect(clampWeight(raw)).toBe(want);
  });

  it("treats a blank or unparseable input as zero rather than NaN", () => {
    // `Number("")` is 0, but `Number("abc")` is NaN, and a NaN weight propagates through
    // `normalise` into the prompt as `null`.
    expect(clampWeight(Number("abc"))).toBe(0);
    expect(clampWeight(Number(""))).toBe(0);
  });

  it("never lets a clamped basket normalise outside [0, 1]", () => {
    const weights = { A: clampWeight(-5), B: clampWeight(150), C: clampWeight(50) };
    for (const w of normalise(weights, ["A", "B", "C"])) {
      expect(w).toBeGreaterThanOrEqual(0);
      expect(w).toBeLessThanOrEqual(1);
    }
  });
});

describe("the constants this sidebar hardcodes still match Python", () => {
  it("offers only periods the tools accept", () => {
    // A period the tool rejects would reach the user as a tool error, from a dropdown.
    for (const p of PERIODS) expect(fixture.periods).toContain(p);
  });

  it("warns at the same basket size the tool enforces", () => {
    expect(MAX_BASKET).toBe(fixture.max_basket);
  });

  it("clamps to the same range Streamlit does", () => {
    // The bounds were written twice and enforced differently — Streamlit's `number_input`
    // clamps, an HTML `min`/`max` does not. `src/basket.py` owns them now, and this fails if
    // the two ever drift again.
    expect({ min: WEIGHT_MIN, max: WEIGHT_MAX, step: WEIGHT_STEP }).toEqual(fixture.weight_range);
  });
});

describe("the basket total caption matches Python", () => {
  // Presentation, not arithmetic — which is why it was missed. `toFixed(0)` rounds half away
  // from zero and Python's `round` is half-even, so a reachable 12.5% total read 13% here and
  // 12% in Streamlit from an identical basket.
  it.each(Object.entries(fixture.total_display))("total %s → %s", (total, want) => {
    expect(totalDisplay(Number(total))).toBe(want);
  });
});

describe("fund size formatting matches Python", () => {
  // Latent rather than current: no catalog fund reaches a tie today, but 1250m would read
  // €1.3bn here and €1.2bn in Streamlit, and the catalog is regenerated from real data.
  it.each(Object.entries(fixture.fund_size_display))("size %s → %s", (size, want) => {
    const input = size === "None" ? null : Number(size);
    expect(fundSizeDisplay(input)).toBe(want);
  });
});
