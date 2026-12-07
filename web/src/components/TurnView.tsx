/**
 * A whole assistant turn, in the order the server declares.
 *
 * Order is contract, not styling. The ungrounded-ticker alert comes first because a reader
 * about to see an invented fund needs to know before they read anything else — the server
 * puts it first in `alerts` for that reason, and this renders `alerts` before `cards` for the
 * same one.
 */
import type { TurnView } from "../api/client";
import { CardView } from "./Card";
import { Markdown } from "./Markdown";

export function TurnViewBlocks({ view, answer }: { view: TurnView; answer: string }) {
  return (
    <div className="turn">
      {/* A <div>, not a <p>: `Markdown` returns a block element, and a <div> inside a <p>
          is invalid HTML the browser silently restructures. Vitest reported it as a warning
          and stayed green — a warning nobody reads is not a test. */}
      {view.alerts.map((alert, i) => (
        <div key={i} className={`alert alert-${alert.severity}`} role="alert">
          <Markdown text={alert.text} />
        </div>
      ))}

      <div className="answer">
        <Markdown text={answer} />
      </div>

      {view.cards.map((card, i) => (
        <CardView key={i} card={card} />
      ))}

      {view.cost && <p className="turn-cost">{view.cost}</p>}

      {view.sources.length > 0 && (
        <details className="sources">
          <summary>📚 Sources ({view.sources.length})</summary>
          {view.sources.map((source, i) => (
            <div key={i} className="source">
              <strong>
                {i + 1}. {source.source}
              </strong>
              <p>{source.snippet}…</p>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
