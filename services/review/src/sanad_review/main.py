from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sanad_common import auth
from sanad_common.db import tenant_session
from sanad_common.web import create_app
from sqlalchemy import text

from . import agents, checks, retrieval
from .settings import aws, settings

app = create_app("Sanad review")
router = APIRouter(prefix="/api/review")
Editor = Annotated[auth.Principal, Depends(auth.require_role("owner", "approver"))]


class Clause(BaseModel):
    id: UUID
    ref: str
    heading: str
    text: str


class Contract(BaseModel):
    id: UUID
    title: str
    supplier_name: str
    supplier_email: str
    filename: str
    status: Literal["processing", "ready", "failed"]
    error: str | None
    created_at: datetime


class ContractDetail(Contract):
    clauses: list[Clause]


class InvoiceSummary(BaseModel):
    id: UUID
    contract_id: UUID
    supplier_name: str
    filename: str
    status: Literal["processing", "needs_review", "clean", "resolved", "failed"]
    error: str | None
    number: str | None
    invoice_date: date | None
    currency: str | None
    total: Decimal | None
    at_risk: Decimal
    warning: str | None
    created_at: datetime


class InvoiceLine(BaseModel):
    position: int
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    agreed_rate: Decimal | None


class Finding(BaseModel):
    id: UUID
    line_position: int | None
    kind: str
    title: str
    detail: str
    amount: Decimal
    quote: str | None
    clause_ref: str | None
    clause_heading: str | None
    clause_text: str | None
    status: Literal["open", "confirmed", "dismissed"]
    decided_by: str | None


class InvoiceDetail(InvoiceSummary):
    contract_title: str
    subtotal: Decimal | None
    vat: Decimal | None
    lines: list[InvoiceLine]
    findings: list[Finding]


class FindingDecision(BaseModel):
    status: Literal["confirmed", "dismissed"]


class Question(BaseModel):
    question: Annotated[str, Field(min_length=3, max_length=500)]


class Citation(BaseModel):
    clause_ref: str
    quote: str


class Answer(BaseModel):
    answered: bool
    answer: str
    citations: list[Citation]


async def receive(file: UploadFile) -> bytes:
    limit = settings().max_upload_bytes
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"Files can be up to {limit // 1_000_000} MB.")
    if not content:
        raise HTTPException(422, "This file is empty.")
    return content


def store(tenant_id: UUID, kind: str, record_id: UUID, content: bytes) -> None:
    """S3 then triggers the ingest Lambda, which queues the job."""
    aws("s3").put_object(
        Bucket=settings().uploads_bucket, Key=f"{tenant_id}/{kind}/{record_id}", Body=content
    )


@router.post("/contracts", status_code=202)
def upload_contract(
    user: Editor,
    title: Annotated[str, Form(min_length=1, max_length=200)],
    supplier_name: Annotated[str, Form(min_length=1, max_length=200)],
    supplier_email: Annotated[EmailStr, Form()],
    file: UploadFile,
    content: Annotated[bytes, Depends(receive)],
) -> dict[str, UUID]:
    contract_id = uuid4()
    with tenant_session(user.tenant_id) as s:
        s.execute(
            text("""
                INSERT INTO contracts
                    (id, tenant_id, title, supplier_name, supplier_email, filename, created_by)
                VALUES (:id, :t, :title, :name, :email, :file, :by)"""),
            {
                "id": contract_id,
                "t": user.tenant_id,
                "title": title,
                "name": supplier_name,
                "email": supplier_email,
                "file": file.filename or "contract",
                "by": user.email,
            },
        )
        # Inside the transaction: if the upload fails, no record is left waiting forever.
        store(user.tenant_id, "contracts", contract_id, content)
    return {"id": contract_id}


@router.get("/contracts")
def list_contracts(user: auth.CurrentUser) -> list[Contract]:
    with tenant_session(user.tenant_id) as s:
        rows = s.execute(text("SELECT * FROM contracts ORDER BY created_at DESC LIMIT 200"))
        return [Contract(**r) for r in rows.mappings()]


def find_contract(s, contract_id: UUID):
    row = s.execute(text("SELECT * FROM contracts WHERE id = :id"), {"id": contract_id})
    if (found := row.mappings().one_or_none()) is None:
        raise HTTPException(404, "There is no such contract.")
    return found


@router.get("/contracts/{contract_id}")
def get_contract(contract_id: UUID, user: auth.CurrentUser) -> ContractDetail:
    with tenant_session(user.tenant_id) as s:
        contract = find_contract(s, contract_id)
        clauses = s.execute(
            text(
                "SELECT id, ref, heading, text FROM clauses WHERE contract_id = :c"
                " ORDER BY position"
            ),
            {"c": contract_id},
        )
        return ContractDetail(**contract, clauses=[Clause(**r) for r in clauses.mappings()])


