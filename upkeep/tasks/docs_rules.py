"""Copied unchanged from ai-document-extractor-demo (extractor/task.py, main branch). The task: read the text of a work order or invoice PDF and fill in nine spreadsheet columns.

Shared by every system being compared, the fine-tune and the scoring.
"""
import datetime as dt
import re

import dspy

FIELDS = ["doc_type", "document_number", "date", "customer_name", "service_address", "po_number",
          "subtotal", "tax", "total"]

FIELD_HELP = {
    "doc_type": "invoice or work_order",
    "document_number": "the invoice or work-order number, exactly as printed (not the PO number)",
    "date": "the date the document was issued, as YYYY-MM-DD (not the service date or due date)",
    "customer_name": "who the document is billed to: a person or a company",
    "service_address": "where the work was done, one line: street, city, state ZIP",
    "po_number": "the customer's purchase-order number, or empty if there is none",
    "subtotal": "amount before tax, number only (e.g. 1234.50)",
    "tax": "tax amount, number only, 0 if none",
    "total": "the document total including tax, number only (not the balance due after payments)",
}


class ExtractFields(dspy.Signature):
    """Read the text of a plumbing/HVAC company's invoice or work order and fill in the spreadsheet row."""

    document_text: str = dspy.InputField(desc="text pulled from the PDF; layout may be jumbled")
    doc_type: str = dspy.OutputField(desc=FIELD_HELP["doc_type"])
    document_number: str = dspy.OutputField(desc=FIELD_HELP["document_number"])
    date: str = dspy.OutputField(desc=FIELD_HELP["date"])
    customer_name: str = dspy.OutputField(desc=FIELD_HELP["customer_name"])
    service_address: str = dspy.OutputField(desc=FIELD_HELP["service_address"])
    po_number: str = dspy.OutputField(desc=FIELD_HELP["po_number"])
    subtotal: str = dspy.OutputField(desc=FIELD_HELP["subtotal"])
    tax: str = dspy.OutputField(desc=FIELD_HELP["tax"])
    total: str = dspy.OutputField(desc=FIELD_HELP["total"])


def base_instructions():
    return ExtractFields.__doc__.strip()


def make_program(instructions=None):
    return dspy.Predict(ExtractFields.with_instructions(instructions or base_instructions()))


# ---- comparing an answer with the right one ----

def _text(v):
    v = (v or "").strip().lower()
    v = re.sub(r"[^\w\s]", " ", v)
    return " ".join(v.split())


def _money(v):
    if v is None:
        return None
    s = str(v).replace(",", "").replace("$", "").strip()
    m = re.fullmatch(r"-?\d+(?:\.\d+)?", s)
    return round(float(s), 2) if m else None


DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"]


def _date(v):
    s = (v or "").strip().replace("Sept", "Sep")
    for f in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    return None


def field_correct(field, gold, got):
    if field in ("subtotal", "tax", "total"):
        return _money(got) is not None and _money(got) == _money(gold)
    if field == "date":
        return _date(got) == gold
    if field == "doc_type":
        return _text(got).replace(" ", "_") == gold
    if field == "po_number" and not gold:
        return _text(got) in ("", "none", "n a", "na", "null")
    return _text(got) == _text(gold)


def well_formed(pred):
    """Could this row go straight into a spreadsheet? Every field present, numbers are numbers, date is ISO."""
    problems = []
    for f in FIELDS:
        if getattr(pred, f, None) is None:
            problems.append(f"{f} missing")
    for f in ("subtotal", "tax", "total"):
        if _money(getattr(pred, f, None)) is None:
            problems.append(f"{f} is not a plain number: {getattr(pred, f, None)!r}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", (getattr(pred, "date", "") or "").strip()):
        problems.append(f"date is not YYYY-MM-DD: {getattr(pred, 'date', None)!r}")
    if _text(getattr(pred, "doc_type", "")).replace(" ", "_") not in ("invoice", "work_order"):
        problems.append(f"doc_type is not invoice or work_order: {getattr(pred, 'doc_type', None)!r}")
    return problems
