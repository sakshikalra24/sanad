"""Processes uploaded documents from the queue. Runs from the same image as the API.

SQS can deliver a message more than once, so each job checks that its record is still
'processing', saves all its results in one transaction, and uses gateway calls that ignore repeats.
"""

import json
import logging
import signal
from pathlib import Path
from uuid import UUID

from sanad_common.db import tenant_session
from sanad_common.web import configure_logging
from sqlalchemy import text

from . import agents, checks, retrieval
from .documents import UnreadableDocument, read_text, split_clauses
from .settings import aws, settings

log = logging.getLogger("worker")
MAX_DELIVERIES = 3  # Matches the queue's redrive policy.
HEARTBEAT = Path("/tmp/worker-alive")  # noqa: S108 - read by the liveness probe


def download(key: str) -> bytes:
    return aws("s3").get_object(Bucket=settings().uploads_bucket, Key=key)["Body"].read()


def fail(table: str, tenant_id: UUID, record_id: UUID, message: str) -> None:
    with tenant_session(tenant_id) as s:
        s.execute(
            text(
                f"UPDATE {table} SET status = 'failed', error = :e"  # noqa: S608
                " WHERE id = :id AND status = 'processing'"
            ),
            {"e": message, "id": record_id},
        )


def process_contract(tenant_id: UUID, contract_id: UUID, content: bytes) -> None:
    clauses = split_clauses(read_text(content))
    gateway = agents.Gateway(tenant_id, contract_id)
    vectors = []
    for i in range(0, len(clauses), 100):
        vectors += gateway.embed([f"{c.heading}\n{c.text}" for c in clauses[i : i + 100]])
    with tenant_session(tenant_id) as s:
        row = s.execute(
            text("SELECT status FROM contracts WHERE id = :id FOR UPDATE"), {"id": contract_id}
        ).one_or_none()
        if row is None or row.status != "processing":
            return
        s.execute(
            text("""
                INSERT INTO clauses
                    (tenant_id, contract_id, position, ref, heading, text, embedding)
                VALUES (:t, :c, :p, :ref, :heading, :text, CAST(:v AS vector))"""),
            [
                {
                    "t": tenant_id,
                    "c": contract_id,
                    "p": position,
                    "ref": clause.ref,
                    "heading": clause.heading,
                    "text": clause.text,
                    "v": str(vector),
                }
                for position, (clause, vector) in enumerate(zip(clauses, vectors, strict=True), 1)
            ],
        )
        s.execute(text("UPDATE contracts SET status = 'ready' WHERE id = :id"), {"id": contract_id})


def process_invoice(tenant_id: UUID, invoice_id: UUID, content: bytes) -> None:
    with tenant_session(tenant_id) as s:
        job = s.execute(
            text("""
                SELECT i.status, i.contract_id, c.supplier_name, c.supplier_email
                FROM invoices i JOIN contracts c ON c.id = i.contract_id WHERE i.id = :id"""),
            {"id": invoice_id},
        ).one_or_none()
    if job is None or job.status != "processing":
        return

    document = read_text(content)
    gateway = agents.Gateway(tenant_id, invoice_id)
    invoice = agents.read_invoice(gateway, document)

    vectors = gateway.embed([line.description for line in invoice.lines])
    with tenant_session(tenant_id) as s:
        hits = {
            hit.id: hit
            for line, vector in zip(invoice.lines, vectors, strict=True)
            for hit in retrieval.search(s, job.contract_id, line.description, vector)
        }
        duplicate = s.execute(
            text("""
                SELECT EXISTS (SELECT 1 FROM invoices
                    WHERE contract_id = :c AND lower(number) = lower(:n) AND id <> :id)"""),
            {"c": job.contract_id, "n": invoice.number, "id": invoice_id},
        ).scalar_one()

    by_ref: dict[str, list[retrieval.Hit]] = {}
    for hit in hits.values():
        by_ref.setdefault(hit.ref, []).append(hit)
    texts = {ref: [h.text for h in group] for ref, group in by_ref.items()}
    terms: dict[int, checks.Term | None] = {}
    for match in agents.match_terms(gateway, invoice, [(h.ref, h.text) for h in hits.values()]):
        terms[match["line"]] = term = checks.ground(match, texts)
        if term is None:
            log.warning("ungrounded match dropped", extra={"fields": {"invoice": invoice_id}})
    findings = checks.check(invoice, terms, duplicate)

    if findings:
        plan = {
            "invoice_number": invoice.number,
            "supplier_name": job.supplier_name,
            "supplier_email": job.supplier_email,
            "findings": [{"title": f.title, "detail": f.detail} for f in findings],
        }
        for action in agents.plan_actions(gateway, document, plan):
            arguments = action.model_dump(exclude={"tool"})
            gateway.use_tool(action.tool, arguments, {"supplier_email": job.supplier_email})

    save_invoice(tenant_id, invoice_id, invoice, terms, findings, by_ref, gateway.flags)


