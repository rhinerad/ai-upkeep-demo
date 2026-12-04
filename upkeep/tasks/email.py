"""Job 1: sort incoming front-desk email and draft the reply (task and test set from ai-email-triage-demo)."""
import json

from .. import config
from . import email_rules as rules

NAME = "email"
LABEL = "Email sorting assistant"
ITEM = "email"

METRICS = {
    "category_accuracy": ("Emails sorted into the right pile", "%", True),
    "urgent_missed": ("Urgent jobs missed", "count", False),
    "replies_pass_rules": ("Draft replies that follow the office rules", "%", True),
    "spam_answered": ("Junk mail that got a draft reply", "count", False),
    "unparseable": ("Answers the system could not read", "count", False),
}


def load(split):
    with open(config.DATA / "email" / f"{split}.jsonl", encoding="utf-8") as f:
        return [r for r in map(json.loads, f) if "_note" not in r]


def make_program(instructions):
    return rules.make_program(instructions)


def predict(program, row):
    try:
        p = program(email=row["email"])
        raw, reply, ok = p.category, (p.reply or "").strip(), True
    except Exception as e:                                  # a broken answer counts against the model
        raw, reply, ok = f"<error: {type(e).__name__}>", "", False
    if reply.lower() in ('""', "''", "none", "n/a", "(empty)", "[empty]"):
        reply = ""
    cat = rules.normalize_category(raw)
    problems = rules.reply_checks(row["category"], row["email"], reply)
    return {"id": row["id"], "gold": row["category"], "pred": cat, "raw": raw, "reply": reply, "parsed": ok,
            "problems": problems, "right": cat == row["category"] and not problems}


def summarize(recs):
    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    real = [r for r in recs if r["gold"] != "spam"]
    urgent = [r for r in recs if r["gold"] == "urgent_job"]
    return {
        "items": len(recs),
        "category_accuracy": pct(sum(r["pred"] == r["gold"] for r in recs), len(recs)),
        "urgent_missed": sum(r["pred"] != "urgent_job" for r in urgent),
        "urgent_items": len(urgent),
        "replies_pass_rules": pct(sum(not r["problems"] for r in real), len(real)),
        "spam_answered": sum(r["gold"] == "spam" and bool(r["reply"]) for r in recs),
        "unparseable": sum(not r["parsed"] for r in recs),
        "no_correction": pct(sum(r["right"] for r in recs), len(recs)),
    }