@router.post("/contracts/{contract_id}/questions")
def ask(contract_id: UUID, body: Question, user: auth.CurrentUser) -> Answer:
    with tenant_session(user.tenant_id) as s:
        if find_contract(s, contract_id)["status"] != "ready":
            raise HTTPException(409, "This contract is still being read. Try again in a moment.")
    gateway = agents.Gateway(user.tenant_id, uuid4())
    try:
        [vector] = gateway.embed([body.question])
        with tenant_session(user.tenant_id) as s:
            hits = retrieval.search(s, contract_id, body.question, vector, limit=6)
        out = agents.answer(gateway, body.question, [(h.ref, h.text) for h in hits])
    except agents.GatewayUnavailable as exc:
        raise HTTPException(503, "The AI service is busy. Try again in a minute.") from exc
    # Show only citations whose words are really in the clause, and no answer without one.
    citations = [
        Citation(clause_ref=c.clause_ref, quote=c.quote)
        for c in out.citations
        if c.quote.strip()
        and any(h.ref == c.clause_ref and checks.squash(c.quote) in checks.squash(h.text)
                for h in hits)
    ]  # fmt: skip
    if not out.answered or not citations:
        return Answer(answered=False, answer="", citations=[])
    return Answer(answered=True, answer=out.answer, citations=citations)


@router.post("/invoices", status_code=202)
def upload_invoice(
    user: Editor,
    contract_id: Annotated[UUID, Form()],
    file: UploadFile,
    content: Annotated[bytes, Depends(receive)],
) -> dict[str, UUID]:
    invoice_id = uuid4()
    with tenant_session(user.tenant_id) as s:
        if find_contract(s, contract_id)["status"] != "ready":
            raise HTTPException(409, "This contract is not ready to check invoices against.")
        s.execute(
            text("""
                INSERT INTO invoices (id, tenant_id, contract_id, filename, created_by)
                VALUES (:id, :t, :c, :file, :by)"""),
            {
                "id": invoice_id,
                "t": user.tenant_id,
                "c": contract_id,
                "file": file.filename or "invoice",
                "by": user.email,
            },
        )
        store(user.tenant_id, "invoices", invoice_id, content)
    return {"id": invoice_id}


INVOICES = """
    SELECT i.*, c.supplier_name, c.title AS contract_title
    FROM invoices i JOIN contracts c ON c.id = i.contract_id"""


@router.get("/invoices")
def list_invoices(user: auth.CurrentUser) -> list[InvoiceSummary]:
    with tenant_session(user.tenant_id) as s:
        rows = s.execute(text(INVOICES + " ORDER BY i.created_at DESC LIMIT 200"))
        return [InvoiceSummary(**r) for r in rows.mappings()]


@router.get("/invoices/{invoice_id}")
def get_invoice(invoice_id: UUID, user: auth.CurrentUser) -> InvoiceDetail:
    with tenant_session(user.tenant_id) as s:
        invoice = (
            s.execute(text(INVOICES + " WHERE i.id = :id"), {"id": invoice_id})
            .mappings()
            .one_or_none()
        )
        if invoice is None:
            raise HTTPException(404, "There is no such invoice.")
        lines = s.execute(
            text("SELECT * FROM invoice_lines WHERE invoice_id = :id ORDER BY position"),
            {"id": invoice_id},
        ).mappings()
        findings = s.execute(
            text("""
                SELECT f.*, c.ref AS clause_ref, c.heading AS clause_heading,
                    c.text AS clause_text
                FROM findings f LEFT JOIN clauses c ON c.id = f.clause_id
                WHERE f.invoice_id = :id ORDER BY f.amount DESC, f.line_position"""),
            {"id": invoice_id},
        ).mappings()
        return InvoiceDetail(
            **invoice,
            lines=[InvoiceLine(**r) for r in lines],
            findings=[Finding(**r) for r in findings],
        )


@router.post("/findings/{finding_id}/decision")
def decide(finding_id: UUID, body: FindingDecision, user: Editor) -> InvoiceDetail:
    with tenant_session(user.tenant_id) as s:
        # Lock the invoice first, so two last decisions made together still resolve it.
        invoice_id = s.execute(
            text("""
                SELECT id FROM invoices WHERE id =
                    (SELECT invoice_id FROM findings WHERE id = :f) FOR UPDATE"""),
            {"f": finding_id},
        ).scalar()
        if invoice_id is None:
            raise HTTPException(404, "There is no such finding.")
        s.execute(
            text("""
                UPDATE findings SET status = :s, decided_by = :by, decided_at = now()
                WHERE id = :f"""),
            {"s": body.status, "by": user.email, "f": finding_id},
        )
        s.execute(
            text("""
                UPDATE invoices SET
                    at_risk = least(total, (SELECT coalesce(sum(amount), 0) FROM findings
                        WHERE invoice_id = :i AND status <> 'dismissed')),
                    status = CASE WHEN EXISTS (SELECT 1 FROM findings
                        WHERE invoice_id = :i AND status = 'open')
                        THEN 'needs_review' ELSE 'resolved' END
                WHERE id = :i"""),
            {"i": invoice_id},
        )
    return get_invoice(invoice_id, user)


app.include_router(router)
