/**
 * The chat surface.
 *
 * Two behaviours here are the point of the port, not incidental:
 *
 * 1. **A question submitted while one is running cannot discard it.** Streamlit re-runs its
 *    script on new input, which silently abandoned the in-flight turn and showed nothing
 *    where the answer belonged (`BUGS.md` LIMIT-5). Here the input is disabled while a turn
 *    streams, and the server refuses a second turn on the same thread with 409 regardless —
 *    so the guarantee does not depend on this component behaving.
 *
 * 2. **The stream must end in a terminal event.** The server guarantees exactly one `done`
 *    or `error` last. If iteration ends without one, that is a dropped connection, and the
 *    UI says so rather than leaving a turn that looks like it is still thinking forever.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, clearProfile, createSession, streamTurn } from "./api/client";
import type { ProfileResponse, TurnView } from "./api/client";
import { Markdown } from "./components/Markdown";
import { Sidebar } from "./components/Sidebar";
import { TurnViewBlocks } from "./components/TurnView";

type Turn =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string; view: TurnView }
  | { role: "error"; text: string; retryable: boolean };

export default function App() {
  const [threadId, setThreadId] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [steps, setSteps] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  // A session mint is in flight. Rendered like `busy`, tracked separately so the status line
  // can say which one is happening.
  const [minting, setMinting] = useState(false);
  /** A profile write is in flight. Renders as busy, so nothing can be sent past it. */
  const [clearing, setClearing] = useState(false);
  /**
   * Sending and minting are MUTUALLY EXCLUSIVE, and this is the thing enforcing it.
   *
   * The window is real and was reachable: New chat used to begin minting without changing any
   * state, so the composer stayed live. Submit during the mint and the turn started on the
   * OLD thread; the mint then resolved, cleared the transcript and switched threads; and the
   * old turn's answer was appended to the new thread's transcript. The screen then held an
   * answer produced from agent state that no later message would share — exactly the
   * screen/agent disagreement this gate exists to exclude.
   *
   * A ref, not state: two handlers can run in the same tick before React re-renders, and a
   * state flag read from a stale closure would let both through. `sessionRequested` above is
   * a ref for the same reason.
   */
  const inFlight = useRef(false);
  const [draft, setDraft] = useState("");
  const [fatal, setFatal] = useState<string | null>(null);
  // Bumped after every turn so the sidebar re-reads the profile from the AGENT rather
  // than mirroring it — a local copy is what two earlier defects came from.
  const [profileVersion, setProfileVersion] = useState(0);
  const bottom = useRef<HTMLDivElement>(null);

  /**
   * Mint a session and adopt it. **The only place a mint happens**, so the claim cannot be
   * added to some callers and forgotten on others — which is exactly how the mount mint came
   * to bypass it after the New chat fix landed.
   *
   * `reset` clears the transcript, and only on success: clearing first destroyed the
   * conversation before knowing a replacement existed (BUG-25).
   */
  /**
   * What the last attempted mint was FOR, so a retry repeats it rather than doing something
   * else. Retry called `startSession()` bare, which meant retrying a failed **New chat**
   * adopted a fresh thread while leaving the old transcript on screen — conversation A
   * displayed, the next message running on empty thread B. `inFlight` prevents two mints
   * overlapping; it cannot remember which one is being retried, and that is a separate fact
   * that has to be stored.
   */
  const lastIntent = useRef<{ reset: boolean }>({ reset: false });

  const startSession = useCallback((options: { reset?: boolean } = {}) => {
    if (inFlight.current) return;
    lastIntent.current = { reset: options.reset ?? false };
    inFlight.current = true;
    setMinting(true);
    createSession()
      .then((id) => {
        if (lastIntent.current.reset) {
          setTurns([]);
          setSteps([]);
        }
        setThreadId(id);
        setProfileVersion((v) => v + 1);
        // A later success has to retract the earlier failure. Without this the app worked
        // while still displaying "Could not start a session", which is a worse state than
        // either being true — the user cannot tell which of the two things they see is real.
        setFatal(null);
      })
      .catch(() =>
        setFatal("Could not reach the assistant. Check that the API is running, then retry."),
      )
      .finally(() => {
        inFlight.current = false;
        setMinting(false);
      });
  }, []);

  const sessionRequested = useRef(false);
  useEffect(() => {
    // StrictMode runs mount effects TWICE in development, and an unguarded mint here left a
    // second server session behind on every page load, waiting for LRU eviction. The ref
    // survives the double invocation where a state flag would not, because the second run
    // happens before any re-render.
    if (sessionRequested.current) return;
    sessionRequested.current = true;
    startSession();
  }, [startSession]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, steps]);

  const send = useCallback(
    async (message: string) => {
      if (!threadId || !message.trim() || inFlight.current) return;
      inFlight.current = true;
      setBusy(true);
      setSteps([]);
      setTurns((prior) => [...prior, { role: "user", text: message }]);
      setDraft("");

      let terminated = false;
      try {
        for await (const event of streamTurn(threadId, message)) {
          switch (event.type) {
            case "step":
              setSteps((prior) => [...prior, event.text]);
              break;
            case "done":
              terminated = true;
              setTurns((prior) => [
                ...prior,
                { role: "assistant", text: event.answer, view: event.view },
              ]);
              break;
            case "error":
              terminated = true;
              setTurns((prior) => [
                ...prior,
                { role: "error", text: event.message, retryable: event.retryable },
              ]);
              break;
            default: {
              // Exhaustive by construction: the union comes from the server's own schema.
              const unreachable: never = event;
              throw new Error(`unknown event: ${JSON.stringify(unreachable)}`);
            }
          }
        }
        if (!terminated) {
          // The server always ends with `done` or `error`. Reaching here means the
          // connection dropped mid-turn — a different thing from a failed turn, and the user
          // is owed the distinction because only one of them is worth retrying immediately.
          setTurns((prior) => [
            ...prior,
            {
              role: "error",
              text: "The connection closed before the answer finished. The turn may still have completed on the server.",
              retryable: true,
            },
          ]);
        }
      } catch (error) {
        const message =
          error instanceof ApiError && error.status === 409
            ? "A turn is already running on this conversation."
            : error instanceof ApiError
              ? error.message
              : "The assistant is unreachable. Check that the API is running.";
        setTurns((prior) => [...prior, { role: "error", text: message, retryable: true }]);
      } finally {
        inFlight.current = false;
        setBusy(false);
        setSteps([]);
        setProfileVersion((v) => v + 1);
      }
    },
    [threadId],
  );

  /**
   * Clear the profile **under the same claim as a turn or a mint.**
   *
   * It used to run straight from the sidebar, and that left a hole no amount of client-side
   * versioning could close: the server clears the profile and releases its writer claim, but
   * the HTTP response is delayed; the user, seeing an enabled composer, sends a new profile;
   * the API accepts it because the server claim is already gone; and the older clear response
   * then arrives and installs "not set" over a profile the agent is now holding.
   *
   * The missing fact was *server-side ordering*, which the client cannot reconstruct from
   * response arrival order — so a fourth counter would not have helped. Making clearing
   * mutually exclusive with sending removes the interleaving instead of trying to sort it out
   * afterwards, and matches Streamlit, whose rerun serialises these for free.
   */
  const clearProfileExclusively = useCallback(async (tid: string): Promise<ProfileResponse> => {
    if (inFlight.current) throw new ApiError(409, "Something else is already running.");
    inFlight.current = true;
    setClearing(true);
    try {
      return await clearProfile(tid);
    } finally {
      inFlight.current = false;
      setClearing(false);
      setProfileVersion((v) => v + 1);
    }
  }, []);

  const newChat = useCallback(() => {
    startSession({ reset: true });
  }, [startSession]);

  return (
    <div className="layout">
      <Sidebar
        threadId={threadId}
        // Minting reads as busy everywhere it matters. A guard that silently drops a click is
        // worse than a disabled control: the user retries, and nothing they do explains it.
        busy={busy || minting || clearing}
        onSend={(m) => void send(m)}
        onNewChat={newChat}
        onClearProfile={clearProfileExclusively}
        profileVersion={profileVersion}
      />
    <main className="app">
      <h1>📊 Long-Term Portfolio Balancer</h1>
      <p className="disclaimer">
        Builds and reviews long-term UCITS ETF / index-fund portfolios: asset-class splits,
        candidate funds, and rebalancing against a target. All figures are <b>historical</b>.
        No return predictions, no market timing, no trade execution — educational software,{" "}
        <b>not financial advice</b>.
      </p>

      {fatal && (
        <p className="alert alert-error" role="alert">
          {fatal}{" "}
          {/* **A retry, because the failure was otherwise terminal.** If the very first mint
              failed there is no thread, so New chat and the composer are both disabled and
              nothing on screen could start one — the app stayed bricked after the API came
              back, recoverable only by reloading the page. This goes through `startSession`
              like every other mint, so offering it does not reopen concurrent minting. */}
          <button
            type="button"
            // Repeats the intent that failed. A bare `startSession()` here silently downgraded
            // a failed New chat into "adopt a new thread, keep the old transcript".
            onClick={() => startSession(lastIntent.current)}
            disabled={busy || minting}
          >
            {minting ? "Retrying…" : "Retry"}
          </button>
        </p>
      )}

      <div className="transcript">
        {turns.map((turn, i) =>
          turn.role === "user" ? (
            <div key={i} className="turn turn-user">
              <Markdown text={turn.text} />
            </div>
          ) : turn.role === "assistant" ? (
            <TurnViewBlocks key={i} view={turn.view} answer={turn.text} />
          ) : (
            <p key={i} className="alert alert-error" role="alert">
              ⚠️ {turn.text}
            </p>
          ),
        )}

        {busy && (
          <div className="status" role="status" aria-live="polite">
            {steps.length === 0 ? (
              <p>Thinking…</p>
            ) : (
              steps.map((step, i) => <p key={i}>{step}</p>)
            )}
          </div>
        )}
        <div ref={bottom} />
      </div>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          void send(draft);
        }}
      >
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Ask about ETFs, fund metrics, or a portfolio…"
          // Disabled while a turn runs. LIMIT-5 was Streamlit silently discarding the
          // in-flight answer when a new question arrived; making that impossible to trigger
          // is better than handling it.
          disabled={busy || minting || clearing || !threadId}
          aria-label="Message"
        />
        <button type="submit" disabled={busy || minting || clearing || !threadId || !draft.trim()}>
          {busy ? "…" : "Send"}
        </button>
      </form>
    </main>
    </div>
  );
}
