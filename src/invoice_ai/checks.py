"""Rules in ordinary code. The model reads the invoice; these rules judge it."""

import re
from datetime import date
from decimal import Decimal

from .schema import Invoice, Issue

TOLERANCE = Decimal("0.02")
REQUIRED = (
    "supplier_name",
    "invoice_number",
    "invoice_date",
    "currency",
    "subtotal",
    "total",
)


def money(value: float) -> Decimal:
    return Decimal(str(value))


def differs(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) > TOLERANCE


def duplicate_key(invoice: Invoice) -> str | None:
    """Same supplier and number, ignoring case, spaces and punctuation."""
    if not invoice.supplier_name or not invoice.invoice_number:
        return None

    def clean(text: str) -> str:
        return re.sub(r"[\W_]+", "", text.casefold())

    return f"{clean(invoice.supplier_name)}|{clean(invoice.invoice_number)}"


def _parse_date(value: str | None, field: str, issues: list[Issue]) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        issues.append(Issue(code="bad_date", message=f"{field} is not a valid date: {value}"))
        return None


def check_invoice(invoice: Invoice, today: date | None = None) -> list[Issue]:
    today = today or date.today()
    issues: list[Issue] = []

    for field in REQUIRED:
        value = getattr(invoice, field)
        if value is None or (isinstance(value, str) and not value.strip()):
            issues.append(
                Issue(code="missing_field", message=f"{field.replace('_', ' ')} is missing")
            )
    if not invoice.line_items:
        issues.append(Issue(code="missing_field", message="no line items were found"))

    for number, item in enumerate(invoice.line_items, start=1):
        if item.amount is None:
            issues.append(Issue(code="missing_field", message=f"line {number} has no amount"))
        elif item.quantity is not None and item.unit_price is not None:
            expected = money(item.quantity) * money(item.unit_price)
            if differs(expected, money(item.amount)):
                issues.append(
                    Issue(
                        code="line_math",
                        message=f"line {number}: {item.quantity:g} x {item.unit_price:,.2f} is "
                        f"{expected:,.2f}, but the invoice says {item.amount:,.2f}",
                    )
                )

    amounts = [item.amount for item in invoice.line_items]
    if invoice.subtotal is not None and amounts and None not in amounts:
        line_sum = sum((money(a) for a in amounts), Decimal(0))
        if differs(line_sum, money(invoice.subtotal)):
            issues.append(
                Issue(
                    code="subtotal_mismatch",
                    message=f"lines add up to {line_sum:,.2f}, but the subtotal says "
                    f"{invoice.subtotal:,.2f}",
                )
            )

    if None not in (invoice.subtotal, invoice.tax_rate_percent, invoice.tax_amount):
        expected = money(invoice.subtotal) * money(invoice.tax_rate_percent) / 100
        if differs(expected, money(invoice.tax_amount)):
            issues.append(
                Issue(
                    code="tax_mismatch",
                    message=f"{invoice.tax_rate_percent:g}% tax should be {expected:,.2f}, but the "
                    f"invoice says {invoice.tax_amount:,.2f}",
                )
            )

    if invoice.subtotal is not None and invoice.total is not None:
        expected = money(invoice.subtotal) + money(invoice.tax_amount or 0)
        if differs(expected, money(invoice.total)):
            issues.append(
                Issue(
                    code="total_mismatch",
                    message=f"subtotal plus tax is {expected:,.2f}, but the total says "
                    f"{invoice.total:,.2f}",
                )
            )

    issued = _parse_date(invoice.invoice_date, "invoice date", issues)
    due = _parse_date(invoice.due_date, "due date", issues)
    if issued and issued > today:
        issues.append(Issue(code="future_date", message=f"invoice date {issued} is in the future"))
    if issued and due and due < issued:
        issues.append(
            Issue(code="date_order", message=f"due date {due} is before invoice date {issued}")
        )

    if invoice.uncertain_fields:
        issues.append(
            Issue(code="unsure", message="hard to read: " + ", ".join(invoice.uncertain_fields))
        )
    return issues
