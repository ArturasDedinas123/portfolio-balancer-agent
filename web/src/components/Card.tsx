/**
 * One tool result, and the single place a disclosure is rendered.
 *
 * **`disclosure` is rendered here, by the shared component, not by the per-kind renderers.**
 * That is deliberate: no block renderer can forget it, because none of them is given the
 * chance. The Python side is stronger — a frozen dataclass raises if you construct a card
 * without deciding — and this is the closest structural equivalent available in a React tree.
 *
 * It is still weaker, and the weakness has a name: someone can delete the line below. What
 * stands in the way is `Card.disclosure.test.tsx`, which asserts per card, against the same
 * golden fixtures the Python tests use, that each card's own subtree contains its own
 * disclosure exactly once.
 */
import type { Card } from "../api/client";
import { BlockView } from "./Blocks";
import { MarkdownInline } from "./Markdown";

export function CardView({ card }: { card: Card }) {
  return (
    <section className="card" data-tool={card.tool} data-testid={`card-${card.tool}`}>
      <header className="card-header">
        <span className="card-title">{card.title}</span>
        {card.policy_version && (
          <span className="card-policy">
            policy <code>{card.policy_version}</code>
          </span>
        )}
      </header>

      {/* Beside the numbers it governs, above them, and never optional. */}
      {card.disclosure && (
        <p className="card-disclosure" role="note" data-testid="disclosure">
          ⏱️ {card.disclosure}
        </p>
      )}

      {card.body.map((block, i) => (
        <BlockView key={i} block={block} />
      ))}

      {/* The headline stays in plain sight; the reasoning goes one click away. A paragraph
          nobody finishes reading is not disclosure, however complete it is. */}
      {card.footnote && (
        <p className="card-footnote">
          <MarkdownInline text={card.footnote} />
        </p>
      )}

      {card.detail && (
        <details className="card-detail">
          <summary>{card.detail.title}</summary>
          <p>
            <MarkdownInline text={card.detail.text} />
          </p>
        </details>
      )}
    </section>
  );
}
