"""Creates fictional invoices plus an answer key. Every company here is invented."""

import io
import json
import random
from datetime import date, timedelta
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

OUT = Path(__file__).parent.parent / "samples"
RNG = random.Random(7)

SUPPLIERS = [
    ("Bluepeak Office Supplies", "INR", 18, "classic"),
    ("Northwind Harbour Logistics", "USD", 8, "modern"),
    ("Falkenried Werkzeuge GmbH", "EUR", 19, "european"),
    ("Tamarind Lane Catering", "SGD", 9, "classic"),
    ("Copperfield & Rye Ltd", "GBP", 20, "modern"),
]
PRODUCTS = [
    ("A4 paper, box of 5 reams", 24.50),
    ("Ergonomic desk chair", 189.00),
    ("Wireless keyboard", 45.75),
    ("Pallet delivery, zone 2", 132.40),
    ("Cordless drill set", 96.90),
    ("Team lunch, per person", 18.25),
    ("Monthly equipment rental", 310.00),
    ("Safety gloves, pair", 7.35),
    ("Label printer", 158.60),
    ("Storage crate, 60 litre", 21.15),
]


def make_invoice(index: int, supplier: tuple) -> dict:
    name, currency, tax_rate, layout = supplier
    issued = date(2026, 3, 2) + timedelta(days=index * 9)
    lines = []
    for description, price in RNG.sample(PRODUCTS, RNG.randint(2, 5)):
        quantity = RNG.randint(1, 24)
        lines.append(
            {
                "description": description,
                "quantity": quantity,
                "unit_price": price,
                "amount": round(quantity * price, 2),
            }
        )
    subtotal = round(sum(line["amount"] for line in lines), 2)
    tax = round(subtotal * tax_rate / 100, 2)
    return {
        "layout": layout,
        "supplier_name": name,
        "invoice_number": f"{name[:2].upper()}-{2026_000 + index * 37}",
        "invoice_date": issued.isoformat(),
        "due_date": (issued + timedelta(days=30)).isoformat(),
        "currency": currency,
        "line_items": lines,
        "subtotal": subtotal,
        "tax_rate_percent": tax_rate,
        "tax_amount": tax,
        "total": round(subtotal + tax, 2),
    }


def number(value: float, layout: str) -> str:
    text = f"{value:,.2f}"
    if layout == "european":
        text = text.replace(",", "_").replace(".", ",").replace("_", ".")
    return text


def day(value: str, layout: str) -> str:
    parsed = date.fromisoformat(value)
    return parsed.strftime({"european": "%d.%m.%Y", "modern": "%B %d, %Y"}.get(layout, "%d %b %Y"))


def draw(invoice: dict) -> bytes:
    layout = invoice["layout"]
    buffer = io.BytesIO()
    page = Canvas(buffer, pagesize=A4, invariant=1)
    width, height = A4
    modern = layout == "modern"
    if modern:
        page.setFillColorRGB(0.13, 0.27, 0.42)
        page.rect(0, height - 95, width, 95, stroke=0, fill=1)
        page.setFillColorRGB(1, 1, 1)
    page.setFont("Helvetica-Bold", 19)
    page.drawString(50, height - 58, invoice["supplier_name"])
    page.setFont("Helvetica", 15)
    page.drawRightString(width - 50, height - 58, "INVOICE")
    page.setFillColorRGB(0, 0, 0)

    page.setFont("Helvetica", 10)
    details = [
        ("Invoice no.", invoice["invoice_number"]),
        ("Invoice date", day(invoice["invoice_date"], layout)),
        ("Payment due", day(invoice["due_date"], layout)),
        ("Currency", invoice["currency"]),
    ]
    x = 340 if modern else 50
    y = height - 130
    for label, value in details:
        if value:
            page.drawString(x, y, f"{label}:")
            page.drawString(x + 85, y, value)
            y -= 16
    page.drawString(50 if modern else 340, height - 130, "Bill to: Marigold Demo Company")

    y = height - 230
    page.setFont("Helvetica-Bold", 10)
    page.drawString(50, y, "Description")
    for right, label in ((345, "Qty"), (440, "Unit price"), (width - 50, "Amount")):
        page.drawRightString(right, y, label)
    page.line(50, y - 5, width - 50, y - 5)
    page.setFont("Helvetica", 10)
    for line in invoice["line_items"]:
        y -= 22
        page.drawString(50, y, line["description"])
        page.drawRightString(345, y, str(line["quantity"]))
        page.drawRightString(440, y, number(line["unit_price"], layout))
        page.drawRightString(width - 50, y, number(line["amount"], layout))
    y -= 14
    page.line(50, y, width - 50, y)
    totals = [
        ("Subtotal", invoice["subtotal"]),
        (f"Tax ({invoice['tax_rate_percent']}%)", invoice["tax_amount"]),
        ("Total due", invoice["total"]),
    ]
    for label, value in totals:
        y -= 20
        page.setFont("Helvetica-Bold" if label == "Total due" else "Helvetica", 11)
        page.drawRightString(440, y, label)
        page.drawRightString(width - 50, y, f"{invoice['currency']} {number(value, layout)}")
    page.setFont("Helvetica-Oblique", 8)
    page.drawString(50, 40, "Fictional document created for software testing.")
    page.save()
    return buffer.getvalue()


