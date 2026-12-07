/**
 * Does the app actually load? Nothing mocked.
 *
 * **This file exists because 68 tests passed over an app that rendered a white screen.**
 * `react-plotly.js/factory` is CommonJS, Vite's dev interop returned the module namespace
 * instead of the function, and `createPlotlyComponent(Plotly)` threw at module load — killing
 * the whole render. The disclosure suite never saw it because it mocks that exact module, so
 * the one thing that was broken was the one thing under a stub.
 *
 * The lesson generalises past this bug: a mock is a claim that the real thing works. Every
 * other suite here may mock Plotly, but something has to import it for real, and that is what
 * this file is for. It asserts nothing clever — only that the modules load and render, which
 * is precisely the class of failure mocking hides.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { describe, expect, it, vi } from "vitest";

import type { Card } from "../api/client";

describe("the real modules load", () => {
  it("imports the block renderers without throwing", async () => {
    // The original failure was at MODULE LOAD, before any component rendered — so the import
    // itself is the assertion.
    const module = await import("../components/Blocks");
    expect(module.BlockView).toBeTypeOf("function");
  });

  it("builds a real Plotly component rather than a namespace object", async () => {
    const factory = (await import("react-plotly.js/factory")).default;
    const unwrapped =
      (factory as unknown as { default?: typeof factory }).default ?? factory;
    expect(unwrapped).toBeTypeOf("function");
  });

  it("renders a card containing a chart, with Plotly for real", async () => {
    const { CardView } = await import("../components/Card");
    const card: Card = {
      tool: "analyze_portfolio",
      title: "🧪 Portfolio (historical)",
      policy_version: null,
      disclosure: "89 months, not the full 10y requested",
      body: [
        {
          kind: "donut",
          title: "Allocation",
          labels: ["A", "B"],
          values: [
            { display: "50.00%", value: 0.5, reason: null },
            { display: "50.00%", value: 0.5, reason: null },
          ],
        },
      ],
      footnote: null,
      detail: null,
    };
    const { getByTestId } = render(<CardView card={card} />);
    // The disclosure must survive a real chart render, not only a stubbed one.
    expect(getByTestId("disclosure")).toHaveTextContent("89 months");
  });

  it("mints exactly one session under StrictMode", async () => {
    // Production does not double-invoke, but development does — and the smoke test rendered
    // App WITHOUT StrictMode, so it could not see the second session being created and
    // abandoned on every page load.
    const calls: string[] = [];
    globalThis.fetch = (async (url: string) => {
      calls.push(String(url));
      return new Response(JSON.stringify({ thread_id: "t".repeat(32) }), { status: 200 });
    }) as unknown as typeof fetch;
    const { default: App } = await import("../App");
    render(
      <StrictMode>
        <App />
      </StrictMode>,
    );
    await vi.waitFor(() => expect(calls.length).toBeGreaterThan(0));
    expect(calls.filter((u) => u.includes("/api/session"))).toHaveLength(1);
  });

  it("recovers from a startup failure once the API comes back", async () => {
    // This test used to assert only that an ALERT APPEARED, and passed while the app was
    // permanently unusable: with the first mint failed there is no thread, so New chat and the
    // composer are both disabled and nothing on screen can start one. A user who opened the
    // page a second too early had to reload it. "Shows a message" was never the requirement —
    // surviving the failure is.
    let up = false;
    globalThis.fetch = (async (url: string) => {
      const u = String(url);
      if (!up) throw new Error("API is down");
      if (u.includes("/api/funds")) return new Response("[]", { status: 200 });
      if (u.includes("/api/profile")) return new Response(JSON.stringify({ profile_set: false }), { status: 200 });
      return new Response(JSON.stringify({ thread_id: "t1" }), { status: 200 });
    }) as unknown as typeof fetch;

    const { default: App } = await import("../App");
    const { container, findByRole } = render(<App />);
    expect(container.querySelector("h1")).toHaveTextContent("Portfolio Balancer");
    expect(await findByRole("alert")).toHaveTextContent("Could not reach the assistant");

    // Nothing else on screen can mint, so the alert has to carry the way out.
    const retry = screen.getByRole("button", { name: /Retry/ });
    expect(retry).not.toBeDisabled();

    up = true;
    fireEvent.click(retry);

    await waitFor(() => expect(screen.getByLabelText("Message")).not.toBeDisabled());
    // …and the stale error is retracted rather than left contradicting a working app (BUG-32).
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
