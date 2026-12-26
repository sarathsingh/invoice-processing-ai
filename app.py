"""The screen: upload, results, review and export."""

from pathlib import Path

import pandas as pd
import streamlit as st

from invoice_ai.checks import check_invoice, duplicate_key
from invoice_ai.config import load_settings
from invoice_ai.export import HEADER_FIELDS, to_excel
from invoice_ai.pipeline import APPROVED, NEEDS_REVIEW, REJECTED, read_and_check, record
from invoice_ai.reader import InvoiceReader, ReadError, to_images
from invoice_ai.schema import Invoice, LineItem
from invoice_ai.store import Store

ROOT = Path(__file__).parent
SAMPLES = ("invoice_01.pdf", "invoice_13.jpg", "invoice_15.pdf", "invoice_20.pdf", "invoice_23.pdf")
LABELS = {APPROVED: "Approved", NEEDS_REVIEW: "Needs review", REJECTED: "Rejected"}
NUMBERS = {"subtotal", "tax_rate_percent", "tax_amount", "total"}

st.set_page_config(page_title="Invoice processing", layout="wide")


@st.cache_resource
def services():
    settings = load_settings()
    return settings, InvoiceReader(settings), Store(ROOT / "data" / "invoices.db")


def process(files: list[tuple[str, bytes]]) -> None:
    settings, reader, store = services()
    progress = st.progress(0.0, "Reading invoices")
    for index, (name, data) in enumerate(files, start=1):
        result = record(read_and_check(data, name, reader, settings), store)
        st.session_state.results.append(result)
        st.session_state.files[result.record_id] = data
        progress.progress(index / len(files), f"Read {name}")
    progress.empty()


def optional(value):
    return None if value is None or pd.isna(value) or value == "" else value


def review(result) -> None:
    _, _, store = services()
    left, right = st.columns([1, 1.2], gap="large")
    with left:
        try:
            for image in to_images(st.session_state.files[result.record_id], result.file_name):
                st.image(image, width="stretch")
        except ReadError as error:
            st.error(str(error))
    with right:
        for issue in result.issues:
            st.warning(issue.message[0].upper() + issue.message[1:])
        with st.form(f"review_{result.record_id}"):
            columns = st.columns(2)
            values = {}
            for index, name in enumerate(HEADER_FIELDS):
                current = getattr(result.invoice, name, None)
                label = name.replace("_", " ").capitalize()
                box = columns[index % 2]
                if name in NUMBERS:
                    values[name] = box.number_input(label, value=current, format="%.2f")
                else:
                    values[name] = box.text_input(label, value=current or "").strip() or None
            items = result.invoice.line_items if result.invoice else []
            table = pd.DataFrame(
                [item.model_dump() for item in items], columns=list(LineItem.model_fields)
            ).astype({"quantity": float, "unit_price": float, "amount": float})
            edited = st.data_editor(table, num_rows="dynamic", hide_index=True, width="stretch")
            confirmed = st.checkbox("I have checked this invoice and accept any remaining warnings")
            approve, reject = st.columns(2)
            approved = approve.form_submit_button("Approve", type="primary", width="stretch")
            rejected = reject.form_submit_button("Reject", width="stretch")

        if approved:
            lines = [
                LineItem(**{key: optional(value) for key, value in row.items()})
                for row in edited.to_dict("records")
            ]
            invoice = Invoice(**values, line_items=lines, uncertain_fields=[])
            kept = [issue for issue in result.issues if issue.code == "duplicate"]
            issues = check_invoice(invoice) + kept
            result.invoice, result.issues = invoice, issues
            if not issues or confirmed:
                result.status = APPROVED
            store.update(result.record_id, duplicate_key(invoice), result.status, invoice)
            st.rerun()
        if rejected:
            result.status = REJECTED
            key = duplicate_key(result.invoice) if result.invoice else None
            store.update(result.record_id, key, REJECTED, result.invoice)
            st.rerun()


st.session_state.setdefault("results", [])
st.session_state.setdefault("files", {})

st.title("Invoice processing")
st.write("AI reads each invoice, code checks it, and anything doubtful comes to you.")

with st.sidebar:
    st.header("Add invoices")
    uploads = st.file_uploader(
        "PDF, JPG or PNG", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True
    )
    if st.button("Process uploads", type="primary", disabled=not uploads, width="stretch"):
        process([(upload.name, upload.getvalue()) for upload in uploads])
    if st.button("Try five samples", width="stretch"):
        process([(name, (ROOT / "samples" / name).read_bytes()) for name in SAMPLES])
    if st.button("Clear everything", width="stretch"):
        services()[2].clear()
        st.session_state.results, st.session_state.files = [], {}
        st.rerun()

results = st.session_state.results
if not results:
    st.info("Upload invoices or try the samples to begin.")
    st.stop()

waiting = [result for result in results if result.status == NEEDS_REVIEW]
for column, (label, value) in zip(
    st.columns(4),
    (
        ("Processed", len(results)),
        ("Approved", sum(result.status == APPROVED for result in results)),
        ("Needs review", len(waiting)),
        ("AI cost, estimated", f"${sum(result.cost for result in results):.4f}"),
    ),
    strict=True,
):
    column.metric(label, value)

st.dataframe(
    [
        {
            "File": result.file_name,
            "Status": LABELS[result.status],
            "Supplier": result.invoice.supplier_name if result.invoice else None,
            "Number": result.invoice.invoice_number if result.invoice else None,
            "Currency": result.invoice.currency if result.invoice else None,
            "Total": result.invoice.total if result.invoice else None,
            "Issues": "; ".join(issue.message for issue in result.issues),
        }
        for result in results
    ],
    hide_index=True,
    width="stretch",
)
st.download_button("Export to Excel", to_excel(results), "invoices.xlsx", disabled=bool(waiting))
if waiting:
    st.caption("Export unlocks when every invoice has been reviewed.")
    st.subheader("Review")
    # Select by ID: Streamlit returns a copy of the option, so edits to it would be lost.
    by_id = {result.record_id: result for result in waiting}
    chosen = st.selectbox("Invoice", list(by_id), format_func=lambda key: by_id[key].file_name)
    review(by_id[chosen])
