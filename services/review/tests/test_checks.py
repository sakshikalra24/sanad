from decimal import Decimal as D

import pytest
from sanad_review.checks import Invoice, Line, Term, at_risk, check, ground
from sanad_review.documents import UnreadableDocument, read_text, split_clauses

RATE = Term("2.1", "Senior consultant days are charged at AED 3,500 per day.", D(3500))
CLAUSES = {"2.1": [RATE.quote]}


def invoice(quantity="40", price="3500", amount=None, subtotal=None, vat=None, total=None):
    amount = D(amount) if amount else D(quantity) * D(price)
    subtotal = D(subtotal) if subtotal else amount
    vat = D(vat) if vat else subtotal * D("0.05")
    line = Line(1, "Senior consultant days", D(quantity), D(price), amount)
    total = D(total) if total else subtotal + vat
    return Invoice("INV-1", None, "AED", [line], subtotal, vat, total)


def kinds(inv, term=RATE, duplicate=False):
    return {f.kind: f.amount for f in check(inv, {1: term}, duplicate)}


def test_correct_invoice_has_no_findings():
    assert kinds(invoice()) == {}


def test_overcharge_is_priced_exactly():
    assert kinds(invoice(price="4700")) == {"overcharge": D(48000)}


def test_paying_less_than_agreed_is_not_a_problem():
    assert kinds(invoice(price="3000")) == {}


def test_fractional_quantities_do_not_drift():
    assert kinds(invoice(quantity="0.1", price="3500.30")) == {"overcharge": D("0.03")}


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"amount": "150000"}, {"line_total": D(10000)}),
        ({"subtotal": "141000"}, {"subtotal": D(1000)}),
        ({"vat": "14000"}, {"vat": D(7000)}),
        ({"total": "150000"}, {"total": D(3000)}),
    ],
)
def test_arithmetic_mistakes(changes, expected):
    assert kinds(invoice(**changes)) == expected


def test_line_without_a_clause_is_reported():
    assert kinds(invoice(), term=None) == {"not_in_contract": D(140000)}


def test_duplicate_puts_the_whole_invoice_at_risk_but_never_more():
    inv = invoice(price="4700")
    findings = check(inv, {1: RATE}, True)
    assert at_risk(findings, inv.total) == inv.total


def match(**changes):
    return {"clause_ref": "2.1", "quote": RATE.quote, "agreed_rate": "3500", **changes}


def test_grounded_match_is_accepted_despite_spacing():
    assert ground(match(quote="senior  consultant days are charged at\nAED 3,500"), CLAUSES)


@pytest.mark.parametrize(
    "changes",
    [
        {"quote": "Senior consultant days are charged at AED 4,700 per day."},
        {"agreed_rate": "4700"},
        {"agreed_rate": "500"},  # Part of a figure is not the figure.
        {"agreed_rate": None},
        {"clause_ref": "9.9"},
        {"quote": ""},
    ],
)
def test_invented_terms_are_dropped(changes):
    assert ground(match(**changes), CLAUSES) is None


def test_clauses_keep_their_number_and_heading():
    clauses = split_clauses("PREAMBLE\n4. Fees\n4.1 Days cost AED 5.\n4.2 Hours cost\nAED 2.\n")
    assert [(c.ref, c.heading, c.text) for c in clauses] == [
        ("4.1", "Fees", "Days cost AED 5."),
        ("4.2", "Fees", "Hours cost AED 2."),
    ]


def test_a_wrapped_line_starting_with_a_number_is_not_a_clause():
    [clause] = split_clauses("4.2 Payment is due within\n30 days of receipt.")
    assert clause.text == "Payment is due within 30 days of receipt."


def test_unnumbered_contract_falls_back_to_paragraphs():
    assert [c.ref for c in split_clauses("One.\n\nTwo.")] == ["Paragraph 1", "Paragraph 2"]


@pytest.mark.parametrize("content", [b"%PDF-1.7 broken", b"\xff\xfe\xfa" * 20, b"   short  "])
def test_unreadable_files_explain_themselves(content):
    with pytest.raises(UnreadableDocument):
        read_text(content)
