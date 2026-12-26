"""Measures reading accuracy, routing, cost and speed against the answer key."""

import argparse
import json
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from invoice_ai.config import load_settings
from invoice_ai.pipeline import NEEDS_REVIEW, read_and_check, record
from invoice_ai.reader import InvoiceReader
from invoice_ai.store import Store

ROOT = Path(__file__).parent.parent
TODAY = date(2026, 12, 26)
FIELDS = (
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


def same(actual, expected) -> bool:
    if actual is None or expected is None:
        return actual is expected
    if isinstance(expected, str):
        return " ".join(str(actual).split()).casefold() == expected.casefold()
    return abs(actual - expected) < 0.005


def compare(invoice, truth: dict) -> list[tuple[str, bool]]:
    """One entry per value on the invoice, including every cell of every line."""
    results = [(name, same(getattr(invoice, name, None), truth[name])) for name in FIELDS]
    lines = invoice.line_items if invoice else []
    for index in range(max(len(lines), len(truth["line_items"]))):
        for name in ("description", "quantity", "unit_price", "amount"):
            both = index < len(lines) and index < len(truth["line_items"])
            ok = both and same(getattr(lines[index], name), truth["line_items"][index][name])
            results.append((f"line {index + 1} {name}", ok))
    return results


def run(answers: list[dict], escalate: bool) -> dict:
    settings = load_settings()
    reader = InvoiceReader(settings)

    def process(answer: dict):
        data = (ROOT / "samples" / answer["file"]).read_bytes()
        return read_and_check(data, answer["file"], reader, settings, escalate, TODAY)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(process, answers))

    store = Store()
    values = correct = caught = missed = false_alarms = wrong_and_approved = 0
    details = []
    for answer, result in zip(answers, results, strict=True):
        record(result, store)
        compared = compare(result.invoice, answer["invoice"])
        wrong = [name for name, ok in compared if not ok]
        values += len(compared)
        correct += len(compared) - len(wrong)
        flagged = result.status == NEEDS_REVIEW
        found = {issue.code for issue in result.issues}
        if answer["expected_issues"]:
            hit = set(answer["expected_issues"]) <= found
            caught += hit
            missed += not hit
        else:
            false_alarms += flagged
        wrong_and_approved += bool(wrong) and not flagged
        details.append(
            {
                "file": answer["file"],
                "status": result.status,
                "expected_issues": answer["expected_issues"],
                "found_issues": sorted(found),
                "wrong_values": wrong,
                "models": [reading.model for reading in result.readings],
                "cost_usd": round(result.cost, 6),
                "seconds": round(result.seconds, 2),
            }
        )
    clean = sum(not answer["expected_issues"] for answer in answers)
    return {
        "invoices": len(answers),
        "values_correct": correct,
        "values_total": values,
        "problems_caught": caught,
        "problems_total": caught + missed,
        "clean_sent_to_review": false_alarms,
        "clean_total": clean,
        "approved_with_a_wrong_value": wrong_and_approved,
        "second_reads": sum(len(result.readings) > 1 for result in results),
        "median_seconds": round(statistics.median(result.seconds for result in results), 2),
        "cost_usd_per_100_invoices": round(
            sum(result.cost for result in results) / len(answers) * 100, 3
        ),
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="only use the first N invoices")
    args = parser.parse_args()
    answers = json.loads((ROOT / "samples" / "answers.json").read_text(encoding="utf-8"))
    answers = answers[: args.limit]
    report = {}
    for name, escalate in (("fast_model_only", False), ("with_second_read", True)):
        report[name] = run(answers, escalate)
        print(f"\n{name}")
        for key, value in report[name].items():
            if key != "details":
                print(f"  {key}: {value}")
        for detail in report[name]["details"]:
            expected = set(detail["expected_issues"])
            if detail["wrong_values"] or expected != set(detail["found_issues"]):
                print("  !", detail)
    if not args.limit:
        path = ROOT / "docs" / "results.json"
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
