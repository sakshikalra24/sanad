"""The arithmetic and the comparisons. No model is involved: same input, same findings.

A model reads the documents. This module decides what is wrong and how much it is worth.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

CENT = Decimal("0.01")
VAT_RATE = Decimal("0.05")  # UAE standard rate


@dataclass(frozen=True)
class Line:
    position: int
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


@dataclass(frozen=True)
class Invoice:
    number: str
    date: date | None
    currency: str
    lines: list[Line]
    subtotal: Decimal
    vat: Decimal
    total: Decimal


@dataclass(frozen=True)
class Term:
    """What the contract says about one invoice line, after `ground` has verified it."""

    ref: str
    quote: str
    rate: Decimal


@dataclass(frozen=True)
class Finding:
    kind: str
    title: str
    detail: str
    amount: Decimal
    line: int | None = None
    term: Term | None = field(default=None)


def money(value: Decimal, currency: str) -> str:
    return f"{currency} {value:,.2f}".removesuffix(".00")


def plain(value: Decimal) -> str:
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def ground(match: dict, clauses: dict[str, list[str]]) -> Term | None:
    """Accept a model's reading only if its quote is really in that clause and contains the rate."""
    quote = str(match.get("quote") or "")
    ref = str(match.get("clause_ref") or "")
    try:
        rate = Decimal(str(match.get("agreed_rate")).replace(",", ""))
    except InvalidOperation:
        return None
    if not quote.strip() or not any(squash(quote) in squash(t) for t in clauses.get(ref, [])):
        return None
    figures = {Decimal(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", quote)}
    return Term(ref, quote.strip(), rate) if rate > 0 and rate in figures else None


def check(invoice: Invoice, terms: dict[int, Term | None], duplicate: bool) -> list[Finding]:
    """`terms` maps line position to its verified term, or None if the contract has no match."""
    cur, found = invoice.currency, []

    if duplicate:
        found.append(
            Finding(
                "duplicate",
                "Already billed",
                f"Invoice {invoice.number} from this supplier was uploaded before.",
                invoice.total,
            )
        )

    for line in invoice.lines:
        term = terms.get(line.position)
        if term is None:
            found.append(
                Finding(
                    "not_in_contract",
                    "Not covered by the contract",
                    f"No clause sets a price for “{line.description}” ({money(line.amount, cur)}).",
                    line.amount,
                    line.position,
                )
            )
        elif line.unit_price > term.rate:
            extra = ((line.unit_price - term.rate) * line.quantity).quantize(CENT)
            found.append(
                Finding(
                    "overcharge",
                    "Charged above the agreed rate",
                    f"“{line.description}” is billed at {money(line.unit_price, cur)}."
                    f" Clause {term.ref} agrees {money(term.rate, cur)}, so"
                    f" {plain(line.quantity)} units cost {money(extra, cur)} too much.",
                    extra,
                    line.position,
                    term,
                )
            )
        expected = (line.quantity * line.unit_price).quantize(CENT)
        if abs(expected - line.amount) > CENT:
            found.append(
                Finding(
                    "line_total",
                    "Line does not add up",
                    f"“{line.description}”: {plain(line.quantity)} ×"
                    f" {money(line.unit_price, cur)} is {money(expected, cur)},"
                    f" not {money(line.amount, cur)}.",
                    max(line.amount - expected, Decimal(0)),
                    line.position,
                )
            )

    lines_total = sum((line.amount for line in invoice.lines), Decimal(0))
    if abs(lines_total - invoice.subtotal) > CENT:
        found.append(
            Finding(
                "subtotal",
                "Subtotal does not match the lines",
                f"The lines add up to {money(lines_total, cur)}, but the subtotal is"
                f" {money(invoice.subtotal, cur)}.",
                max(invoice.subtotal - lines_total, Decimal(0)),
            )
        )
    vat = (invoice.subtotal * VAT_RATE).quantize(CENT)
    # Suppliers may round VAT per line, so allow a cent for each.
    if abs(vat - invoice.vat) > CENT * max(len(invoice.lines), 1):
        found.append(
            Finding(
                "vat",
                "VAT is not 5%",
                f"5% of {money(invoice.subtotal, cur)} is {money(vat, cur)}, but the invoice"
                f" charges {money(invoice.vat, cur)}. Zero-rated items may explain this.",
                max(invoice.vat - vat, Decimal(0)),
            )
        )
    if abs(invoice.subtotal + invoice.vat - invoice.total) > CENT:
        right = invoice.subtotal + invoice.vat
        found.append(
            Finding(
                "total",
                "Total does not add up",
                f"Subtotal plus VAT is {money(right, cur)}, but the total is"
                f" {money(invoice.total, cur)}.",
                max(invoice.total - right, Decimal(0)),
            )
        )
    return found


def at_risk(findings: list[Finding], total: Decimal) -> Decimal:
    """Findings can overlap, so never claim more than the invoice is worth."""
    return min(sum((f.amount for f in findings), Decimal(0)), total)
