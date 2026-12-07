"""Wire models for the HTTP API.

**Discriminant fields carry no default on purpose.** A default makes OpenAPI mark the
field optional, and a TypeScript generator then emits `type?: "step"` — which quietly
defeats exhaustive `switch` rendering on the client, the one thing the union is for.

These exist so the TypeScript client can be generated from the OpenAPI schema rather than
hand-written. A hand-written client is a second definition of the contract, and two
definitions of one contract is the drift this whole port is built to avoid.

**SSE events need declaring explicitly.** OpenAPI describes request and response *bodies*; it
says nothing about the JSON inside an `text/event-stream` frame. Left implicit, the generated
client would be typed for everything except the part that carries the answer. So the event
union is modelled here and injected into `components` by the `openapi()` override in
`api/main.py`, which also binds it to `/api/chat` as a `text/event-stream` response.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field


class Wire(BaseModel):
    """Base for everything that crosses the wire. **Extra fields are forbidden.**

    Pydantic ignores unknown fields by default, so validating a payload and forwarding the
    original dict let undeclared data straight through — a validation step that proved
    nothing about what was actually sent. Forbidding extras turns a mismatch into a loud
    error at the boundary instead of a quiet passenger in the response.
    """

    model_config = ConfigDict(extra="forbid")


# --- view blocks (mirrors src/view.py) --------------------------------------
class Cell(Wire):
    """One number as displayed, plus why it is absent when it is.

    `display` is what both frontends print, computed once in Python so they cannot format
    differently. `reason` is the part a glyph cannot carry: `"n/a"` and `"—"` are disclosures
    in this app, and a client shown only the glyph cannot say which kind of absence it is.
    """

    display: str
    value: float | int | str | None = None
    reason: str | None = None


class Caption(Wire):
    kind: Literal["caption"]
    text: str


class Table(Wire):
    kind: Literal["table"]
    columns: list[str]
    rows: list[list[Cell]]


class Donut(Wire):
    kind: Literal["donut"]
    title: str
    labels: list[str]
    values: list[Cell]


class Matrix(Wire):
    """A correlation matrix, carrying the encoding whose loss changes the reading.

    The fixed domain and the per-cell labels travel with the data because a client that
    picked its own colour scale would let 0.95 look like 0.62 — and the heatmap exists
    precisely to show what the averaged scalar destroys (`BUGS.md` LIMIT-2).
    """

    kind: Literal["matrix"]
    title: str
    labels: list[str]
    values: list[list[Cell]]
    scale_min: float = -1.0
    scale_max: float = 1.0
    scale_mid: float = 0.0
    diverging: bool = True
    cell_labels: bool = True
    decimals: int = 2


Block = Annotated[Union[Caption, Table, Donut, Matrix], Field(discriminator="kind")]


class Detail(Wire):
    title: str
    text: str


class Alert(Wire):
    text: str
    severity: str = "warning"


class Card(Wire):
    """One tool result as shown to a reader.

    `disclosure` is required and nullable rather than optional: a client cannot construct or
    destructure a card without confronting whether there is a shortfall to report. That is
    weaker than the Python side, where a frozen dataclass raises at construction, and the
    weakness is why the rendered output is asserted per-card in the web tests.
    """

    tool: str
    title: str
    policy_version: str | None
    disclosure: str | None
    body: list[Block]
    footnote: str | None
    detail: Detail | None


class Source(Wire):
    source: str
    snippet: str


class TurnView(Wire):
    """Everything one assistant turn renders, in the order it must render.

    Order is contract, not styling: `alerts` come first because a reader about to see an
    invented ticker needs to know before they read anything else.
    """

    alerts: list[Alert] = []
    cards: list[Card] = []
    cost: str | None = None
    sources: list[Source] = []
    schema_version: str = "1"


# --- SSE events -------------------------------------------------------------
class StepEvent(Wire):
    """Progress, emitted as each tool is called and returns.

    `tool` and `phase` are carried alongside `text` so a client can render its own status
    without parsing an English sentence — the sentence is Streamlit's wording and should not
    become an interface.
    """

    type: Literal["step"]
    phase: Literal["call", "result"]
    tool: str
    text: str


class DoneEvent(Wire):
    type: Literal["done"]
    answer: str
    view: TurnView


class ErrorEvent(Wire):
    """A turn that failed. Always the last event, and never a raw traceback.

    `retryable` distinguishes "try again" from "top up your key", because "temporarily
    unavailable" sends a user to check their wifi when the real fix is billing.
    """

    type: Literal["error"]
    message: str
    retryable: bool = True


TurnEvent = Annotated[Union[StepEvent, DoneEvent, ErrorEvent], Field(discriminator="type")]


# --- request/response bodies ------------------------------------------------
class SessionResponse(Wire):
    thread_id: str


class ChatRequest(Wire):
    thread_id: str
    message: str


class ProfileResponse(Wire):
    profile_set: bool
    horizon_years: int | None = None
    risk_band: str | None = None
    horizon_band: str | None = None
    summary: str | None = None


class Fund(Wire):
    ticker: str
    name: str | None = None
    asset_class: str | None = None
    region: str | None = None
    sub_type: str | None = None
    ter: str | float | None = None
    size: float | None = None
    isin: str | None = None
    distribution: str | None = None