def save_invoice(tenant_id, invoice_id, invoice, terms, findings, by_ref, flags) -> None:
    needs_review = bool(findings or flags)
    with tenant_session(tenant_id) as s:
        updated = s.execute(
            text("""
                UPDATE invoices SET status = :status, number = :number, invoice_date = :date,
                    currency = :currency, subtotal = :subtotal, vat = :vat, total = :total,
                    at_risk = :at_risk, warning = :warning, processed_at = now()
                WHERE id = :id AND status = 'processing'"""),
            {
                "id": invoice_id,
                "status": "needs_review" if needs_review else "clean",
                "number": invoice.number,
                "date": invoice.date,
                "currency": invoice.currency,
                "subtotal": invoice.subtotal,
                "vat": invoice.vat,
                "total": invoice.total,
                "at_risk": checks.at_risk(findings, invoice.total),
                "warning": f"This file {'; '.join(flags)}." if flags else None,
            },
        )
        if updated.rowcount == 0:
            return
        s.execute(
            text("""
                INSERT INTO invoice_lines (tenant_id, invoice_id, position, description,
                    quantity, unit_price, amount, agreed_rate)
                VALUES (:t, :i, :p, :d, :q, :u, :a, :r)"""),
            [
                {
                    "t": tenant_id,
                    "i": invoice_id,
                    "p": line.position,
                    "d": line.description,
                    "q": line.quantity,
                    "u": line.unit_price,
                    "a": line.amount,
                    "r": term.rate if (term := terms.get(line.position)) else None,
                }
                for line in invoice.lines
            ],
        )
        for f in findings:
            clause = None
            if f.term:
                same = [h for h in by_ref[f.term.ref] if checks.squash(f.term.quote)
                        in checks.squash(h.text)]  # fmt: skip
                clause = same[0].id
            s.execute(
                text("""
                    INSERT INTO findings (tenant_id, invoice_id, line_position, kind, title,
                        detail, amount, clause_id, quote)
                    VALUES (:t, :i, :line, :kind, :title, :detail, :amount, :clause, :quote)"""),
                {
                    "t": tenant_id,
                    "i": invoice_id,
                    "line": f.line,
                    "kind": f.kind,
                    "title": f.title,
                    "detail": f.detail,
                    "amount": f.amount,
                    "clause": clause,
                    "quote": f.term.quote if f.term else None,
                },
            )


JOBS = {"contracts": process_contract, "invoices": process_invoice}


def handle(body: str, deliveries: int) -> bool:
    """Returns True when the message is finished with, False to have it delivered again."""
    job = json.loads(body)
    kind, tenant_id, record_id = job["kind"], UUID(job["tenant_id"]), UUID(job["record_id"])
    fields = {"kind": kind, "record_id": record_id, "tenant_id": tenant_id, "attempt": deliveries}
    try:
        if job.get("rejected"):
            raise UnreadableDocument(job["rejected"])
        JOBS[kind](tenant_id, record_id, download(job["key"]))
    except UnreadableDocument as exc:
        fail(kind, tenant_id, record_id, str(exc))
        log.info("document rejected", extra={"fields": {**fields, "reason": str(exc)}})
    except Exception:
        log.exception("job failed", extra={"fields": fields})
        if deliveries >= MAX_DELIVERIES:
            message = "We could not process this file after several tries. Upload it again later."
            fail(kind, tenant_id, record_id, message)
        return False  # The queue retries it, then moves it to the dead-letter queue.
    else:
        log.info("job done", extra={"fields": fields})
    return True


def main() -> None:
    configure_logging()
    running = True

    def stop(*_: object) -> None:
        nonlocal running
        running = False  # Finish the current job, then exit.

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    queue = settings().jobs_queue_url
    while running:
        HEARTBEAT.touch()
        reply = aws("sqs").receive_message(
            QueueUrl=queue,
            MaxNumberOfMessages=1,
            WaitTimeSeconds=5,
            MessageSystemAttributeNames=["ApproximateReceiveCount"],
        )
        for message in reply.get("Messages", []):
            deliveries = int(message["Attributes"]["ApproximateReceiveCount"])
            if handle(message["Body"], deliveries):
                aws("sqs").delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])


if __name__ == "__main__":
    main()
