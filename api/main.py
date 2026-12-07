"""HTTP API over the agent, so a browser frontend can use it without a second copy of anything.

`src/` stays framework-free: this module imports from it and adds nothing to it. Everything
the API returns is built by `src.view.build_view`, the same function Streamlit's decisions come
from, so the two frontends cannot disagree about what a turn should show.

**Three things here are not obvious and are the reason this file exists rather than a thinner one.**

1. *Turns are serialised per thread.* `stream_turn` reads the prior message count **before**
   streaming, so two turns interleaved on one thread would both slice from the same offset and
   render each other's tool results. Streamlit cannot do this — one script run per session — but
   HTTP can trivially, so the guard has to live here and it has to survive a disconnect.

2. *The response is view blocks, never raw artifacts.* `artifacts` carries the full retrieved
   passages, the covariance matrix and `model_content`, none of which is displayed. Shipping it
   would send the knowledge base to the browser.

3. *The quota is a courtesy brake, not enforcement.* It is keyed on a `thread_id` the client
   holds, and a client can always ask for a new one. Saying so in the docstring is worth more
   than implying a control that is not there.

**RUN ONE WORKER. `--workers 1`, and no process manager multiplying it.**

The in-flight guard, the counters and the cooldown all live in this process's `SESSIONS`.
Two workers each keep their own, so both can adopt the same durable thread, both can acquire
it, and both can write to the same LangGraph thread at once — which is precisely the crossed
artifacts the guard exists to prevent, reintroduced one layer up. Multi-worker admission
converges on *accessibility* only.

Making that safe needs cross-process serialisation, and for a single-user educational app
that is more machinery than the problem deserves. So single-worker is a declared invariant
rather than an enforced one, and it is stated here, in the startup log and in the README
launch command rather than left to be discovered.

**A `thread_id` is a bearer capability, not authentication.** Anyone holding one can read and
continue that conversation. Minted ids are 128-bit and unguessable, but `CHECKPOINT_DB` is a
shared store: the evaluation scripts use predictable thread ids (`acc-*`, `faith-*`), so
pointing the API at a database those scripts also write to would make their conversations
adoptable by anyone who guesses the pattern. Give the API its own database, or accept that.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import asdict

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from pydantic import TypeAdapter
from sse_starlette.sse import EventSourceResponse

from api.schemas import (
    ChatRequest,
    Fund,
    ProfileResponse,
    SessionResponse,
    TurnEvent,
)
from src.agent import build_agent, clear_profile, current_profile, stream_turn
from src.config import ConfigurationError
from src.catalog import EXAMPLE_FUNDS
from src.limits import send_block_reason
from src.security import check_user_input
from src.state import describe_profile
from src.view import build_view

_log = logging.getLogger("api")

# uvicorn configures only its own loggers, so without this every _log.info below is silently
# dropped — and the operational events worth seeing (a durable thread adopted, a session
# evicted) are exactly the ones nobody would notice missing. Found live: the restart test
# passed while its adoption log line never appeared.
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

#: Upper bound on threads retained in this process's registry — **not** on threads minted.
#: Eviction is least-recently-used, so a client can mint indefinitely; old entries simply fall
#: out (see `_make_room`). What this bounds is resident memory, not quota, spend or disk.
#: `clear_profile`/`update_state` create state
#: for a thread the checkpointer has never seen, so an unbounded endpoint is an unbounded
#: memory (or disk) commitment and, through the chat route, a token-spend vector.
MAX_SESSIONS = 500

#: Dev origins allowed to call this API. The Vite dev server is a different origin from
#: uvicorn, so without this the browser blocks every request before it is sent.
DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


class _Sessions:
    """Per-thread counters and the in-flight guard, behind one lock.

    Deliberately in-process and deliberately simple: this is the courtesy brake described in
    the module docstring, not a security boundary. Real enforcement needs a key the client
    does not choose, which means authentication, which is out of scope here.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._count: dict[str, int] = {}
        self._last_ts: dict[str, float] = {}
        self._busy: set[str] = set()

    def _make_room(self) -> None:
        """Evict the least recently used IDLE session if the registry is full. Caller holds
        the lock.

        Shared by `mint` and `adopt`. It lived only in `mint` at first, which meant the cap
        bounded nothing: adoption registered threads without consulting it, so a client with
        durable ids could grow the registry past `MAX_SESSIONS` indefinitely.

        Eviction is preferable to refusing forever — an untouched cap is a lifetime fuse, and
        after `MAX_SESSIONS` mints nobody could start a conversation until restart. It drops
        the in-process record only; a durable thread is re-adopted from the checkpointer on
        next use, which resets its count and cooldown. That is acceptable for a courtesy
        brake and is documented as such: this bounds MEMORY, not spend and not disk.
        """
        if len(self._count) < MAX_SESSIONS:
            return
        idle = [t for t in self._count if t not in self._busy]
        if not idle:
            raise HTTPException(429, "All sessions are busy. Try again shortly.")
        oldest = min(idle, key=lambda t: self._last_ts.get(t, 0.0))
        self._count.pop(oldest, None)
        self._last_ts.pop(oldest, None)
        _log.info("evicted idle session %s to make room", oldest[:8])

    def mint(self) -> str:
        with self._lock:
            self._make_room()
            thread_id = uuid.uuid4().hex
            self._count[thread_id] = 0
            self._last_ts[thread_id] = 0.0
            return thread_id

    def adopt(self, thread_id: str) -> None:
        """Register a thread this process did not mint — a durable one, after a restart.

        Subject to the same capacity policy as `mint`, which it originally was not.
        """
        with self._lock:
            if thread_id in self._count:
                return
            self._make_room()
            self._count[thread_id] = 0
            self._last_ts[thread_id] = 0.0

    def known(self, thread_id: str) -> bool:
        with self._lock:
            return thread_id in self._count

    def block_reason(self, thread_id: str) -> str | None:
        with self._lock:
            count = self._count.get(thread_id, 0)
            last = self._last_ts.get(thread_id, 0.0)
        return send_block_reason(count=count, last_ts=last, now=time.time())

    def record_send(self, thread_id: str) -> None:
        """Counted before the turn runs, so a failed turn still consumes quota.

        That is the same choice Streamlit makes, and it is the safer one: counting only
        successes lets a loop of failing turns run forever.
        """
        with self._lock:
            if thread_id not in self._count:
                # Never resurrect an entry here — recreating one outside the capacity policy
                # is what let the registry grow past its cap; `acquire` owns registration.
                # Raising rather than returning quietly: after a successful `acquire` this is
                # unreachable, so reaching it means an ordering regression, and silence would
                # hide it as a slowly-drifting counter instead of a failed request.
                raise RuntimeError(
                    f"record_send for unregistered thread {thread_id[:8]} — acquire() must "
                    "register before a turn is counted"
                )
            self._count[thread_id] += 1
            self._last_ts[thread_id] = time.time()

    def acquire(self, thread_id: str) -> None:
        """Claim exclusive use of a thread for one turn, or refuse with 409.

        **Deliberately not a context manager.** A `with` block in the request handler would
        exit the moment the handler returns its streaming response — before a single event is
        produced — releasing the claim immediately and guarding nothing. The lifetime that
        matters is the generator's, so `release` is called from its `finally` instead.

        A second concurrent turn is refused rather than queued: queueing leaves a client
        waiting with no way to know it is behind another request, and in a single-user app
        two turns at once means something already went wrong.
        """
        with self._lock:
            if thread_id in self._busy:
                raise HTTPException(
                    409, "A turn is already running on this conversation. Wait for it to finish."
                )
            if thread_id not in self._count:
                # Admitted by `_require_known`, then evicted before the claim was taken —
                # reachable because the sync session endpoint runs in the threadpool while
                # this runs on the event loop. Re-registering HERE, under the same lock that
                # marks it busy, closes the window: previously the entry came back via
                # `record_send` outside any capacity check, so the registry could exceed
                # MAX_SESSIONS. Reproduced at cap 1 growing to 2.
                self._make_room()
                self._count[thread_id] = 0
                self._last_ts[thread_id] = 0.0
            self._busy.add(thread_id)

    def release(self, thread_id: str) -> None:
        """Idempotent, so a double release (error path plus generator close) is harmless."""
        with self._lock:
            self._busy.discard(thread_id)

    def is_busy(self, thread_id: str) -> bool:
        with self._lock:
            return thread_id in self._busy


