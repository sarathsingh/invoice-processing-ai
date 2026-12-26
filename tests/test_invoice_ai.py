"""These tests use a fake reader, so they need no API key and cost nothing."""

import io
from datetime import date

import pytest
from openpyxl import load_workbook
from PIL import Image

from invoice_ai.checks import check_invoice
from invoice_ai.config import Settings
from invoice_ai.export import to_excel
from invoice_ai.pipeline import APPROVED, NEEDS_REVIEW, REJECTED, Result, read_and_check, record
from invoice_ai.reader import ReadError, Reading
from invoice_ai.schema import Invoice, LineItem
from invoice_ai.store import Store

TODAY = date(2026, 12, 26)
SETTINGS = Settings(None, "unused", "fast", "strong")


def make(**changes) -> Invoice:
    values = {
        "supplier_name": "Bluepeak Office Supplies",
        "invoice_number": "BL-100",
        "invoice_date": "2026-03-02",
        "due_date": "2026-04-01",
        "currency": "INR",
        "line_items": [
            LineItem(description="Paper", quantity=3, unit_price=10.1, amount=30.3),
            LineItem(description="Chair", quantity=1, unit_price=69.7, amount=69.7),
        ],
        "subtotal": 100.0,
        "tax_rate_percent": 18,
        "tax_amount": 18.0,
        "total": 118.0,
        "uncertain_fields": [],
    }
    return Invoice(**(values | changes))


def picture() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(buffer, format="PNG")
    return buffer.getvalue()


class FakeReader:
    def __init__(self, answers: dict):
        self.answers = answers
        self.calls = []

    def read(self, images, model):
        self.calls.append(model)
        answer = self.answers[model]
        if isinstance(answer, Exception):
            raise answer
        return Reading(answer, model, 1.0, 10, 10, 0.001)


def process(reader, name="a.png", data=None):
    return read_and_check(data or picture(), name, reader, SETTINGS, today=TODAY)


def test_consistent_invoice_has_no_issues():
    assert check_invoice(make(), TODAY) == []


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"total": 128.0}, "total_mismatch"),
        ({"tax_amount": 10.0, "total": 110.0}, "tax_mismatch"),
        ({"subtotal": 90.0, "tax_amount": 16.2, "total": 106.2}, "subtotal_mismatch"),
        ({"invoice_number": " "}, "missing_field"),
        ({"due_date": "2026-02-01"}, "date_order"),
        ({"invoice_date": "2027-01-05", "due_date": None}, "future_date"),
        ({"invoice_date": "31/02/2026"}, "bad_date"),
        ({"uncertain_fields": ["total"]}, "unsure"),
    ],
)
def test_each_problem_is_reported(changes, code):
    assert [issue.code for issue in check_invoice(make(**changes), TODAY)] == [code]


def test_wrong_line_amount_is_reported():
    lines = [LineItem(description="Paper", quantity=3, unit_price=10, amount=100)]
    assert [i.code for i in check_invoice(make(line_items=lines), TODAY)] == ["line_math"]


def test_clean_invoice_uses_only_the_cheap_model():
    reader = FakeReader({"fast": make(), "strong": make()})
    assert process(reader).status == APPROVED
    assert reader.calls == ["fast"]


def test_second_read_fixes_a_misread_total():
    result = process(FakeReader({"fast": make(total=1180.0), "strong": make()}))
    assert result.status == APPROVED
    assert result.invoice.total == 118.0


def test_failed_second_read_keeps_first_answer_for_review():
    result = process(FakeReader({"fast": make(total=1.0), "strong": ReadError("busy")}))
    assert result.status == NEEDS_REVIEW
    assert result.invoice.total == 1.0
    assert [issue.code for issue in result.issues] == ["total_mismatch"]


def test_broken_file_goes_to_review_without_a_model_call():
    reader = FakeReader({})
    result = process(reader, "bad.pdf", b"not a pdf")
    assert result.status == NEEDS_REVIEW
    assert result.issues[0].code == "unreadable"
    assert reader.calls == []


def test_duplicate_ignores_formatting_but_not_rejected_invoices():
    store = Store()
    first = record(Result("first.pdf", APPROVED, make()), store)
    again = make(supplier_name="BLUEPEAK office supplies", invoice_number="bl 100")
    second = record(Result("second.pdf", APPROVED, again), store)
    assert first.status == APPROVED
    assert second.status == NEEDS_REVIEW
    assert "first.pdf" in second.issues[0].message

    store.update(first.record_id, "bluepeakofficesupplies|bl100", REJECTED, first.invoice)
    store.update(second.record_id, "bluepeakofficesupplies|bl100", REJECTED, second.invoice)
    assert record(Result("third.pdf", APPROVED, make()), store).status == APPROVED


def test_invoice_text_cannot_become_an_excel_formula():
    invoice = make(supplier_name='=HYPERLINK("http://example.com")')
    sheet = load_workbook(io.BytesIO(to_excel([Result("a.pdf", APPROVED, invoice)])))["Invoices"]
    assert sheet["C2"].data_type == "s"
    assert sheet["K2"].value == 118.0
