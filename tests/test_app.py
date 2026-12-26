"""Runs the real screen without a browser or a model."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest
from test_invoice_ai import make, picture

from invoice_ai.checks import check_invoice, duplicate_key
from invoice_ai.pipeline import APPROVED, NEEDS_REVIEW, REJECTED, Result
from invoice_ai.store import Store

APP = Path(__file__).parent.parent / "app.py"


@pytest.fixture
def screen(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "")
    original = Store.__init__
    monkeypatch.setattr(Store, "__init__", lambda self, path: original(self, tmp_path / "t.db"))
    invoice = make(total=128.0)
    result = Result("a.png", NEEDS_REVIEW, invoice, check_invoice(invoice))
    result.record_id = Store("unused").save("a.png", duplicate_key(invoice), NEEDS_REVIEW, invoice)
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.session_state["results"] = [result]
    app.session_state["files"] = {result.record_id: picture()}
    app.run()
    assert not app.exception
    return app


def click(app, label):
    next(button for button in app.button if button.label == label).click().run()
    assert not app.exception
    return app.session_state["results"][0]


def test_approve_needs_confirmation_while_a_warning_remains(screen):
    assert click(screen, "Approve").status == NEEDS_REVIEW
    screen.checkbox[0].check()
    assert click(screen, "Approve").status == APPROVED


def test_correcting_the_value_allows_approval(screen):
    next(box for box in screen.number_input if box.label == "Total").set_value(118.0)
    result = click(screen, "Approve")
    assert (result.status, result.invoice.total, result.issues) == (APPROVED, 118.0, [])


def test_reject(screen):
    assert click(screen, "Reject").status == REJECTED
