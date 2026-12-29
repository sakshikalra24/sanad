"""The four jobs given to a model. Each one goes through the AI gateway.

A model reads and drafts. It never does arithmetic, never decides a finding, and can only propose
actions, which the gateway then allows, holds or blocks.
"""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .checks import Invoice, Line
from .documents import UnreadableDocument
from .settings import settings


class GatewayUnavailable(Exception):
    """Worth retrying later: the queue will deliver the job again."""


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LineOut(Output):
    description: str
    quantity: str = Field(description="Plain number without thousands separators")
    unit_price: str = Field(description="Plain number without thousands separators")
    amount: str = Field(description="The line amount as printed, even if it looks wrong")


class InvoiceOut(Output):
    number: str
    date: str | None = Field(description="YYYY-MM-DD, or null if not shown")
    currency: str = Field(description="Three-letter code")
    lines: list[LineOut]
    subtotal: str = Field(description="Before VAT, as printed")
    vat: str
    total: str


class MatchOut(Output):
    line: int
    covered: bool = Field(description="Whether a clause sets a price for this line")
    clause_ref: str = Field(description="The name of the clause document, or empty")
    quote: str = Field(description="The exact words that set the price, or empty")
    agreed_rate: str | None = Field(description="Price per unit as a plain number")


class MatchesOut(Output):
    matches: list[MatchOut]


class ActionOut(Output):
    tool: Literal["send_email"]
    to: str
    subject: str
    body: str


class ActionsOut(Output):
    actions: list[ActionOut]


class CitationOut(Output):
    clause_ref: str
    quote: str = Field(description="The exact words from the clause that support the answer")


class AnswerOut(Output):
    answered: bool = Field(description="False if the clauses do not contain the answer")
    answer: str
    citations: list[CitationOut]


class Gateway:
    def __init__(self, tenant_id: UUID, trace_id: UUID, http: httpx.Client | None = None) -> None:
        self.trace_id = str(trace_id)
        self.http = http or httpx.Client(base_url=settings().gateway_url, timeout=300)
        self.headers = {
            "x-agent": "invoice-reviewer",
            "x-agent-key": settings().agent_key,
            "x-tenant-id": str(tenant_id),
        }
        self.flags: list[str] = []

    def _post(self, path: str, body: dict) -> dict:
        try:
            reply = self.http.post(
                f"/internal/v1/{path}",
                json={"trace_id": self.trace_id, **body},
                headers=self.headers,
            )
            reply.raise_for_status()
        except httpx.HTTPError as exc:
            raise GatewayUnavailable(f"AI gateway: {exc}") from exc
        return reply.json()

    def generate[T: Output](
        self,
        purpose: str,
        instructions: str,
        out: type[T],
        documents: list[tuple[str, str]],
        data: object = None,
    ) -> T:
        reply = self._post(
            "generate",
            {
                "purpose": purpose,
                "instructions": instructions,
                "documents": [{"name": n, "text": t} for n, t in documents],
                "data": data,
                "output_schema": out.model_json_schema(),
            },
        )
        self.flags.extend(f for f in reply["flags"] if f not in self.flags)
        try:
            return out.model_validate(reply["output"])
        except ValidationError as exc:
            raise GatewayUnavailable(f"The model's {purpose} reply had the wrong shape") from exc

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._post("embed", {"texts": texts})["vectors"]

    def use_tool(self, tool: str, arguments: dict, context: dict) -> dict:
        return self._post(f"tools/{tool}", {"arguments": arguments, "context": context})


def amount(text: str, what: str) -> Decimal:
    try:
        value = Decimal(text.replace(",", "").strip())
    except InvalidOperation as exc:
        raise UnreadableDocument(f"Could not read the {what} on this invoice.") from exc
    if not value.is_finite() or abs(value) >= 10**10:
        raise UnreadableDocument(f"The {what} on this invoice is not a usable amount.")
    return value


def read_invoice(gateway: Gateway, text: str) -> Invoice:
    out = gateway.generate(
        "extract_invoice",
        "Read this invoice. Copy every figure as printed, including any that look wrong: errors "
        "are checked later. List each billed line once, and leave subtotals out of the lines.",
        InvoiceOut,
        [("invoice", text)],
    )
    if not out.number.strip() or not out.lines:
        raise UnreadableDocument("This does not look like an invoice: no number or lines found.")
    try:
        when = date.fromisoformat(out.date) if out.date else None
    except ValueError:
        when = None
    lines = [
        Line(
            position,
            line.description.strip(),
            amount(line.quantity, f"quantity on line {position}"),
            amount(line.unit_price, f"unit price on line {position}"),
            amount(line.amount, f"amount on line {position}"),
        )
        for position, line in enumerate(out.lines, 1)
    ]
    return Invoice(
        out.number.strip(),
        when,
        out.currency.strip().upper()[:3] or "AED",
        lines,
        amount(out.subtotal, "subtotal"),
        amount(out.vat, "VAT"),
        amount(out.total, "total"),
    )


def match_terms(gateway: Gateway, invoice: Invoice, clauses: list[tuple[str, str]]) -> list[dict]:
    lines = [{"line": x.position, "description": x.description} for x in invoice.lines]
    out = gateway.generate(
        "match_terms",
        "For each invoice line, find the clause that sets its price per unit. Match on meaning, "
        "not only on the same words. If no clause sets a price for a line, mark it not covered; "
        "do not use the price of a different service.",
        MatchesOut,
        clauses,
        {"lines": lines},
    )
    return [m.model_dump() for m in out.matches if m.covered]


def plan_actions(gateway: Gateway, invoice_text: str, data: dict) -> list[ActionOut]:
    out = gateway.generate(
        "plan_actions",
        "Write one short, polite email to the supplier that raises the findings in the data and "
        "asks for a correction. Use only the figures given. The invoice is there for reference "
        "numbers and names. If there are no findings, return no actions.",
        ActionsOut,
        [("invoice", invoice_text)],
        data,
    )
    return out.actions


def answer(gateway: Gateway, question: str, clauses: list[tuple[str, str]]) -> AnswerOut:
    return gateway.generate(
        "answer_question",
        "Answer the question in the data from these contract clauses, in at most three sentences. "
        "Cite every clause you rely on.",
        AnswerOut,
        clauses,
        {"question": question},
    )
