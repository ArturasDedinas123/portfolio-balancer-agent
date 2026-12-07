/**
 * The sidebar: profile, catalog explorer, and the compare basket.
 *
 * Every action here composes a natural-language prompt and sends it through the same chat
 * endpoint the text box uses. That is **not** the obvious design — the basket knows the exact
 * tickers and weights, so calling the tool directly would be shorter and could not be
 * misrouted.
 *
 * It is deliberate, and it is also a documented weakness. Streamlit does the same thing, and
 * `BUGS.md` records that v1 showed even a fully-specified prompt is not a guarantee:
 * clicking "Analyze portfolio" once made the agent analyse *two* allocations. Keeping the
 * same path means the React and Streamlit frontends produce the same conversation for the
 * same click, which is what parity means here; a direct tool call would produce a turn with
 * no assistant message and a thread the agent does not know about. The better fix is a third
 * path — run the tool, inject the result as a fact, ask the model to comment on THAT — and it
 * is out of scope before this review.
 */
import { useEffect, useMemo, useRef, useState } from "react";

import { ApiError, getProfile, listFunds } from "../api/client";
import type { Fund, ProfileResponse } from "../api/client";
import {
  WEIGHT_MAX, WEIGHT_MIN, WEIGHT_STEP, clampWeight, equalWeights, fundSizeDisplay, normalise,
  totalDisplay,
} from "../basket";
import { analyze, compare, lookUpMetrics } from "../prompts";

/**
 * Periods offered in the selector — a readable SUBSET of what the tools accept.
 *
 * `basket.test.ts` asserts every entry appears in `_VALID_PERIODS` (pinned into
 * `basket.json` by Python), so offering a period the tool would reject fails a test rather
 * than reaching a user as a tool error.
 */
export const PERIODS = ["1y", "2y", "5y", "10y"] as const;

/** `_MAX_HOLDINGS` in `src/tools.py`, asserted equal to Python's value in `basket.test.ts`. */
export const MAX_BASKET = 10;

/**
 * What the profile panel knows, which is not the same as what the profile IS.
 *
 * "Nothing came back" and "the agent has no profile" are different facts and the panel said
 * the same thing for both: a failed request rendered the "Not set yet" prompt, inviting a
 * user to re-enter a horizon and risk band the agent may well have already stored. They are
 * separate states now, and `null` is no longer overloaded to mean three things.
 */
type ProfileState =
  | { status: "loading" }
  | { status: "ready"; profile: ProfileResponse }
  | { status: "unavailable" };

export interface SidebarProps {
  threadId: string | null;
  busy: boolean;
  onSend: (message: string) => void;
  onNewChat: () => void;
  /** Bumped after every turn so the profile panel re-reads what the AGENT believes. */
  profileVersion: number;
  /**
   * Clearing goes through the App so it takes the same exclusion as a turn or a mint. It used
   * to call the API directly, which let a send race a clear that the server had already
   * applied — and no client-side versioning can order those, because the ordering that matters
   * happened on the server.
   */
  onClearProfile: (threadId: string) => Promise<ProfileResponse>;
}

