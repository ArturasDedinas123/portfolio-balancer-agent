/**
 * The disclosure guarantee, on the TypeScript side.
 *
 * These render **the same golden files the Python tests assert against** — built by
 * `scripts/harvest_view_fixtures.py` from real recorded turns, not hand-written here. A
 * TypeScript view-builder would recreate the drift this port exists to remove; there is one
 * builder, in Python, and both frontends render its output.
 *
 * **The assertion is per card, not per turn.** An earlier design compared totals — rendered
 * disclosure nodes against non-null `disclosure` fields — which balances when card A's is
 * rendered twice and card B's is omitted. That is this project's own conjunction defect,
 * recorded in the docstring of the AST test it replaced, reproduced in the test written to
 * replace it. Each card's own subtree must contain its own disclosure, exactly once.
 */
import { render, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { TurnView } from "../api/client";
import { CardView } from "../components/Card";
import { TurnViewBlocks } from "../components/TurnView";

// Plotly does not run under jsdom and is not what these tests are about. Stubbed so the
// surrounding card — the disclosure, the tables, the footnote — is what is exercised.
vi.mock("react-plotly.js/factory", () => ({
  default: () => () => <div data-testid="chart" />,
}));

const goldens: Record<string, TurnView> = import.meta.glob(
  "../../../tests/fixtures/views/*.json",
  { eager: true, import: "default" },
);

const cases: ReadonlyArray<readonly [string, TurnView]> = Object.entries(goldens).map(
  ([path, view]) => [path.split("/").pop() ?? path, view] as const,
);

describe("the golden corpus is worth testing", () => {
  it("exists and is shared with the Python suite", () => {
    expect(cases.length).toBeGreaterThanOrEqual(5);
  });

  it("contains cards that actually carry disclosures", () => {
    // Without this, every per-card assertion below would pass vacuously on a corpus of cards
    // that disclose nothing.
    const disclosing = cases.flatMap(([, v]) => v.cards).filter((c) => c.disclosure);
    expect(disclosing.length).toBeGreaterThanOrEqual(3);
  });
});

describe.each(cases)("%s", (_name, view) => {
  it("renders each card's own disclosure inside that card, exactly once", () => {
    const { getAllByTestId } = render(<TurnViewBlocks view={view} answer="answer" />);
    const rendered = getAllByTestId(/^card-/);
    expect(rendered).toHaveLength(view.cards.length);

    view.cards.forEach((card, i) => {
      const subtree = within(rendered[i]!);
      const found = subtree.queryAllByTestId("disclosure");
      if (card.disclosure === null) {
        expect(found).toHaveLength(0);
        return;
      }
      expect(found).toHaveLength(1);
      expect(found[0]).toHaveTextContent(card.disclosure);
    });
  });

  it("renders every card the view declares", () => {
    const { getAllByTestId } = render(<TurnViewBlocks view={view} answer="answer" />);
    expect(getAllByTestId(/^card-/).map((el) => el.dataset.tool)).toEqual(
      view.cards.map((c) => c.tool),
    );
  });

  it("renders markdown rather than printing it", () => {
    // The server writes `**Equity candidates:**` into captions because Streamlit's
    // `st.caption` renders markdown. React printed the asterisks literally, and a manual
    // pass caught it while 72 tests did not — nothing asserted the two frontends display the
    // same STRING, only that the same data reached them.
    const { container } = render(<TurnViewBlocks view={view} answer="answer" />);
    const text = container.textContent ?? "";
    expect(text).not.toContain("**");
  });

  it("emphasises what the server marked for emphasis", () => {
    const { container } = render(<TurnViewBlocks view={view} answer="answer" />);
    const marked = view.cards
      .flatMap((c) => c.body)
      .filter((b) => b.kind === "caption" && b.text.includes("**")).length;
    if (marked > 0) {
      expect(container.querySelectorAll(".block-caption strong").length).toBeGreaterThan(0);
    }
  });

  it("never drops a number without saying why", () => {
    // `display` is computed once in Python so the two frontends cannot format differently;
    // `reason` is the part a glyph cannot carry. A cell showing "n/a" with no reason is a
    // number that vanished unexplained.
    const { container } = render(<TurnViewBlocks view={view} answer="answer" />);
    container.querySelectorAll("td span").forEach((cell) => {
      if (cell.textContent === "n/a") {
        expect(cell.getAttribute("data-reason")).toBeTruthy();
      }
    });
  });
});

describe("a card cannot be rendered without confronting its disclosure", () => {
  it("shows it when present", () => {
    const card = cases.flatMap(([, v]) => v.cards).find((c) => c.disclosure)!;
    const { getByTestId } = render(<CardView card={card} />);
    expect(getByTestId("disclosure")).toHaveTextContent(card.disclosure!);
  });

  it("shows nothing when there is nothing to disclose", () => {
    const card = cases.flatMap(([, v]) => v.cards).find((c) => !c.disclosure)!;
    const { queryByTestId } = render(<CardView card={card} />);
    expect(queryByTestId("disclosure")).toBeNull();
  });
});
