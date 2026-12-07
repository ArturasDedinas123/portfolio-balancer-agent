/**
 * Sidebar behaviour: the nine affordances `README.md:65` claims, on the React side.
 *
 * The prompts these buttons compose are asserted against Python's own strings in
 * `prompts.test.ts`; this file checks the *behaviour* around them — filtering, basket
 * arithmetic, the guards, and reading the profile from the agent rather than mirroring it.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { Sidebar } from "../components/Sidebar";
import { clearProfile } from "../api/client";

// The App wraps this in its exclusion claim; these tests exercise the Sidebar, so they pass
// the plain client call. The exclusion itself is tested against the real App.
const clearVia = (tid: string) => clearProfile(tid);
// A REAL view, from the same Python-generated goldens the rendering tests consume. The first
// version of these mocks invented `{ blocks: [] }`, which is not the TurnView shape at all:
// rendering threw, the catch turned it into an error turn, and the test that only asserted
// text was ABSENT passed anyway. A mock describing a shape the server never sends is a false
// green generator, so it is imported rather than written.
import goldenView from "../../../tests/fixtures/views/00_alloc_permitted.json";

const VIEW = goldenView;

const FUNDS = [
  { ticker: "VWCE.DE", name: "Vanguard All-World", asset_class: "Equity", region: "Global", size: 20000, ter: "0.22%" },
  { ticker: "IWDA.AS", name: "iShares World", asset_class: "Equity", region: "Developed World", size: 90000, ter: "0.20%" },
  { ticker: "AGGU.L", name: "Global Aggregate", asset_class: "Bond", region: "Global", size: 5000, ter: "0.10%" },
];

function mockApi(profile: object = { profile_set: false }) {
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const u = String(url);
    if (u.includes("/api/funds")) return new Response(JSON.stringify(FUNDS), { status: 200 });
    if (u.includes("/clear")) return new Response(JSON.stringify({ profile_set: false }), { status: 200 });
    if (u.includes("/api/profile")) return new Response(JSON.stringify(profile), { status: 200 });
    void init;
    return new Response("{}", { status: 200 });
  }) as unknown as typeof fetch;
}

function mount(props: Partial<React.ComponentProps<typeof Sidebar>> = {}) {
  const onSend = vi.fn();
  const onNewChat = vi.fn();
  const utils = render(
    <Sidebar threadId="t" busy={false} onSend={onSend} onNewChat={onNewChat}
             profileVersion={0} onClearProfile={clearVia} {...props} />,
  );
  return { onSend, onNewChat, ...utils };
}

beforeEach(() => mockApi());

describe("profile panel", () => {
  it("invites the user to set one when none is stored", async () => {
    mount();
    expect(await screen.findByText(/Not set yet/)).toBeInTheDocument();
  });

  it("shows the profile the AGENT holds, not a local copy", async () => {
    mockApi({ profile_set: true, horizon_years: 22, risk_band: "growth", horizon_band: "21y+" });
    mount();
    // Two representations updated in step is what two earlier defects came from.
    expect(await screen.findByText(/22-year/)).toBeInTheDocument();
    expect(screen.getByText(/21y\+/)).toBeInTheDocument();
  });

  it("says what Clear actually does", async () => {
    mockApi({ profile_set: true, horizon_years: 22, risk_band: "growth", horizon_band: "21y+" });
    mount();
    await screen.findByText(/22-year/);
    // The button stops the profile being USED; it does not erase the transcript.
    expect(screen.getByText(/Your earlier messages still mention it/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Clear profile/ }));
    await waitFor(() => expect(screen.getByText(/Not set yet/)).toBeInTheDocument());
  });

  it("does not claim a profile is unset when the read merely FAILED", async () => {
    // These are different facts. Reporting "Not set yet" for a failed read invites the user
    // to restate a horizon and risk band the agent may already hold.
    globalThis.fetch = (async (url: string) => {
      if (String(url).includes("/api/profile")) throw new Error("network down");
      return new Response(JSON.stringify(FUNDS), { status: 200 });
    }) as unknown as typeof fetch;
    mount();
    expect(await screen.findByText(/may still be set/)).toBeInTheDocument();
    expect(screen.queryByText(/Not set yet/)).not.toBeInTheDocument();
  });

  it("ignores a slow read for the thread the user has already left", async () => {
    // The race: New chat plus a finished turn can leave two reads in flight. If the OLD
    // thread's response lands last, the previous conversation's profile is displayed as the
    // new one's — a wrong horizon and risk band, presented with no indication it is stale.
    const release: Record<string, (v: Response) => void> = {};
    globalThis.fetch = ((url: string) => {
      const u = String(url);
      if (u.includes("/api/funds")) return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
      const tid = u.split("/").pop()!;
      return new Promise<Response>((resolve) => { release[tid] = resolve; });
    }) as unknown as typeof fetch;

    const { rerender } = mount({ threadId: "old" });
    await waitFor(() => expect(release.old).toBeDefined());
    rerender(<Sidebar threadId="new" busy={false} onSend={vi.fn()} onNewChat={vi.fn()} profileVersion={0} onClearProfile={clearVia} />);
    await waitFor(() => expect(release.new).toBeDefined());

    // The abandoned thread answers LAST, and with a profile the new thread does not have.
    release.new(new Response(JSON.stringify({ profile_set: false }), { status: 200 }));
    release.old(new Response(JSON.stringify(
      { profile_set: true, horizon_years: 3, risk_band: "conservative", horizon_band: "0-5y" },
    ), { status: 200 }));

    await waitFor(() => expect(screen.getByText(/Not set yet/)).toBeInTheDocument());
    expect(screen.queryByText(/3-year/)).not.toBeInTheDocument();
  });

  it("does not let a profile refresh discard a clear that is still writing", async () => {
    // Reachable without any thread change: click Clear, submit a message, the API returns 409
    // because the clear owns the writer claim, and `send`'s `finally` bumps `profileVersion`.
    // The refresh then read the still-old profile and the clear's own response was thrown away
    // as obsolete — so the panel showed a profile the server had already cleared.
    //
    // A read and a write are not symmetric. Only a thread change may invalidate both.
    const OLD = { profile_set: true, horizon_years: 22, risk_band: "growth", horizon_band: "21y+" };
    let finishClear: (r: Response) => void = () => {};
    globalThis.fetch = ((url: string) => {
      const u = String(url);
      if (u.includes("/api/funds")) return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
      if (u.includes("/clear")) return new Promise<Response>((resolve) => { finishClear = resolve; });
      return Promise.resolve(new Response(JSON.stringify(OLD), { status: 200 }));  // the stale read
    }) as unknown as typeof fetch;

    const props = { busy: false, onSend: vi.fn(), onNewChat: vi.fn(), onClearProfile: clearVia };
    const { rerender } = render(<Sidebar threadId="t" profileVersion={0} {...props} />);
    await screen.findByText(/22-year/);
    fireEvent.click(screen.getByRole("button", { name: /Clear profile/ }));

    // The turn is refused, and its `finally` bumps profileVersion anyway. Same thread.
    rerender(<Sidebar threadId="t" profileVersion={1} {...props} />);
    await act(async () => { await Promise.resolve(); });

    // While the write is still in flight the panel must not FLASH the old profile back. The
    // read landing here is older than the clear whatever it says, and showing a profile the
    // user has just asked to remove — however briefly — is the screen disagreeing with the
    // agent, which is the class this gate exists to exclude.
    expect(screen.queryByText(/22-year/)).not.toBeInTheDocument();

    // The clear now succeeds. It is newer than that read and must be what the user sees.
    await act(async () => {
      finishClear(new Response(JSON.stringify({ profile_set: false }), { status: 200 }));
      await Promise.resolve();
    });

    await waitFor(() => expect(screen.getByText(/Not set yet/)).toBeInTheDocument());
    expect(screen.queryByText(/22-year/)).not.toBeInTheDocument();
  });

  it("does not let a refresh that started before a clear land on top of it", async () => {
    // The ordering the test above does NOT cover, and the reason `clearsPending` exists
    // separately from the epoch. There, the clear resolved last and won by arriving last.
    // Here the read is issued first, the clear completes, and the read lands afterwards
    // carrying a profile that was already stale when it was requested. Arrival order is not
    // freshness order, so "last write wins" is the wrong rule.
    const OLD = { profile_set: true, horizon_years: 22, risk_band: "growth", horizon_band: "21y+" };
    let finishClear: (r: Response) => void = () => {};
    let finishRead: (r: Response) => void = () => {};
    let reads = 0;
    globalThis.fetch = ((url: string) => {
      const u = String(url);
      if (u.includes("/api/funds")) return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
      if (u.includes("/clear")) return new Promise<Response>((resolve) => { finishClear = resolve; });
      reads += 1;
      if (reads === 1) return Promise.resolve(new Response(JSON.stringify(OLD), { status: 200 }));
      return new Promise<Response>((resolve) => { finishRead = resolve; });
    }) as unknown as typeof fetch;

    const props = { busy: false, onSend: vi.fn(), onNewChat: vi.fn(), onClearProfile: clearVia };
    const { rerender } = render(<Sidebar threadId="t" profileVersion={0} {...props} />);
    await screen.findByText(/22-year/);

    fireEvent.click(screen.getByRole("button", { name: /Clear profile/ }));
    rerender(<Sidebar threadId="t" profileVersion={1} {...props} />);  // the refresh is issued
    await waitFor(() => expect(reads).toBe(2));

    // The write completes FIRST this time.
    await act(async () => {
      finishClear(new Response(JSON.stringify({ profile_set: false }), { status: 200 }));
      await Promise.resolve();
    });
    await waitFor(() => expect(screen.getByText(/Not set yet/)).toBeInTheDocument());

    // …and the older read lands after it. It must not resurrect the cleared profile.
    await act(async () => {
      finishRead(new Response(JSON.stringify(OLD), { status: 200 }));
      await Promise.resolve();
    });
    expect(screen.getByText(/Not set yet/)).toBeInTheDocument();
    expect(screen.queryByText(/22-year/)).not.toBeInTheDocument();
  });

  it("ignores an older read that lands after a newer one", async () => {
    // Two ordinary refreshes on the same thread, no clear involved. Turn 1 changes the
    // profile and refresh A starts; turn 2 changes it again and refresh B lands; refresh A
    // arrives last. Without an ordering identity for reads, both satisfy every other check and
    // the panel reverts to the OLDER profile while the agent holds the newer one. Nothing in
    // the UI makes a user wait for a refresh before sending again.
    const A = { profile_set: true, horizon_years: 5, risk_band: "conservative", horizon_band: "0-5y" };
    const B = { profile_set: true, horizon_years: 30, risk_band: "growth", horizon_band: "21y+" };
    const pending: ((r: Response) => void)[] = [];
    let reads = 0;
    globalThis.fetch = ((url: string) => {
      if (String(url).includes("/api/funds")) {
        return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
      }
      reads += 1;
      if (reads === 1) return Promise.resolve(new Response(JSON.stringify(A), { status: 200 }));
      return new Promise<Response>((resolve) => { pending.push(resolve); });
    }) as unknown as typeof fetch;

    const props = { busy: false, onSend: vi.fn(), onNewChat: vi.fn(), onClearProfile: clearVia };
    const { rerender } = render(<Sidebar threadId="t" profileVersion={0} {...props} />);
    await screen.findByText(/5-year/);

    rerender(<Sidebar threadId="t" profileVersion={1} {...props} />);   // refresh A
    await waitFor(() => expect(pending).toHaveLength(1));
    rerender(<Sidebar threadId="t" profileVersion={2} {...props} />);   // refresh B
    await waitFor(() => expect(pending).toHaveLength(2));

    await act(async () => { pending[1](new Response(JSON.stringify(B), { status: 200 })); await Promise.resolve(); });
    await waitFor(() => expect(screen.getByText(/30-year/)).toBeInTheDocument());

    // A lands last, carrying what the profile used to be.
    await act(async () => { pending[0](new Response(JSON.stringify(A), { status: 200 })); await Promise.resolve(); });
    expect(screen.getByText(/30-year/)).toBeInTheDocument();
    expect(screen.queryByText(/5-year/)).not.toBeInTheDocument();
  });

  it("ignores an older read that FAILS after a newer one succeeded", async () => {
    // The rejection half of the ordering. The test above only covers an older *success*, so
    // deleting the identity check from `.catch()` alone would leave it green — the guard is on
    // both paths and only one was proven. A superseded read that errors must not repaint a
    // panel that already holds newer, good data as "unavailable".
    const B = { profile_set: true, horizon_years: 30, risk_band: "growth", horizon_band: "21y+" };
    const pending: { resolve: (r: Response) => void; reject: (e: Error) => void }[] = [];
    let reads = 0;
    globalThis.fetch = ((url: string) => {
      if (String(url).includes("/api/funds")) {
        return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
      }
      reads += 1;
      if (reads === 1) return Promise.resolve(new Response(JSON.stringify(B), { status: 200 }));
      return new Promise<Response>((resolve, reject) => { pending.push({ resolve, reject }); });
    }) as unknown as typeof fetch;

    const props = { busy: false, onSend: vi.fn(), onNewChat: vi.fn(), onClearProfile: clearVia };
    const { rerender } = render(<Sidebar threadId="t" profileVersion={0} {...props} />);
    await screen.findByText(/30-year/);

    rerender(<Sidebar threadId="t" profileVersion={1} {...props} />);   // read A, will fail
    await waitFor(() => expect(pending).toHaveLength(1));
    rerender(<Sidebar threadId="t" profileVersion={2} {...props} />);   // read B, will succeed
    await waitFor(() => expect(pending).toHaveLength(2));

    await act(async () => { pending[1].resolve(new Response(JSON.stringify(B), { status: 200 })); await Promise.resolve(); });
    await waitFor(() => expect(screen.getByText(/30-year/)).toBeInTheDocument());

    await act(async () => { pending[0].reject(new Error("network down")); await Promise.resolve(); });
    expect(screen.getByText(/30-year/)).toBeInTheDocument();
    expect(screen.queryByText(/may still be set/)).not.toBeInTheDocument();
  });

  it("ignores a read ISSUED before a clear that then starts and finishes", async () => {
    // The genuinely opposite ordering, which the two tests above do not prove between them:
    // both start the clear first. Here the READ is issued first, a clear starts and completes
    // while it is outstanding, and the read lands last. A guard that only marked reads issued
    // *during* a clear as stale would satisfy the other two tests and fail this one — which is
    // why `clears.done` is compared against the version captured when the read was issued,
    // rather than only consulting the in-flight count.
    const OLD = { profile_set: true, horizon_years: 22, risk_band: "growth", horizon_band: "21y+" };
    let finishRead: (r: Response) => void = () => {};
    let reads = 0;
    globalThis.fetch = ((url: string) => {
      const u = String(url);
      if (u.includes("/api/funds")) return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
      if (u.includes("/clear")) return Promise.resolve(new Response(JSON.stringify({ profile_set: false }), { status: 200 }));
      reads += 1;
      if (reads === 1) return Promise.resolve(new Response(JSON.stringify(OLD), { status: 200 }));
      return new Promise<Response>((resolve) => { finishRead = resolve; });
    }) as unknown as typeof fetch;

    const props = { busy: false, onSend: vi.fn(), onNewChat: vi.fn(), onClearProfile: clearVia };
    const { rerender } = render(<Sidebar threadId="t" profileVersion={0} {...props} />);
    await screen.findByText(/22-year/);

    // 1. The read goes out and stays outstanding.
    rerender(<Sidebar threadId="t" profileVersion={1} {...props} />);
    await waitFor(() => expect(reads).toBe(2));

    // 2. A clear starts AND completes entirely inside that window.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Clear profile/ }));
      await Promise.resolve();
      await Promise.resolve();
    });
    await waitFor(() => expect(screen.getByText(/Not set yet/)).toBeInTheDocument());

    // 3. The read lands last, carrying a profile that was stale before it was even sent.
    await act(async () => {
      finishRead(new Response(JSON.stringify(OLD), { status: 200 }));
      await Promise.resolve();
    });
    expect(screen.getByText(/Not set yet/)).toBeInTheDocument();
    expect(screen.queryByText(/22-year/)).not.toBeInTheDocument();
  });

  it("does not report a failure when the clear was merely REFUSED", async () => {
    // The exclusion added for BUG-36 rejects with 409 when something else holds the claim —
    // reachable in the same tick, before React re-renders the disabled button. A refusal means
    // the clear never ran, so the profile is untouched and known; saying "couldn't read your
    // profile" there describes a state the panel is currently displaying correctly.
    const { ApiError } = await import("../api/client");
    const props = {
      busy: false, onSend: vi.fn(), onNewChat: vi.fn(),
      onClearProfile: () => Promise.reject(new ApiError(409, "busy")),
    };
    mockApi({ profile_set: true, horizon_years: 22, risk_band: "growth", horizon_band: "21y+" });
    render(<Sidebar threadId="t" profileVersion={0} {...props} />);
    await screen.findByText(/22-year/);

    fireEvent.click(screen.getByRole("button", { name: /Clear profile/ }));
    await waitFor(() => expect(screen.getByText(/22-year/)).toBeInTheDocument());
    expect(screen.queryByText(/may still be set/)).not.toBeInTheDocument();
  });

  it("ignores a CLEAR that completes after the user has changed thread", async () => {
    // The first version of the race fix gave identity to the GET and stopped there. A clear
    // in flight across a New chat then applied its outcome to the new thread: a late failure
    // painted the new thread "unavailable", and a late success would overwrite a profile the
    // new thread had since established. Reads were covered; operations were not.
    let failClear: (e: Error) => void = () => {};
    globalThis.fetch = ((url: string) => {
      const u = String(url);
      if (u.includes("/api/funds")) return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
      if (u.includes("/clear")) return new Promise<Response>((_, reject) => { failClear = reject; });
      return Promise.resolve(new Response(JSON.stringify(
        { profile_set: true, horizon_years: 22, risk_band: "growth", horizon_band: "21y+" },
      ), { status: 200 }));
    }) as unknown as typeof fetch;

    const props = { busy: false, onSend: vi.fn(), onNewChat: vi.fn(), profileVersion: 0, onClearProfile: clearVia };
    const { rerender } = render(<Sidebar threadId="old" {...props} />);
    await screen.findByText(/22-year/);
    fireEvent.click(screen.getByRole("button", { name: /Clear profile/ }));

    // The user moves on before the clear resolves; the new thread reads its own profile.
    rerender(<Sidebar threadId="new" {...props} />);
    await screen.findByText(/22-year/);

    await act(async () => { failClear(new Error("network down")); await Promise.resolve(); });

    // The abandoned clear must not repaint the new thread's panel.
    expect(screen.getByText(/22-year/)).toBeInTheDocument();
    expect(screen.queryByText(/may still be set/)).not.toBeInTheDocument();
  });
});

describe("catalog explorer", () => {
  it("filters region by asset class and lists funds biggest first", async () => {
    mount();
    await screen.findByText(/Fund \(3\)/);
    fireEvent.change(screen.getByLabelText(/Asset class/), { target: { value: "Bond" } });
    expect(screen.getByLabelText(/Fund \(1\)/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Asset class/), { target: { value: "Equity" } });
    const options = within(screen.getByLabelText(/Fund \(2\)/)).getAllByRole("option");
    // IWDA (90bn) before VWCE (20bn) — size is a liquidity proxy, same order as Streamlit.
    expect(options.map((o) => (o as HTMLOptionElement).value)).toEqual(["", "IWDA.AS", "VWCE.DE"]);
  });

  it("shows metadata for the chosen fund", async () => {
    mount();
    await screen.findByText(/Fund \(3\)/);
    fireEvent.change(screen.getByLabelText(/Fund \(3\)/), { target: { value: "IWDA.AS" } });
    const meta = screen.getByTestId("fund-meta");
    expect(meta).toHaveTextContent("Equity");
    expect(meta).toHaveTextContent("€90.0bn");
    expect(meta).toHaveTextContent("TER 0.20%");
  });

  it("sends a look-up using the selected period", async () => {
    const { onSend } = mount();
    await screen.findByText(/Fund \(3\)/);
    fireEvent.change(screen.getByLabelText(/Fund \(3\)/), { target: { value: "VWCE.DE" } });
    fireEvent.change(screen.getByLabelText(/Period/), { target: { value: "10y" } });
    fireEvent.click(screen.getByRole("button", { name: /Look up metrics/ }));
    expect(onSend).toHaveBeenCalledWith("Show the historical metrics for VWCE.DE over 10y.");
  });
});

describe("compare basket", () => {
  async function withTwo() {
    const api = mount();
    await screen.findByText(/Fund \(3\)/);
    for (const t of ["VWCE.DE", "AGGU.L"]) {
      fireEvent.change(screen.getByLabelText(/Fund \(3\)/), { target: { value: t } });
      fireEvent.click(screen.getByRole("button", { name: /Add to compare/ }));
    }
    return api;
  }

  it("splits evenly on add and re-splits on remove", async () => {
    await withTwo();
    expect((screen.getByLabelText("VWCE.DE weight %") as HTMLInputElement).value).toBe("50");
    fireEvent.click(screen.getByRole("button", { name: /Remove AGGU.L/ }));
    expect((screen.getByLabelText("VWCE.DE weight %") as HTMLInputElement).value).toBe("100");
  });

  it("refuses to act on fewer than two funds", async () => {
    mount();
    await screen.findByText(/Fund \(3\)/);
    expect(screen.getByRole("button", { name: "Compare" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Analyze portfolio/ })).toBeDisabled();
  });

  it("normalises hand-edited weights before analysing", async () => {
    const { onSend } = await withTwo();
    fireEvent.change(screen.getByLabelText("VWCE.DE weight %"), { target: { value: "70" } });
    fireEvent.change(screen.getByLabelText("AGGU.L weight %"), { target: { value: "30" } });
    fireEvent.click(screen.getByRole("button", { name: /Analyze portfolio/ }));
    expect(onSend).toHaveBeenCalledWith(expect.stringContaining("weights=[0.7, 0.3]"));
    expect(onSend).toHaveBeenCalledWith(expect.stringContaining("tickers=['VWCE.DE', 'AGGU.L']"));
  });

  it("does not add the same fund twice", async () => {
    await withTwo();
    fireEvent.change(screen.getByLabelText(/Fund \(3\)/), { target: { value: "VWCE.DE" } });
    fireEvent.click(screen.getByRole("button", { name: /Add to compare/ }));
    expect(screen.getAllByLabelText(/weight %/)).toHaveLength(2);
  });

  it("empties on Clear basket", async () => {
    await withTwo();
    fireEvent.click(screen.getByRole("button", { name: /Clear basket/ }));
    expect(screen.getByText(/Empty — pick a fund above/)).toBeInTheDocument();
  });

  it("disables actions while a turn is running", async () => {
    mockApi();
    const { rerender } = render(
      <Sidebar threadId="t" busy onSend={vi.fn()} onNewChat={vi.fn()} profileVersion={0} onClearProfile={clearVia} />,
    );
    await screen.findByText(/Fund \(3\)/);
    expect(screen.getByRole("button", { name: /Look up metrics/ })).toBeDisabled();
    void rerender;
  });
});

describe("weight inputs are enforced, not merely annotated", () => {
  async function basketOf(...tickers: string[]) {
    const api = mount();
    await screen.findByText(/Vanguard All-World/);
    for (const t of tickers) {
      fireEvent.change(screen.getByLabelText(/^Fund/), { target: { value: t } });
      fireEvent.click(screen.getByRole("button", { name: /Add to compare/ }));
    }
    return api;
  }

  it.each([
    ["-5", "0"],
    ["150", "100"],
    ["1e3", "100"],
    ["99.999", "99.999"],
  ])("clamps %s to %s however it arrives", async (incoming, want) => {
    // `min`/`max` are validity HINTS. These are `type="button"`, so no form validation runs,
    // and the raw value reached `normalise` and was sent as the portfolio to analyse.
    //
    // This drives a `change` event carrying the whole value, which is what a PASTE produces —
    // not what typing produces. Typing cannot reach a negative at all: the field is
    // controlled, a lone "-" makes the browser report `value` as "", and the re-render
    // overwrites it before a digit follows. So paste is the reachable route for the
    // out-of-range cases, and naming this test "a typed -5" described a path that does not
    // exist. The assertion was always right; the name was not.
    await basketOf("VWCE.DE", "IWDA.AS");
    const input = screen.getByLabelText(/VWCE.DE weight %/) as HTMLInputElement;
    fireEvent.change(input, { target: { value: incoming } });
    expect(input.value).toBe(want);
  });

  it("survives the field being emptied", async () => {
    // Backspacing to nothing gives `value === ""`, and `Number("")` is 0 — not NaN. Worth
    // pinning: the same expression on "abc" IS NaN, and a NaN weight reaches the prompt.
    await basketOf("VWCE.DE", "IWDA.AS");
    const input = screen.getByLabelText(/VWCE.DE weight %/) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "" } });
    expect(input.value).toBe("0");
  });

  it("never sends a weight outside [0, 1] to the agent", async () => {
    const { onSend } = await basketOf("VWCE.DE", "IWDA.AS");
    fireEvent.change(screen.getByLabelText(/VWCE.DE weight %/), { target: { value: "-5" } });
    fireEvent.change(screen.getByLabelText(/IWDA.AS weight %/), { target: { value: "150" } });
    fireEvent.click(screen.getByRole("button", { name: /Analyze portfolio/ }));
    const sent = onSend.mock.calls[0][0] as string;
    // Parse the weights the agent is actually told to use, rather than scanning the prose —
    // the sentence contains a hyphen ("re-balance") and an em dash, so a naive search for "-"
    // fails on correct output. Asserting on the payload is what the claim is about.
    const weights = sent.match(/weights=\[([^\]]*)\]/)![1].split(",").map(Number);
    expect(weights).toHaveLength(2);
    for (const w of weights) {
      expect(w).toBeGreaterThanOrEqual(0);
      expect(w).toBeLessThanOrEqual(1);
    }
  });
});

describe("new chat", () => {
  it("asks the app for a fresh thread", async () => {
    const { onNewChat } = mount();
    fireEvent.click(screen.getByRole("button", { name: /New chat/ }));
    expect(onNewChat).toHaveBeenCalled();
  });

  // The three tests below drive the REAL App. The one above asserts a mocked callback is
  // called, which is worth having and is not evidence about `App.newChat` — it never
  // exercised mint ordering, mint failure, or a submission racing the mint, and BUG-25 and
  // the race that replaced it both lived in code it does not touch.
  describe("App.newChat itself", () => {
    /** Mint on demand, so the window between click and thread can be held open. */
    function appWithControlledMint() {
      const mints: ((id: string) => void)[] = [];
      let chats = 0;
      let n = 0;
      globalThis.fetch = ((url: string, init?: RequestInit) => {
        const u = String(url);
        if (u.includes("/api/funds")) {
          return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
        }
        if (u.includes("/api/profile")) {
          return Promise.resolve(new Response(JSON.stringify({ profile_set: false }), { status: 200 }));
        }
        if (u.includes("/api/session")) {
          return new Promise<Response>((resolve) => {
            mints.push((id) => resolve(new Response(JSON.stringify({ thread_id: id }), { status: 200 })));
          });
        }
        if (u.includes("/api/chat")) {
          chats += 1;
          const body = `event: message\ndata: ${JSON.stringify({ type: "done", answer: "old-thread answer", view: VIEW })}\n\n`;
          void init;
          return Promise.resolve(new Response(body, {
            status: 200, headers: { "content-type": "text/event-stream" },
          }));
        }
        return Promise.resolve(new Response("{}", { status: 200 }));
      }) as unknown as typeof fetch;
      return { mints, next: () => `thread-${++n}`, chatCalls: () => chats };
    }

    it("cannot send into the window between asking for a thread and getting one", async () => {
      // The defect this replaces: New chat began minting without changing any state, so the
      // composer stayed live. A message sent during the mint ran on the OLD thread, the mint
      // then cleared the transcript and switched threads, and the old turn's answer landed in
      // the NEW thread's transcript — an answer from agent state no later message shares.
      const { mints, next, chatCalls } = appWithControlledMint();
      const { default: App } = await import("../App");
      render(<App />);
      await waitFor(() => expect(mints).toHaveLength(1));
      await act(async () => mints[0](next()));

      const input = await screen.findByLabelText("Message");
      // Type BEFORE clicking, so the submit below does not depend on the disabled input
      // accepting a change — otherwise this proves the field is disabled and nothing more.
      fireEvent.change(input, { target: { value: "sneak in" } });

      // Same tick: click New chat and submit without awaiting a re-render in between. This is
      // the case the ref exists for. Waiting for `disabled` to appear first — which the
      // earlier version of this test did — proves only that React eventually re-rendered, and
      // would pass with a `useState` guard that closes the window a frame too late.
      fireEvent.click(screen.getByRole("button", { name: /New chat/ }));
      fireEvent.submit(input.closest("form")!);

      expect(chatCalls()).toBe(0);
      await waitFor(() => expect(mints).toHaveLength(2));
      expect(chatCalls()).toBe(0);
      expect(screen.getByLabelText("Message")).toBeDisabled();

      await act(async () => mints[1](next()));
      await waitFor(() => expect(screen.getByLabelText("Message")).not.toBeDisabled());
      expect(chatCalls()).toBe(0);
      expect(screen.queryByText(/old-thread answer/)).not.toBeInTheDocument();
      expect(screen.queryByText(/sneak in/)).not.toBeInTheDocument();
    });

    it("does not let the mount mint overwrite a thread the user has since started", async () => {
      // The hole the New-chat fix left open. With a slow initial request: New chat starts a
      // SECOND mint, thread B activates and answers a question, and then the original mount
      // mint resolves and switches to thread A — leaving B's answer on screen above a
      // conversation the agent holds as A. Session ownership has to cover EVERY mint.
      const { mints } = appWithControlledMint();
      const { default: App } = await import("../App");
      render(<App />);
      await waitFor(() => expect(mints).toHaveLength(1));

      // While the mount mint is still outstanding, New chat must not be able to start another.
      expect(screen.getByRole("button", { name: /New chat/ })).toBeDisabled();
      fireEvent.click(screen.getByRole("button", { name: /New chat/ }));
      expect(mints).toHaveLength(1);

      await act(async () => mints[0]("thread-A"));
      await waitFor(() => expect(screen.getByLabelText("Message")).not.toBeDisabled());
      expect(screen.getByRole("button", { name: /New chat/ })).not.toBeDisabled();
    });

    it("cannot send while a profile clear is still writing", async () => {
      // The sequence no amount of client-side versioning could sort out: the server clears the
      // profile and releases its writer claim, but the response is delayed; the user sends a
      // new profile, which the API accepts because the server claim is already gone; and the
      // older clear response then lands and installs "not set" over a profile the agent now
      // holds. The ordering that mattered happened on the SERVER, so the client cannot
      // reconstruct it from arrival order — the fix is to make the interleaving unreachable.
      let finishClear: (r: Response) => void = () => {};
      let chats = 0;
      globalThis.fetch = ((url: string) => {
        const u = String(url);
        if (u.includes("/api/funds")) return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
        if (u.includes("/api/session")) return Promise.resolve(new Response(JSON.stringify({ thread_id: "t1" }), { status: 200 }));
        if (u.includes("/clear")) return new Promise<Response>((resolve) => { finishClear = resolve; });
        if (u.includes("/api/chat")) { chats += 1; return Promise.resolve(new Response("", { status: 200 })); }
        return Promise.resolve(new Response(JSON.stringify(
          { profile_set: true, horizon_years: 22, risk_band: "growth", horizon_band: "21y+" },
        ), { status: 200 }));
      }) as unknown as typeof fetch;

      const { default: App } = await import("../App");
      render(<App />);
      const input = await screen.findByLabelText("Message");
      await waitFor(() => expect(input).not.toBeDisabled());
      await screen.findByText(/22-year/);

      fireEvent.change(input, { target: { value: "I am 30 with a long horizon" } });
      fireEvent.click(screen.getByRole("button", { name: /Clear profile/ }));

      // The write is in flight: the composer must be shut, and a submit must not reach the API.
      await waitFor(() => expect(screen.getByLabelText("Message")).toBeDisabled());
      fireEvent.submit(input.closest("form")!);
      expect(chats).toBe(0);

      await act(async () => {
        finishClear(new Response(JSON.stringify({ profile_set: false }), { status: 200 }));
        await Promise.resolve();
      });
      await waitFor(() => expect(screen.getByLabelText("Message")).not.toBeDisabled());
      expect(chats).toBe(0);
    });

    it("keeps the conversation when the mint fails", async () => {
      // BUG-25: clearing before the mint returned left no thread and no transcript, with a
      // refresh unable to restore either.
      let fail: (e: Error) => void = () => {};
      let newThread = "t1";
      const sentTo: string[] = [];
      globalThis.fetch = ((url: string, init?: RequestInit) => {
        const u = String(url);
        if (u.includes("/api/funds")) return Promise.resolve(new Response(JSON.stringify(FUNDS), { status: 200 }));
        if (u.includes("/api/profile")) return Promise.resolve(new Response(JSON.stringify({ profile_set: false }), { status: 200 }));
        if (u.includes("/api/session")) {
          if (!started) { started = true; return Promise.resolve(new Response(JSON.stringify({ thread_id: newThread }), { status: 200 })); }
          return new Promise<Response>((_, reject) => { fail = reject; });
        }
        if (u.includes("/api/chat")) {
          sentTo.push(JSON.parse(String(init?.body ?? "{}")).thread_id);
          const body = `event: message\ndata: ${JSON.stringify({ type: "done", answer: "existing answer", view: VIEW })}\n\n`;
          return Promise.resolve(new Response(body, {
            status: 200, headers: { "content-type": "text/event-stream" },
          }));
        }
        return Promise.resolve(new Response("{}", { status: 200 }));
      }) as unknown as typeof fetch;
      let started = false;

      const { default: App } = await import("../App");
      render(<App />);
      const input = await screen.findByLabelText("Message");
      await waitFor(() => expect(input).not.toBeDisabled());

      // Seed a real conversation first. Without one this test asserts only that the input
      // re-enables, and would stay green if the transcript were cleared before the mint failed
      // — which is the entire defect BUG-25 was about.
      fireEvent.change(input, { target: { value: "keep me" } });
      fireEvent.submit(input.closest("form")!);
      expect(await screen.findByText(/existing answer/)).toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: /New chat/ }));
      await act(async () => { fail(new Error("down")); await Promise.resolve(); });

      // The conversation must still be there, and the claim released — or New chat has both
      // destroyed the transcript and bricked the app on one failed request.
      expect(screen.getByText(/keep me/)).toBeInTheDocument();
      expect(screen.getByText(/existing answer/)).toBeInTheDocument();
      await waitFor(() => expect(screen.getByLabelText("Message")).not.toBeDisabled());

      // **And the retry must finish the job the failed click started.** Stopping here was a
      // false green in conjunction with the startup-recovery test, which only ever exercises
      // Retry with no prior thread or transcript. Between them they proved preservation after
      // failure, and recovery from nothing — never recovery from a failed NEW CHAT, where a
      // bare retry adopts a fresh thread and leaves the old transcript on screen. Conversation
      // A displayed, the next message running on empty thread B.
      // The API is back and mints a DIFFERENT id. Returning "t1" again proved only that the
      // transcript was cleared — a fake retry that merely emptied the UI would have passed.
      // What has to hold is that the next message goes to the new conversation.
      newThread = "t2";
      started = false;
      fireEvent.click(screen.getByRole("button", { name: /^Retry/ }));
      await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
      expect(screen.queryByText(/keep me/)).not.toBeInTheDocument();
      expect(screen.queryByText(/existing answer/)).not.toBeInTheDocument();

      fireEvent.change(screen.getByLabelText("Message"), { target: { value: "after retry" } });
      fireEvent.submit(screen.getByLabelText("Message").closest("form")!);
      await waitFor(() => expect(sentTo).toContain("t2"));
      expect(sentTo[sentTo.length - 1]).toBe("t2");
    });
  });

  it("is not covered by the chat composer", async () => {
    // The composer was `position: fixed` with `left: 0; right: 0`, so it spanned the whole
    // window and sat on top of the sidebar's bottom strip. jsdom cannot detect overlap, but
    // the structural cause is testable: the composer must live INSIDE the chat column, so it
    // can only ever be as wide as that column.
    const { default: App } = await import("../App");
    mockApi();
    const { container } = render(<App />);
    const composer = container.querySelector(".composer");
    expect(composer).not.toBeNull();
    expect(composer!.closest(".app")).not.toBeNull();
    expect(composer!.closest(".sidebar")).toBeNull();
  });

  it("empties the basket when the thread changes", async () => {
    // Found in the browser: New chat cleared the transcript and minted a new thread while the
    // basket kept its holdings, so the next Analyze would have used a basket assembled for a
    // conversation the agent no longer had. Streamlit clears `compare` on New chat.
    mockApi();
    const props = { busy: false, onSend: vi.fn(), onNewChat: vi.fn(), profileVersion: 0, onClearProfile: clearVia };
    const { rerender } = render(<Sidebar threadId="thread-a" {...props} />);
    await screen.findByText(/Fund \(3\)/);
    fireEvent.change(screen.getByLabelText(/Fund \(3\)/), { target: { value: "VWCE.DE" } });
    fireEvent.click(screen.getByRole("button", { name: /Add to compare/ }));
    expect(screen.getByLabelText("VWCE.DE weight %")).toBeInTheDocument();

    rerender(<Sidebar threadId="thread-b" {...props} />);
    expect(screen.queryByLabelText("VWCE.DE weight %")).toBeNull();
    expect(screen.getByText(/Empty — pick a fund above/)).toBeInTheDocument();
  });

  it("keeps the period and filters across a new chat, as Streamlit does", async () => {
    mockApi();
    const props = { busy: false, onSend: vi.fn(), onNewChat: vi.fn(), profileVersion: 0, onClearProfile: clearVia };
    const { rerender } = render(<Sidebar threadId="thread-a" {...props} />);
    await screen.findByText(/Fund \(3\)/);
    // The name of this test says "and filters", so it has to check them. It previously
    // asserted the period alone — a test that passes while half the thing it names is broken,
    // which is the defect class this project has now hit often enough to look for by default.
    fireEvent.change(screen.getByLabelText(/Asset class/), { target: { value: "Equity" } });
    fireEvent.change(screen.getByLabelText(/Region/), { target: { value: "Global" } });
    fireEvent.change(screen.getByLabelText(/Fund \(/), { target: { value: "VWCE.DE" } });
    fireEvent.change(screen.getByLabelText(/Period/), { target: { value: "10y" } });

    rerender(<Sidebar threadId="thread-b" {...props} />);

    // Streamlit's widget state survives its rerun; only `compare` is reset.
    expect((screen.getByLabelText(/Period/) as HTMLSelectElement).value).toBe("10y");
    expect((screen.getByLabelText(/Asset class/) as HTMLSelectElement).value).toBe("Equity");
    expect((screen.getByLabelText(/Region/) as HTMLSelectElement).value).toBe("Global");
    expect((screen.getByLabelText(/Fund \(/) as HTMLSelectElement).value).toBe("VWCE.DE");
  });

  it("sits outside the scrolling region so it cannot fall below the fold", () => {
    // It was the last element INSIDE the scroller, so on any normal screen it was rendered,
    // clickable, covered by the test above — and invisible without scrolling the sidebar to
    // the bottom. jsdom has no layout, so "is it on screen" is not testable here; the DOM
    // POSITION is, and that is what actually regressed.
    const { container } = mount();
    const button = container.querySelector(".new-chat")!;
    expect(button).toBeInTheDocument();
    expect(button.closest(".sidebar-scroll")).toBeNull();
    expect(button.closest(".sidebar-footer")).not.toBeNull();
  });
});