export function Sidebar({
  threadId, busy, onSend, onNewChat, profileVersion, onClearProfile,
}: SidebarProps) {
  const [profileState, setProfileState] = useState<ProfileState>({ status: "loading" });
  const [funds, setFunds] = useState<Fund[]>([]);
  const [assetClass, setAssetClass] = useState("All");
  const [region, setRegion] = useState("All");
  const [picked, setPicked] = useState<string>("");
  const [period, setPeriod] = useState<(typeof PERIODS)[number]>("5y");
  const [basket, setBasket] = useState<string[]>([]);
  const [weights, setWeights] = useState<Record<string, number>>({});

  useEffect(() => {
    listFunds().then(setFunds).catch(() => setFunds([]));
  }, []);

  useEffect(() => {
    // A new thread is a new conversation, so the basket goes with it — Streamlit's New chat
    // does `st.session_state.compare = []`, and leaving holdings behind means the next
    // "Analyze portfolio" silently uses a basket assembled for a conversation the agent no
    // longer has. Filters, the picked fund and the period stay, matching Streamlit's widget
    // state, which survives its rerun.
    setBasket([]);
    setWeights({});
  }, [threadId]);

  /**
   * Which THREAD a profile operation belongs to. Bumped only when the thread changes.
   *
   * Two earlier versions of this got the scope wrong in opposite directions. The first gave
   * identity to the GET alone, so a `clearProfile` crossing a New chat applied its outcome to
   * the new thread. The second gave both the same counter and bumped it on `profileVersion`
   * too — which made a *read* cancel a pending *write*: clear the profile, send a message, get
   * a 409 because the clear owns the writer claim, and `send`'s `finally` bumps
   * `profileVersion`, invalidating the in-flight clear and reading the still-old profile. The
   * clear then succeeded and its response was discarded as obsolete, so the panel showed a
   * profile the server no longer had.
   *
   * A read and a write are not symmetric. Only a thread change invalidates both.
   */
  const threadEpoch = useRef(0);
  /**
   * The thread the epoch was last advanced for.
   *
   * Without this the epoch bumped on every run of the effect below — and that effect also
   * depends on `profileVersion`, so a refresh still cancelled a pending clear. Renaming the
   * counter did not change what it counted; this is what makes the name true.
   */
  const epochThread = useRef<string | null | undefined>(undefined);

  /**
   * Clears in flight, **counted per thread**, plus how many have COMPLETED.
   *
   * A read must be discarded in two different situations, and counting only the first was not
   * enough — a test written for the second ordering caught it:
   *
   * 1. A clear is in flight when the read resolves. The read is older than that write however
   *    the responses happen to arrive.
   * 2. A clear *completed* between the read being issued and the read resolving. Here nothing
   *    is pending by the time the response lands, so a pending-count alone waves it through —
   *    and the stale profile is written back over a profile the server has already cleared.
   *
   * `done` is the version the read compares against; `count` covers the overlap. Both are
   * scoped to the thread, because a clear pending on a thread the user has left says nothing
   * about the new one and must not suppress its read — counting without the epoch left the new
   * thread stuck on "Loading", which the thread-change test caught.
   */
  const clears = useRef({ epoch: 0, count: 0, done: 0 });

  /**
   * Which READ is the current one. Reads needed their own ordering, separately from threads
   * and writes.
   *
   * Two ordinary refreshes on one thread had no identity between them: turn 1 changes the
   * profile and refresh A starts; turn 2 changes it again and refresh B starts and lands;
   * refresh A then arrives last and both satisfy every other check, so the panel reverts to
   * the older profile while the agent holds the newer one. Nothing makes a user wait for a
   * refresh before sending again, so the overlap needs no unusual timing — only a slow
   * response.
   */
  const readSeq = useRef(0);

  useEffect(() => {
    const threadChanged = epochThread.current !== threadId;
    if (threadChanged) {
      epochThread.current = threadId;
      threadEpoch.current += 1;
    }
    if (!threadId) {
      setProfileState({ status: "loading" });
      return;
    }
    // Read the profile from the AGENT rather than mirroring it locally. Keeping a copy meant
    // two representations that had to be updated in step, and two real defects came from
    // exactly that — see `current_profile` in src/agent.py.
    //
    // `stale` is the request's identity. Without it these responses are applied in whatever
    // order they arrive: New chat and a finished turn can leave two reads in flight, and a
    // slow read for the OLD thread landing last would overwrite the new thread's profile with
    // the previous conversation's. React does not cancel effects' promises, only re-runs them,
    // so the check has to happen here.
    const epoch = threadEpoch.current;
    const issued = ++readSeq.current;
    const writesAtIssue = clears.current.epoch === epoch ? clears.current.done : 0;

    // **Blank the panel only when the THREAD changed.** A refresh happens after every turn,
    // and resetting to "Loading" each time wiped a perfectly good profile off the screen —
    // and took the Clear button with it — for as long as the read took. Re-reading is not the
    // same event as not knowing yet. On a thread change it genuinely is not known, and the
    // previous conversation's profile must not sit there looking current.
    if (threadChanged) setProfileState({ status: "loading" });
    const fresh = () => {
      if (issued !== readSeq.current) return false;                  // a newer read superseded
      if (epoch !== threadEpoch.current) return false;              // another thread now
      if (clears.current.epoch !== epoch) return true;              // no clear for this thread
      if (clears.current.count > 0) return false;                   // a write is in flight
      return clears.current.done === writesAtIssue;                 // and none landed meanwhile
    };
    getProfile(threadId)
      .then((p) => {
        if (fresh()) setProfileState({ status: "ready", profile: p });
      })
      .catch(() => {
        if (fresh()) setProfileState({ status: "unavailable" });
      });
  }, [threadId, profileVersion]);

  const classes = useMemo(
    () => ["All", ...new Set(funds.map((f) => f.asset_class ?? "Other"))].sort(),
    [funds],
  );
  const pool = useMemo(
    () => funds.filter((f) => assetClass === "All" || (f.asset_class ?? "Other") === assetClass),
    [funds, assetClass],
  );
  const regions = useMemo(
    () => ["All", ...new Set(pool.map((f) => f.region ?? "Other"))].sort(),
    [pool],
  );
  const visible = useMemo(
    () =>
      pool
        .filter((f) => region === "All" || (f.region ?? "Other") === region)
        // Biggest funds first — a liquidity proxy that also reduces closure risk for a
        // long-term holder. Same ordering as the Streamlit explorer.
        .sort((a, b) => (b.size ?? -1) - (a.size ?? -1)),
    [pool, region],
  );

  const chosen = visible.find((f) => f.ticker === picked);

  function rebalance(tickers: string[]) {
    const each = equalWeights(tickers.length);
    setWeights(Object.fromEntries(tickers.map((t) => [t, each])));
  }

  /** Clamp on the way IN, so out-of-range values are never stored, only never sent. */
  function setWeight(ticker: string, raw: string) {
    setWeights({ ...weights, [ticker]: clampWeight(Number(raw)) });
  }

  function addToBasket(ticker: string) {
    if (!ticker || basket.includes(ticker)) return;
    const next = [...basket, ticker];
    setBasket(next);
    rebalance(next);
  }

  function removeFromBasket(ticker: string) {
    const next = basket.filter((t) => t !== ticker);
    setBasket(next);
    rebalance(next);
  }

  const total = Object.values(weights).reduce((a, b) => a + b, 0);
  const tooMany = basket.length > MAX_BASKET;
  const canAct = !!threadId && !busy && basket.length >= 2 && !tooMany;

  return (
    <aside className="sidebar">
      <div className="sidebar-scroll">
      <section>
        <h2>Your profile</h2>
        {profileState.status === "loading" ? (
          <p className="hint">Loading your profile…</p>
        ) : profileState.status === "unavailable" ? (
          // NOT the same as "not set". Saying "Not set yet" here would invite a user to
          // re-enter a profile the agent may already hold, and the assistant would then have
          // been told twice.
          <p className="hint" role="status">
            Couldn't read your profile just now — it may still be set. It will reload after
            your next message.
          </p>
        ) : profileState.profile.profile_set ? (
          <>
            <p className="profile-set">
              <b>{profileState.profile.horizon_years}-year</b> horizon ·{" "}
              <b>{profileState.profile.risk_band}</b> risk
              <br />
              <em>band: {profileState.profile.horizon_band}</em>
            </p>
            <p className="hint">Used for allocation questions without you restating it.</p>
            <button
              type="button"
              disabled={!threadId || busy}
              onClick={() => {
                if (!threadId) return;
                // Bound to the THREAD, not to a per-request counter a later read could
                // advance. A clear that lands after the user has moved threads must not touch
                // the new thread's panel; a clear that merely outlives a refresh must still
                // be the thing that wins, because it is the newer state.
                const epoch = threadEpoch.current;
                // What to put back if the clear is REFUSED rather than failing. A refusal
                // means something else held the exclusion and this never ran, so the profile
                // is exactly what it was — reporting "couldn't read your profile" there would
                // be a false statement about state, and the state it describes is one the
                // panel already knows.
                const previous = profileState;
                if (clears.current.epoch !== epoch) {
                  clears.current = { epoch, count: 0, done: 0 };
                }
                clears.current.count += 1;
                setProfileState({ status: "loading" });
                onClearProfile(threadId)
                  .then((p) => {
                    if (epoch === threadEpoch.current) {
                      setProfileState({ status: "ready", profile: p });
                    }
                  })
                  .catch((error: unknown) => {
                    if (epoch !== threadEpoch.current) return;
                    if (error instanceof ApiError && error.status === 409) {
                      setProfileState(previous);   // refused, not failed: nothing changed
                      return;
                    }
                    setProfileState({ status: "unavailable" });
                  })
                  .finally(() => {
                    // Only if the counter still belongs to this thread; otherwise it has been
                    // reset for a newer one and this would drive it negative.
                    if (clears.current.epoch === epoch) {
                      clears.current.count -= 1;
                      clears.current.done += 1;
                    }
                  });
              }}
            >
              Clear profile
            </button>
            {/* Says what the button does. It stops the saved profile being used; it does not
                remove what you typed from the conversation. Only a new chat starts fresh. */}
            <p className="hint">
              Clearing stops the saved profile being used. Your earlier messages still mention
              it — start a <b>new chat</b> to leave it behind entirely.
            </p>
          </>
        ) : (
          <p className="hint">
            Not set yet. Tell the assistant your <b>time horizon</b> and <b>risk tolerance</b>{" "}
            (conservative / balanced / growth) and it will remember them for this session.
          </p>
        )}

      </section>

      <section>
        <h2>About</h2>
        <p className="hint">
          Ask about <b>concepts</b> (TER, UCITS, diversification, rebalancing, MPT) or request{" "}
          <b>historical metrics</b> for a fund, a comparison, or a weighted portfolio. You can
          query <b>any</b> Yahoo Finance ticker — European listings need a suffix (e.g.{" "}
          <code>.DE</code>, <code>.AS</code>, <code>.L</code>).
        </p>
      </section>

      <section>
        <h2>Quick look-up</h2>
        <label>
          Asset class
          <select
            value={assetClass}
            onChange={(e) => {
              setAssetClass(e.target.value);
              setRegion("All");
              setPicked("");
            }}
          >
            {classes.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          Region
          <select
            value={region}
            onChange={(e) => {
              setRegion(e.target.value);
              setPicked("");
            }}
          >
            {regions.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </label>
        <label>
          Fund ({visible.length})
          <select value={picked} onChange={(e) => setPicked(e.target.value)}>
            <option value="">Search funds…</option>
            {visible.map((f) => (
              <option key={f.ticker} value={f.ticker}>
                {f.ticker} — {f.name ?? f.ticker}
              </option>
            ))}
          </select>
        </label>

        {chosen && (
          <p className="hint" data-testid="fund-meta">
            {[chosen.asset_class, chosen.region, chosen.sub_type].filter(Boolean).join(" · ")}
            <br />
            {[
              fundSizeDisplay(chosen.size),
              chosen.ter != null && chosen.ter !== "" ? `TER ${chosen.ter}` : null,
              chosen.distribution,
              chosen.isin,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        )}

        <label>
          Period (used by all actions)
          <select
            value={period}
            onChange={(e) => setPeriod(e.target.value as (typeof PERIODS)[number])}
          >
            {PERIODS.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>

        <div className="row">
          <button
            type="button"
            disabled={!picked || !threadId || busy}
            onClick={() => onSend(lookUpMetrics(picked, period))}
          >
            Look up metrics
          </button>
          <button type="button" disabled={!picked} onClick={() => addToBasket(picked)}>
            ➕ Add to compare
          </button>
        </div>
        <p className="hint">Any Yahoo ticker also works in chat.</p>
      </section>

      <section>
        <h2>Compare or build a portfolio</h2>
        {basket.length === 0 ? (
          <p className="hint">Empty — pick a fund above and click ➕ Add to compare.</p>
        ) : (
          <>
            <p className="hint">
              Set weights only if you'll <b>Analyze portfolio</b> (Compare ignores them):
            </p>
            {basket.map((t) => (
              <div className="basket-row" key={t}>
                <span>{t}</span>
                <input
                  type="number"
                  min={WEIGHT_MIN}
                  max={WEIGHT_MAX}
                  step={WEIGHT_STEP}
                  value={weights[t] ?? 0}
                  aria-label={`${t} weight %`}
                  // `min`/`max`/`step` above are validity HINTS — the browser reports them to
                  // form validation and otherwise stores whatever is typed, so -5 and 150
                  // reached `normalise` and were sent as negative or >100% allocations. These
                  // buttons are `type="button"`, so no form validation ever ran. Streamlit's
                  // `number_input` clamps for real; this is what makes the two agree.
                  onChange={(e) => setWeight(t, e.target.value)}
                />
                <button
                  type="button"
                  aria-label={`Remove ${t}`}
                  onClick={() => removeFromBasket(t)}
                >
                  ✕
                </button>
              </div>
            ))}
            <p className="hint">
              Weights total {totalDisplay(total)}% — normalised to 100% automatically.
            </p>
          </>
        )}
        <p className="hint">
          Period: <b>{period}</b> (change it under Quick look-up above).
        </p>

        {tooMany && (
          <p className="alert alert-warning" role="alert">
            Please use at most {MAX_BASKET} funds at once.
          </p>
        )}

        <div className="row">
          <button
            type="button"
            disabled={!canAct}
            onClick={() => onSend(compare(basket, period))}
          >
            Compare
          </button>
          <button
            type="button"
            disabled={!canAct}
            // The wording comes from `src/prompts.ts`, which is asserted against Python's
            // own output. Composing it inline here is how the two frontends would drift into
            // asking the model different questions from an identical click.
            onClick={() => onSend(analyze(basket, normalise(weights, basket), period))}
          >
            Analyze portfolio
          </button>
        </div>
        {basket.length > 0 && (
          <button
            type="button"
            onClick={() => {
              setBasket([]);
              setWeights({});
            }}
          >
            Clear basket
          </button>
        )}
      </section>

      </div>

      {/* Pinned, not scrolled past. */}
      <div className="sidebar-footer">
        {/* Also disabled before the first thread exists. The mount mint claims ownership in
            an effect, which runs AFTER the first paint — so for one frame the button was live
            with no thread, and clicking there started a mint that raced the mount's. */}
        <button
          type="button"
          className="new-chat"
          onClick={onNewChat}
          disabled={busy || !threadId}
        >
          🔄 New chat
        </button>
      </div>
    </aside>
  );
}
