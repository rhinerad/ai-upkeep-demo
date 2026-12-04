"""Job 2: turn an invoice or work-order PDF into a spreadsheet row (task and test set from
ai-document-extractor-demo; the PDF text was extracted there and is stored in the data files)."""
import json

from .. import config
from . import docs_rules as rules

NAME = "docs"
LABEL = "Paperwork-to-spreadsheet assistant"
ITEM = "document"

METRICS = {
    "docs_all_right": ("Documents with every field right", "%", True),
    "field_accuracy": ("Fields filled in correctly", "%", True),
    "malformed_rows": ("Rows that would break the spreadsheet", "count", False),
    "unparseable": ("Answers the system could not read", "count", False),
}


def load(split):
    with open(config.DATA / "docs" / f"{split}.jsonl", encoding="utf-8") as f:
        return [r for r in map(json.loads, f) if "_note" not in r]


def make_program(instructions):
    return rules.make_program(instructions)


def predict(program, row):
    try:
        p = program(document_text=row["text"])
        got = {f: (getattr(p, f, None) or "").strip() for f in rules.FIELDS}
        problems, ok = rules.well_formed(p), True
    except Exception as e:                                  # a broken answer counts against the model
        got, problems, ok = {f: "" for f in rules.FIELDS}, [f"unparseable: {type(e).__name__}"], False
    correct = {f: rules.field_correct(f, row[f], got[f]) for f in rules.FIELDS}
    return {"id": row["id"], "got": got, "correct": correct, "format_problems": problems, "parsed": ok,
            "right": all(correct.values()) and not problems}


def summarize(recs):
    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    nf = len(rules.FIELDS)
    return {
        "items": len(recs),
        "docs_all_right": pct(sum(all(r["correct"].values()) for r in recs), len(recs)),
        "field_accuracy": pct(sum(sum(r["correct"].values()) for r in recs), len(recs) * nf),
        "malformed_rows": sum(bool(r["format_problems"]) for r in recs),
        "unparseable": sum(not r["parsed"] for r in recs),
        "no_correction": pct(sum(r["right"] for r in recs), len(recs)),
        "per_field": {f: pct(sum(r["correct"][f] for r in recs), len(recs)) for f in rules.FIELDS},
    }
