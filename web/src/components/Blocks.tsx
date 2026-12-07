/**
 * The four block kinds a card body can contain.
 *
 * The dispatch below ends in a `never` guard rather than a default case. That is the
 * TypeScript equivalent of the terminal `else` this project added to `app.py` after finding
 * that a missing branch rendered *nothing at all, silently* — and it is only a guarantee
 * because `tsc --noEmit` runs in `make test`. Vite and Vitest transpile types away without
 * checking them, so an unreachable-looking `never` would otherwise be unreachable-looking
 * documentation.
 */
import Plotly from "plotly.js-dist-min";
import plotlyFactory from "react-plotly.js/factory";

import type { Block, Cell } from "../api/client";
import { MarkdownInline } from "./Markdown";

/**
 * `react-plotly.js/factory` is CommonJS (`exports.default = fn`, `__esModule: true`), and
 * Vite's dev-time interop hands back the module namespace rather than unwrapping it — so the
 * bare default import was an object, and calling it threw at module load. The whole app
 * rendered a white screen.
 *
 * Unwrapping `.default` when present covers both shapes. This is a real interop wart, not a
 * style choice, which is why it is written out rather than hidden behind a cast.
 */
const createPlotlyComponent =
  (plotlyFactory as unknown as { default?: typeof plotlyFactory }).default ?? plotlyFactory;

const Plot = createPlotlyComponent(Plotly);

/** A number as the server formatted it, with its absence explained if it is absent. */
function CellText({ cell }: { cell: Cell }) {
  // `reason` exists because "n/a" and "—" are disclosures here: "—" means THAT fund failed
  // while the others did not. A client showing only the glyph cannot say which.
  return (
    <span title={cell.reason ?? undefined} data-reason={cell.reason ?? undefined}>
      {cell.display}
    </span>
  );
}

function TableBlock({ block }: { block: Extract<Block, { kind: "table" }> }) {
  return (
    <table className="block-table">
      <thead>
        <tr>
          {block.columns.map((column) => (
            <th key={column}>{column}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {block.rows.map((row, r) => (
          <tr key={r}>
            {row.map((cell, c) => (
              <td key={c}>
                <CellText cell={cell} />
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function DonutBlock({ block }: { block: Extract<Block, { kind: "donut" }> }) {
  // Only finite slices can be drawn, but the ones that cannot are NOT dropped silently —
  // they are listed underneath. Quietly showing a portfolio with fewer holdings than the one
  // that was analysed is the defect this whole layer exists to prevent.
  const drawable = block.labels
    .map((label, i) => ({ label, cell: block.values[i] }))
    .filter((slice) => typeof slice.cell?.value === "number");
  const omitted = block.labels.filter(
    (_, i) => typeof block.values[i]?.value !== "number",
  );

  return (
    <div className="block-chart">
      <Plot
        data={[
          {
            type: "pie",
            hole: 0.4,
            labels: drawable.map((s) => s.label),
            values: drawable.map((s) => s.cell!.value as number),
          },
        ]}
        layout={{ title: { text: block.title }, height: 300, margin: { t: 40, b: 0, l: 0, r: 0 } }}
        config={{ displayModeBar: false }}
        style={{ width: "100%" }}
      />
      {omitted.length > 0 && (
        <p className="chart-omission" role="note">
          Not shown: {omitted.join(", ")} — no usable weight. The metrics below still cover
          every holding.
        </p>
      )}
    </div>
  );
}

function MatrixBlock({ block }: { block: Extract<Block, { kind: "matrix" }> }) {
  // The colour domain travels WITH the data and is used verbatim. Choosing our own would let
  // 0.95 look like 0.62, and the heatmap exists precisely to show what the averaged scalar
  // destroys (BUGS.md LIMIT-2).
  const z = block.values.map((row) => row.map((cell) => cell.value as number | null));
  const text = block.values.map((row) => row.map((cell) => cell.display));

  return (
    <div className="block-chart">
      <Plot
        data={[
          {
            type: "heatmap",
            z,
            x: block.labels,
            y: block.labels,
            zmin: block.scale_min,
            zmax: block.scale_max,
            zmid: block.scale_mid,
            colorscale: block.diverging ? "RdBu" : "Blues",
            reversescale: block.diverging,
            text,
            texttemplate: block.cell_labels ? "%{text}" : undefined,
            showscale: false,
            // Cast through `unknown` because @types/plotly.js declares `text` as
            // `string | string[]`, while a heatmap takes one label PER CELL — a 2-D array,
            // which is Plotly's documented behaviour and what `texttemplate` reads. The
            // types are narrower than the library; the code is right.
          } as unknown as Partial<Plotly.PlotData>,
        ]}
        // Room for the ticker labels on both axes, and the first row drawn at the TOP: Plotly's
        // default puts row 0 at the bottom, which put the 1.00 self-correlations on the
        // anti-diagonal and, with no axis labels, made a correct matrix look wrong.
        layout={{
          title: { text: block.title },
          height: 300,
          margin: { t: 40, b: 60, l: 80, r: 0 },
          yaxis: { autorange: "reversed" },
        }}
        config={{ displayModeBar: false }}
        style={{ width: "100%" }}
      />
    </div>
  );
}

export function BlockView({ block }: { block: Block }) {
  switch (block.kind) {
    case "caption":
      // Captions carry markdown — the server writes `**Equity candidates:**` and
      // `**Drift:**` because Streamlit's `st.caption` renders it. Printing the raw text
      // showed literal asterisks on the page, which a manual pass caught and 72 tests did
      // not: nothing asserted that the two frontends display the same STRING, only that the
      // same data reached them. Rendered through the same `html: false` parser as everything
      // else, since this text is still model-adjacent.
      return (
        <p className="block-caption">
          <MarkdownInline text={block.text} />
        </p>
      );
    case "table":
      return <TableBlock block={block} />;
    case "donut":
      return <DonutBlock block={block} />;
    case "matrix":
      return <MatrixBlock block={block} />;
    default: {
      // Adding a block kind server-side without handling it here is a COMPILE error, not a
      // blank space on the page. `app.py` learned this the hard way.
      const unreachable: never = block;
      return (
        <p className="block-unknown" role="alert">
          Unrenderable block: {JSON.stringify(unreachable)}
        </p>
      );
    }
  }
}
