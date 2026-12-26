"""The fixed workflow: read, check, re-read if doubtful, then decide."""

from dataclasses import dataclass, field
from datetime import date

from .checks import check_invoice, duplicate_key
from .config import Settings
from .reader import InvoiceReader, ReadError, Reading, to_images
from .schema import Invoice, Issue
from .store import Store

APPROVED = "approved"
NEEDS_REVIEW = "needs_review"
REJECTED = "rejected"


@dataclass
class Result:
    file_name: str
    status: str
    invoice: Invoice | None
    issues: list[Issue] = field(default_factory=list)
    readings: list[Reading] = field(default_factory=list)
    record_id: int | None = None

    @property
    def cost(self) -> float:
        return sum(reading.cost or 0 for reading in self.readings)

    @property
    def seconds(self) -> float:
        return sum(reading.seconds for reading in self.readings)


def read_and_check(
    data: bytes,
    file_name: str,
    reader: InvoiceReader,
    settings: Settings,
    escalate: bool = True,
    today: date | None = None,
) -> Result:
    """Reads with the cheap model. If a check fails, the stronger model takes a second look."""
    readings: list[Reading] = []
    try:
        images = to_images(data, file_name)
    except ReadError as error:
        issue = Issue(code="unreadable", message=str(error))
        return Result(file_name, NEEDS_REVIEW, None, [issue])

    models = [settings.fast_model] + ([settings.strong_model] if escalate else [])
    invoice: Invoice | None = None
    issues: list[Issue] = []
    for model in models:
        try:
            reading = reader.read(images, model)
        except ReadError as error:
            if invoice is None:
                issues = [Issue(code="unreadable", message=str(error))]
            continue
        readings.append(reading)
        invoice = reading.invoice
        issues = check_invoice(invoice, today)
        if not issues:
            break
    status = NEEDS_REVIEW if issues else APPROVED
    return Result(file_name, status, invoice, issues, readings)


def record(result: Result, store: Store) -> Result:
    """Checks for duplicates against everything seen before, then saves the result."""
    key = duplicate_key(result.invoice) if result.invoice else None
    earlier = store.find(key) if key else None
    if earlier:
        result.issues.append(
            Issue(code="duplicate", message=f"same supplier and number as {earlier}")
        )
        result.status = NEEDS_REVIEW
    result.record_id = store.save(result.file_name, key, result.status, result.invoice)
    return result