SESSIONS = _Sessions()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Build the agent once. `build_agent()` reloads, splits and re-embeds the entire
    knowledge base; rebuilding it per turn is a trap that has already bitten."""
    if getattr(app.state, "agent", None) is None:
        _log.info("building agent…")
        app.state.agent = build_agent()
        _log.info("agent ready")
    else:
        # Already supplied — tests inject a stub rather than re-embedding 208 chunks per run.
        _log.info("using pre-supplied agent")
    _log.info(
        "SINGLE-WORKER INVARIANT: the in-flight guard and quotas are per process. "
        "Running more than one worker lets two processes write one thread concurrently."
    )
    yield


app = FastAPI(
    title="Long-Term Portfolio Balancer API",
    version="1",
    lifespan=lifespan,
    description=(
        "HTTP surface over the portfolio agent. Every turn returns view blocks built by the "
        "same function Streamlit renders from, so the two frontends cannot disagree."
    ),
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=DEV_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def _has_history(thread_id: str) -> bool:
    """Does the checkpointer already hold this thread?

    A read failure is NOT the same as an unknown thread: a locked or corrupt database would
    otherwise be reported as 404, sending the user to start a new conversation when their own
    is intact and the store is broken. It raises 503 instead, which is both true and
    actionable.
    """
    try:
        state = app.state.agent.get_state({"configurable": {"thread_id": thread_id}})
    except Exception as exc:  # noqa: BLE001
        _log.exception("checkpoint read failed for %s", thread_id[:8])
        raise HTTPException(503, "The conversation store is unavailable. Try again shortly.") from exc
    return bool((state.values or {}).get("messages"))


def _require_known(thread_id: str) -> None:
    """Threads must be minted here, OR already exist in the checkpointer.

    **The second half is what makes `CHECKPOINT_DB` usable.** The registry is per process, so
    after a restart it is empty — and admission that consults only the registry rejects every
    durable thread with 404 while the database still holds it. The restart was tested against
    the checkpointer directly, which is why the tests passed while the feature did not work.
    The same gap appears with multiple workers: an id minted by one is unknown to the others.

    Guessing is not a way in: ids are 128-bit and a thread must already have messages, so an
    unknown id cannot create state here.
    """
    if SESSIONS.known(thread_id):
        return
    if _has_history(thread_id):
        _log.info("adopting durable thread %s from the checkpointer", thread_id[:8])
        SESSIONS.adopt(thread_id)
        return
    raise HTTPException(404, "Unknown session. Start a new one.")


@app.post("/api/session", response_model=SessionResponse, tags=["session"])
def create_session() -> SessionResponse:
    """Mint a conversation id. Server-side, and never treated as authentication."""
    return SessionResponse(thread_id=SESSIONS.mint())


@app.get("/api/profile/{thread_id}", response_model=ProfileResponse, tags=["profile"])
def read_profile(thread_id: str) -> ProfileResponse:
    _require_known(thread_id)
    profile = current_profile(app.state.agent, thread_id)
    if not profile:
        return ProfileResponse(profile_set=False)
    return ProfileResponse(profile_set=True, summary=describe_profile(profile), **profile)


@app.post("/api/profile/{thread_id}/clear", response_model=ProfileResponse, tags=["profile"])
def clear_profile_endpoint(thread_id: str) -> ProfileResponse:
    """The sidebar's Clear button, over HTTP.

    Distinct from the agent's `forget_profile` tool: this is the user acting directly, that is
    the model acting on request. Both null the same state and both record the clearing in the
    thread, because nulling state alone once left the horizon in earlier messages with nothing
    to contradict it (BUG-20).
    """
    _require_known(thread_id)
    # The invariant is ONE WRITER per thread, not one chat per thread. This writes to the same
    # LangGraph thread a turn writes to, so without the claim a sidebar clear can race an
    # in-flight turn: the turn may overwrite the clearing, absorb it halfway, or leave
    # competing branches. Reading the profile concurrently is a stale read, which is tolerable;
    # writing concurrently is not.
    SESSIONS.acquire(thread_id)
    try:
        clear_profile(app.state.agent, thread_id)
    finally:
        SESSIONS.release(thread_id)
    return ProfileResponse(profile_set=False)


@app.get("/api/funds", response_model=list[Fund], tags=["catalog"])
def list_funds() -> list[Fund]:
    """The curated catalog, for the sidebar explorer. Static — no market data is fetched."""
    return [Fund(**{k: f.get(k) for k in Fund.model_fields if k in f}) for f in EXAMPLE_FUNDS]


def custom_openapi() -> dict:
    """Publish the SSE contract properly instead of faking it with a route.

    Two things the default schema got wrong, both of which become client code in Phase 3:

    1. `/api/chat` was documented as returning `application/json` with an **empty schema** — so
       the one endpoint that carries the answers was the one endpoint the generated client
       knew nothing about. It now declares `text/event-stream` with the discriminated union.

    2. The union reached `components` via a `GET /api/schema/events` route that advertised a
       200 and always returned 501. It worked, but it published a contract that was knowingly
       false, and a generated client would have contained a method that cannot succeed. The
       models are injected here instead, where no endpoint has to lie to carry them.
    """
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title, version=app.version, description=app.description, routes=app.routes
    )
    union = TypeAdapter(TurnEvent).json_schema(ref_template="#/components/schemas/{model}")
    schema.setdefault("components", {}).setdefault("schemas", {}).update(union.pop("$defs", {}))
    schema["paths"]["/api/chat"]["post"]["responses"]["200"] = {
        "description": (
            "Server-Sent Events. Zero or more `step` events, then exactly one terminal "
            "`done` or `error`. Each frame's `data` is one of the union members below."
        ),
        "content": {"text/event-stream": {"schema": union}},
    }
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi  # type: ignore[method-assign]


_EVENT_ADAPTER = TypeAdapter(TurnEvent)


def _conforms(event: dict) -> dict:
    """Validate a payload against the published union and return **the validated form**.

    The first version validated and then returned the caller's original dict, which proved
    nothing: Pydantic ignores unknown fields by default, so an event carrying, say, raw
    artifacts alongside its declared keys passed validation and shipped them anyway. Two
    changes close it — every wire model now forbids extras, so a stray field raises here
    rather than travelling; and this returns the model's own dump, so only declared fields
    can reach the client even if that ever changes.

    Raises inside `_turn_events`, so a mismatch surfaces as an `error` event rather than a
    half-written stream — loud, and in the one place a client can act on.
    """
    return _EVENT_ADAPTER.validate_python(event).model_dump()


def _turn_events(agent, thread_id: str, message: str) -> Iterator[dict]:
    """`stream_turn` events with the view already built, plus a typed error tail.

    Errors become a final `error` event rather than a broken stream: a client that sees the
    connection drop cannot tell a failure from a network blip, and the 402 case in particular
    is actionable in a way "temporarily unavailable" is not.
    """
    try:
        for event in stream_turn(agent, message, thread_id):
            if event["type"] == "step":
                yield _conforms({"type": "step", "phase": event["phase"],
                                 "tool": event["tool"], "text": event["text"]})
            elif event["type"] == "done":
                view = build_view(event["artifacts"])
                yield _conforms(
                    {"type": "done", "answer": event["answer"], "view": asdict(view)})
                # `done` is terminal by contract. Returning here makes that structural rather
                # than trusted: a producer that yielded anything after it would otherwise
                # produce two terminal events, and a client reading the first would be right
                # while a client reading the last would be wrong.
                return
            else:
                # An event type this layer does not know how to publish. Skipping it silently
                # ended the stream with NO terminal `done` or `error`, so a client waited on a
                # connection that simply closed — and the "every event validates" test passed
                # vacuously, because nothing was emitted to validate.
                #
                # Rejected unconditionally rather than by validating against the wire union:
                # `error` is a VALID union member, so handing it to the adapter would accept
                # it and then discard it — silently, which is the bug this branch exists to
                # remove. `stream_turn` emits only `step` and `done`; anything else is a
                # producer contract violation and is raised as one.
                raise ValueError(
                    f"stream_turn yielded an unpublishable event type: {event.get('type')!r}"
                )
    except ConfigurationError as exc:  # written to be user-safe; other RuntimeErrors are not
        _log.error("config error on thread %s: %s", thread_id, exc)
        yield _conforms({"type": "error", "message": str(exc), "retryable": False})
    except Exception as exc:  # noqa: BLE001 — never leak a traceback to a browser
        _log.exception("turn failed on thread %s", thread_id)
        out_of_credit = "402" in str(exc) or "requires more credits" in str(exc)
        yield _conforms({
            "type": "error",
            "message": (
                "The API key has run out of credit, so the model could not be reached. "
                "Top it up and try again — nothing else is wrong."
                if out_of_credit
                else "The assistant is temporarily unavailable (network or API error)."
            ),
            "retryable": not out_of_credit,
        })


@app.post("/api/chat", tags=["chat"])
async def chat(body: ChatRequest):
    """Run one turn, streaming progress then the answer as Server-Sent Events.

    Emits `step` events as tools are called, then exactly one terminal `done` or `error`.
    Payload types are published in the OpenAPI schema for this route, under
    `content['text/event-stream']`.
    """
    _require_known(body.thread_id)

    invalid = check_user_input(body.message)
    if invalid:
        # Applied HERE, not in the browser. Streamlit screened only its chat box and left the
        # three sidebar send paths unscreened; a check the client can skip is not a check.
        raise HTTPException(400, invalid)

    # ORDER MATTERS, and it is not the obvious one. The in-flight claim is taken BEFORE the
    # rate limit, because the two answer different questions and only one is about
    # correctness: a second turn on a busy thread would cross artifacts, while a fast third
    # turn is merely impolite. Checking the rate limit first made the 409 unreachable in the
    # exact case the lock exists for — a double-submit lands inside the 3-second window, so
    # the user was told "you're sending too quickly" about a request that was also unsafe.
    # Found by the concurrency test, which got 429 where it required 409.
    SESSIONS.acquire(body.thread_id)
    try:
        blocked = SESSIONS.block_reason(body.thread_id)
        if blocked:
            raise HTTPException(429, blocked)
        SESSIONS.record_send(body.thread_id)
    except BaseException:
        # Nothing between acquire and the generator may leave the thread claimed forever.
        SESSIONS.release(body.thread_id)
        raise

    loop = asyncio.get_running_loop()
    inbox: asyncio.Queue = asyncio.Queue()
    DONE = object()

    def drain() -> None:
        """Run the turn to COMPLETION in a worker, whatever the client does.

        The obvious implementation — `iterate_in_threadpool(events)` consumed by the response
        — is wrong in a way that only shows up on disconnect. That helper advances the sync
        iterator one `next()` at a time, and cancelling the async side simply stops asking for
        more: the in-flight step finishes, nothing further is consumed, and the turn is
        abandoned midway. LangGraph has already checkpointed what ran, so the thread is left
        with, say, an AI tool call and no tool result — a dangling partial turn that the next
        request walks into. Releasing the claim only grants permission to find it.

        So the turn is owned by this thread, not by the response. A disconnect stops the
        *streaming*; the agent still finishes and checkpoints a complete turn, and the claim is
        held until it does. The cost is honest and deliberate: an abandoned turn still spends
        its tokens. That is preferable to a corrupt thread, and it is the same money the user
        already committed by sending the message.
        """
        try:
            for event in _turn_events(app.state.agent, body.thread_id, body.message):
                try:
                    loop.call_soon_threadsafe(inbox.put_nowait, event)
                except RuntimeError:
                    # Loop already closed (shutdown). Keep draining rather than aborting —
                    # but note this does NOT guarantee the checkpoint completes: the worker is
                    # a daemon, so process exit can kill it mid-write. Browser-disconnect
                    # completion is guaranteed; graceful-shutdown completion is not, and that
                    # limitation is recorded in BUGS.md rather than papered over here.
                    pass
        finally:
            try:
                loop.call_soon_threadsafe(inbox.put_nowait, DONE)
            except RuntimeError:
                pass
            SESSIONS.release(body.thread_id)

    try:
        threading.Thread(target=drain, name=f"turn-{body.thread_id[:8]}", daemon=True).start()
    except BaseException:
        # `Thread.start()` sat outside the protection above, so a thread-start failure under
        # resource exhaustion left the claim held forever — every later request on that
        # thread getting 409. Exactly the failure the `finally` work existed to remove.
        SESSIONS.release(body.thread_id)
        raise

    async def publish():
        while True:
            event = await inbox.get()
            if event is DONE:
                return
            yield {"event": event["type"], "data": _dumps(event)}

    return EventSourceResponse(publish())


def _dumps(event: dict) -> str:
    """Strict JSON on the way out.

    `allow_nan=False` is the point: the default emits a bare `NaN` token, which is invalid
    JSON and throws in the browser rather than failing here where it can be seen. Every
    numeric leaf has already been sanitised by `src.view`; this is the assertion that it was.
    """
    import json

    return json.dumps(event, allow_nan=False)
