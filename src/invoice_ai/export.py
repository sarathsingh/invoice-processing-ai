"""Writes results to an Excel workbook."""

import io

from openpyxl import Workbook
from openpyxl.styles import Font

from .pipeline import Result

HEADER_FIELDS = (
    "supplier_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "tax_rate_percent",
    "tax_amount",
    "total",
)


def _add_rows(sheet, headings: list[str], rows: list[list]) -> None:
    sheet.append([heading.replace("_", " ").capitalize() for heading in headings])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            # Text from an invoice must never run as a spreadsheet formula.
            if isinstance(cell.value, str):
                cell.data_type = "s"
    for column in sheet.columns:
        width = max(len(str(cell.value or "")) for cell in column)
        sheet.column_dimensions[column[0].column_letter].width = min(width + 2, 60)
    sheet.freeze_panes = "A2"


def to_excel(results: list[Result]) -> bytes:
    invoices, lines, issues = [], [], []
    for result in results:
        values = [
            getattr(result.invoice, name) if result.invoice else None for name in HEADER_FIELDS
        ]
        invoices.append([result.file_name, result.status, *values])
        for item in result.invoice.line_items if result.invoice else []:
            lines.append(
                [
                    result.file_name,
                    item.description,
                    item.quantity,
                    item.unit_price,
                    item.amount,
                ]
            )
        issues += [[result.file_name, issue.code, issue.message] for issue in result.issues]

    book = Workbook()
    _add_rows(book.active, ["file", "status", *HEADER_FIELDS], invoices)
    book.active.title = "Invoices"
    _add_rows(
        book.create_sheet("Line items"),
        ["file", "description", "quantity", "unit_price", "amount"],
        lines,
    )
    _add_rows(book.create_sheet("Issues"), ["file", "check", "detail"], issues)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
