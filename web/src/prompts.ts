/**
 * The prompts the sidebar buttons compose — the TypeScript half of `src/ui_prompts.py`.
 *
 * A button is a fully-specified request, but the only path from a click to a tool runs
 * through the model, so the WORDING is the interface. Two frontends composing "the same"
 * prompt in slightly different words ask two different questions and get two different
 * behaviours, with nothing on either screen to say so.
 *
 * `tests/fixtures/basket.json` carries Python's exact output and `prompts.test.ts` asserts
 * these reproduce it. The `analyze` phrasing in particular is load-bearing: BUGS.md records
 * that clicking it once made the agent analyse two allocations, and the defensive sentence is
 * what stopped that.
 */

/** Python renders a list of strings as `['A', 'B']`. Matched exactly, single quotes included. */
function pyList(items: string[]): string {
  return `[${items.map((t) => `'${t}'`).join(", ")}]`;
}

/** Python renders floats without a trailing `.0` only when they are not integral. */
function pyFloat(n: number): string {
  return Number.isInteger(n) ? `${n}.0` : String(n);
}

export function lookUpMetrics(ticker: string, period: string): string {
  return `Show the historical metrics for ${ticker} over ${period}.`;
}

export function compare(tickers: string[], period: string): string {
  return `Compare these funds over ${period}: ${tickers.join(", ")}.`;
}

export function analyze(tickers: string[], weights: number[], period: string): string {
  return (
    `Analyze exactly this one portfolio over ${period} — pass these exact ` +
    `tickers and weights to the tool unchanged (do not round, re-balance, or ` +
    `analyze other allocations): tickers=${pyList(tickers)}, ` +
    `weights=[${weights.map(pyFloat).join(", ")}].`
  );
}