def scan(pdf: bytes) -> bytes:
    """Makes a clean PDF look like a poor phone photo."""
    with pdfium.PdfDocument(pdf) as document:
        image = document[0].render(scale=1.35).to_pil().convert("RGB")
    image = image.rotate(RNG.uniform(-4, 4), expand=True, fillcolor=(205, 200, 190))
    image = image.filter(ImageFilter.GaussianBlur(0.8))
    noise = Image.frombytes("L", image.size, RNG.randbytes(image.width * image.height))
    image = Image.blend(image, noise.convert("RGB"), 0.13)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=45)
    return buffer.getvalue()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.*"):
        old.unlink()
    answers = []

    def add(invoice: dict, expected: list[str], scanned: bool = False) -> None:
        file_name = f"invoice_{len(answers) + 1:02d}.{'jpg' if scanned else 'pdf'}"
        pdf = draw(invoice)
        (OUT / file_name).write_bytes(scan(pdf) if scanned else pdf)
        truth = {key: value for key, value in invoice.items() if key != "layout"}
        answers.append(
            {"file": file_name, "scanned": scanned, "expected_issues": expected, "invoice": truth}
        )

    def fresh(index: int) -> dict:
        return make_invoice(index, SUPPLIERS[index % len(SUPPLIERS)])

    originals = [fresh(index) for index in range(10)]
    for invoice in originals:
        add(invoice, [])
    for index in range(10, 14):
        add(fresh(index), [], scanned=True)
    for index, error in ((14, 100.0), (15, -45.5), (16, 9.0)):
        invoice = fresh(index)
        invoice["total"] = round(invoice["total"] + error, 2)
        add(invoice, ["total_mismatch"], scanned=index == 16)
    for index in (17, 18):
        invoice = fresh(index)
        line = invoice["line_items"][0]
        line["amount"] = round(line["amount"] + 30, 2)
        invoice["subtotal"] = round(sum(item["amount"] for item in invoice["line_items"]), 2)
        invoice["tax_amount"] = round(invoice["subtotal"] * invoice["tax_rate_percent"] / 100, 2)
        invoice["total"] = round(invoice["subtotal"] + invoice["tax_amount"], 2)
        add(invoice, ["line_math"])
    for index in (19, 20):
        invoice = fresh(index)
        invoice["invoice_number"] = None
        add(invoice, ["missing_field"])
    invoice = fresh(21)
    invoice["due_date"] = (date.fromisoformat(invoice["invoice_date"]) - timedelta(9)).isoformat()
    add(invoice, ["date_order"])
    add(originals[0], ["duplicate"])
    add(originals[3], ["duplicate"], scanned=True)

    (OUT / "answers.json").write_text(json.dumps(answers, indent=2), encoding="utf-8")
    print(f"Created {len(answers)} invoices in {OUT}")


if __name__ == "__main__":
    main()
