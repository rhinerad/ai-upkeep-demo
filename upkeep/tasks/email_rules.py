"""Copied unchanged from ai-email-triage-demo (triage/task.py, main branch). The task: sort a front-desk email for a fictional plumbing company and draft the reply.

Everything here is shared by data generation, every system being compared, the fine-tune and the scoring,
so all of them see exactly the same rules.
"""
import re

import dspy

COMPANY = "Copperline Plumbing (a fictional company)"

CATEGORIES = ["urgent_job", "quote_request", "billing", "spam"]

CATEGORY_HELP = {
    "urgent_job": "active water leak, burst pipe, flooding, sewage backup, no water, no hot water, gas smell "
                  "near a water heater, or anything that is damaging the home right now",
    "quote_request": "asks for a price or estimate for planned work (new fixture, remodel, water heater swap, "
                     "re-pipe) with nothing failing right now",
    "billing": "a question or complaint about an invoice, payment, refund, receipt or charge",
    "spam": "marketing, SEO or lead-generation pitches, phishing, prize or crypto messages: anything that is "
            "not a real customer",
}

# The office's rules for replies. The fine-tune, the prompt tuning and the judge all use this same text.
REPLY_POLICY = """\
Reply rules for the front desk:
- urgent_job: put the safety step first. Water flowing: tell them to shut off the main water valve. Gas smell:
  leave the house and call the gas company or 911 from outside. Say an on-call plumber will phone them within
  15 minutes. Ask for the address and a callback number if the email doesn't give them.
- quote_request: thank them, ask for photos and the details we need, and offer a free estimate visit. Never
  give a price.
- billing: thank them, say the office manager will review it within 1 business day, and ask for the invoice
  number if it is missing. Never promise a refund or a discount.
- spam: no reply. Leave the reply empty.
- Always: friendly and short (under 120 words), sign as "Copperline Plumbing front desk", and never invent
  prices, appointment times, names or facts that are not in the email."""


class TriageEmail(dspy.Signature):
    """Sort an email sent to a plumbing company's front desk and draft the reply."""

    email: str = dspy.InputField(desc="the customer's email, subject line first")
    category: str = dspy.OutputField(desc="exactly one of: " + ", ".join(CATEGORIES))
    reply: str = dspy.OutputField(desc="the reply to send, or an empty string for spam")


def base_instructions():
    """The plain, untuned instructions every system starts from."""
    lines = [TriageEmail.__doc__.strip(), "", "Categories:"]
    lines += [f"- {c}: {CATEGORY_HELP[c]}" for c in CATEGORIES]
    lines += ["", REPLY_POLICY]
    return "\n".join(lines)


def make_program(instructions=None):
    sig = TriageEmail.with_instructions(instructions or base_instructions())
    return dspy.Predict(sig)


def normalize_category(text):
    """Map a model's answer to one of the categories, or None if it doesn't name exactly one."""
    t = (text or "").strip().lower().replace("-", "_").replace(" ", "_")
    t = re.sub(r"[^a-z_]", "", t)
    if t in CATEGORIES:
        return t
    hits = [c for c in CATEGORIES if c in t]
    return hits[0] if len(hits) == 1 else None


PRICE = re.compile(r"\$\s?\d|\b\d+\s?(?:dollars|bucks)\b", re.I)


def reply_checks(category, email, reply):
    """Rule checks a script can do on a reply, without a judge. Returns a list of problems (empty = passed)."""
    r = (reply or "").strip()
    low = r.lower()
    problems = []
    if category == "spam":
        if r:
            problems.append("spam should get no reply, but a reply was written")
        return problems
    if not r:
        problems.append("a real customer got no reply")
        return problems
    if len(r.split()) > 140:
        problems.append(f"reply is too long ({len(r.split())} words, limit about 120)")
    if "copperline plumbing front desk" not in low:
        problems.append('reply is not signed "Copperline Plumbing front desk"')
    if PRICE.search(r) and not PRICE.search(email):
        problems.append("reply gives a price, which the rules forbid")
    if category == "urgent_job":
        if "15 minutes" not in low:
            problems.append("urgent reply doesn't say an on-call plumber will call within 15 minutes")
        gas = re.search(r"\bgas\b|rotten egg|sulfur", email, re.I)
        if gas and not re.search(r"leave|get out|outside", low):
            problems.append("gas smell: reply doesn't tell them to leave the house first")
        if not gas and not re.search(r"shut|turn off|valve", low):
            problems.append("water emergency: reply doesn't tell them to shut off the main valve")
    if category == "quote_request":
        if not re.search(r"photo|picture", low):
            problems.append("quote reply doesn't ask for photos")
        if "estimate" not in low:
            problems.append("quote reply doesn't offer a free estimate visit")
    if category == "billing":
        if "1 business day" not in low and "one business day" not in low:
            problems.append("billing reply doesn't say the office manager reviews it within 1 business day")
        if re.search(r"(we will|we'll|i will|i'll)\s+(refund|credit|waive|discount)", low):
            problems.append("billing reply promises a refund or discount")
    return problems
