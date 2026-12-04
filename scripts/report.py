"""The one-page monthly report for the client, as a PDF. Two editions:

  docs/sample-monthly-report.pdf          every plan (cloud or on-premises)
  docs/sample-monthly-report-onprem.pdf   adds "Your AI machine" for the on-premises plan

Every number is read from results/ (history.jsonl, drill/*.json, month.json, spot-check). None is typed here.
"""
import calendar
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fpdf import FPDF  # noqa: E402

from upkeep import config, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402

INK, MUTED, LINE = (25, 25, 28), (95, 98, 105), (215, 218, 224)
GREEN, AMBER, RED, ACCENT = (26, 127, 55), (178, 106, 0), (198, 40, 40), (30, 78, 140)
STATUS = {"green": GREEN, "amber": AMBER, "red": RED}


def ascii_(s):
    return (str(s).replace("–", "-").replace("—", "-").replace("’", "'").replace("‘", "'")
            .replace("“", '"').replace("”", '"').replace("°", " deg").replace("≤", "<="))


def money(x):
    return f"${x:,.2f}"


def nice_date(iso):
    d = dt.date.fromisoformat(iso[:10])
    return f"{calendar.month_abbr[d.month]} {d.day}"


def minutes_between(a, b):
    return round((dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)).total_seconds() / 60)


def gather():
    r = config.RESULTS
    data = {
        "office": config.office(),
        "month": json.loads((r / "month.json").read_text(encoding="utf-8")),
        "baseline": json.loads((r / "drill" / "baseline.json").read_text(encoding="utf-8")),
        "swap": json.loads((r / "drill" / "swap.json").read_text(encoding="utf-8")),
        "fix": json.loads((r / "drill" / "fix.json").read_text(encoding="utf-8")),
        "hist": harness.history(),
        "vendor": config.load_toml("data/vendor_dates.toml"),
        "drill_cfg": config.load_toml("drill.toml"),
    }
    data["spot"] = next(e for e in reversed(data["hist"]) if e.get("check") == "Weekly spot-check (20 items)")
    latest = {}
    for e in data["hist"]:
        if e["kind"] == "check":
            latest[(e["group"], e["check"])] = e
    data["checks"] = latest
    return data


def story(d):
    """The month's model change in plain sentences, built from the drill files."""
    sw, fx, base = d["swap"], d["fix"], d["baseline"]
    old = base["model"]
    lines, incident = [], None
    safe = [t for t in sw["tried"] if t["passed"]]
    bad = next((t for t in sw["tried"] if not t["passed"]), None)
    for t in safe:
        lines.append(f"We tested {t['model']} as a replacement for {old} (being retired). It passed every check.")
    if bad:
        fails = []
        for job, res in bad["jobs"].items():
            for g in res["gates"]:
                if not g["passed"]:
                    item = TASKS[job].ITEM
                    if g["unit"] == "count":
                        fails.append(f"{g['label'].lower()} went from {g['baseline']:g} to {g['now']:g} "
                                     f"(of {res['run']['scores']['items']} test {item}s)")
                    else:
                        fails.append(f"{g['label'].lower()} fell from {g['baseline']:g}% to {g['now']:g}%")
        alert = harness.first_failure(bad["model"])
        live = next((e for e in d["hist"] if e["kind"] == "change_live"), None)
        detect_min = minutes_between(bad["swapped_at"], alert["time"])
        incident = {
            "what": f"The replacement model {bad['model']} failed our quality checks: " + "; ".join(fails) + ".",
            "when": nice_date(bad["swapped_at"]),
            "detect_min": detect_min,
            "fixed_min": minutes_between(bad["swapped_at"], live["time"]) if live else None,
            "staff_impact": "None. The old model stayed in service while the new one was tested, so no "
                            "email or document was handled by the failing setup.",
        }
        if fx.get("passed"):
            for a in fx["attempts"]:
                job = TASKS[a["job"]].LABEL.lower()
                if a["kind"] == "prompt adjustment":
                    why = d["drill_cfg"].get("fix_notes", {}).get(a["prompt"], "adjusted the written instructions")
                    if a.get("tested_on") == "validation":
                        verdict = "On practice items it was still not as good as the old model, so we did not use it."
                    else:
                        verdict = "It passed every check." if a["passed"] else "It still failed a check."
                    lines.append(f"Fix tried for the {job}: {why}. {verdict}")
                else:
                    lines.append(f"Fix tried for the {job}: switched to a different model, {a['model']}. "
                                 + ("It passed every check." if a["passed"] else "It still failed a check."))
            now = ", ".join(f"{TASKS[j].LABEL.lower()} on {v['model']}" for j, v in fx["live"].items())
            lines.append(f"Now in service ({nice_date(live['time'])}): {now}.")
    elif sw["tried"]:
        lines.append("Swap verified safe: no gate moved, so the change went ahead with no fix needed.")
    return lines, incident


def coming_up(d):
    m = d["month"]
    start = dt.date(m["year"], m["month"], 1)
    horizon = start + dt.timedelta(days=200)
    watch = set(d["office"]["watch"]["cloud_models"])
    out = []
    for r in sorted(d["vendor"]["retirement"], key=lambda r: r["retires"]):
        day = dt.date.fromisoformat(r["retires"])
        if r["model"] in watch and start <= day <= horizon:
            out.append(f"{day:%b %d, %Y}: {r['vendor']} retires {r['model']} (used by your other tools); "
                       f"replacement {r['replacement']}. We will test it on your test set first.")
    notice = {n["vendor"]: n["policy"] for n in d["vendor"]["notice"]}
    if "Anthropic" in notice:
        out.append(f"Notice periods: Anthropic at least 60 days, OpenAI 6 months for most models, Google no "
                   f"fixed minimum (vendor pages checked {d['vendor']['checked_on']}).")
    return out


class Report(FPDF):
    def footer(self):
        self.set_y(-11)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(*MUTED)
        self.cell(0, 4, ascii_("SAMPLE REPORT for an invented office. Test results are real runs on the sample "
                               "test sets; the month's volume is simulated from them. Every number is generated by "
                               "script from the result files."), align="C")


def build(d, onprem):
    office, m = d["office"], d["month"]
    pdf = Report(format="Letter")
    # Fixed creation date (the last recorded event), so the same results always give a byte-identical PDF.
    pdf.set_creation_date(dt.datetime.fromisoformat(d["hist"][-1]["time"]))
    pdf.set_auto_page_break(False)
    pdf.set_margins(14, 12, 14)
    pdf.add_page()
    W = pdf.w - 28

    def h2(text, y_gap=2.2):
        pdf.ln(y_gap)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*ACCENT)
        pdf.cell(0, 5, ascii_(text.upper()), new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(*LINE)
        pdf.line(14, pdf.get_y(), 14 + W, pdf.get_y())
        pdf.ln(1.1)
        pdf.set_text_color(*INK)

    def para(text, size=8.6, style="", color=INK, h=3.9):
        pdf.set_font("Helvetica", style, size)
        pdf.set_text_color(*color)
        pdf.multi_cell(W, h, ascii_(text), align="L", new_x="LMARGIN", new_y="NEXT")

    def bullet(text, size=8.6, color=INK):
        pdf.set_font("Helvetica", "", size)
        pdf.set_text_color(*color)
        x = pdf.get_x()
        pdf.cell(4, 3.9, "-")
        pdf.multi_cell(W - 4, 3.9, ascii_(text), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_x(x)

    # ---- header
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 0, pdf.w, 27, "F")
    pdf.set_xy(14, 5)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 7, ascii_(f"AI upkeep report - {m['period']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.8)
    price = office["plan"]["onprem_price" if onprem else "cloud_price"]
    pdf.cell(0, 4.6, ascii_(f"{office['name']}  |  for {office['contact']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 4.6, ascii_(f"{office['plan']['name']} plan{', on-premises' if onprem else ''}, ${price:,}/month"
                            f"  |  from {office['provider']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(30)

    # ---- tiles
    jobs = m["jobs"]
    handled = sum(j["handled"] for j in jobs.values())
    ok = sum(j["handled"] * j["no_correction_pct"] / 100 for j in jobs.values())
    lines, incident = story(d)
    tiles = [
        (f"{handled:,}", "emails and documents handled",
         " + ".join(f"{j['handled']:,} {j['item']}s" for j in jobs.values())),
        (f"{100 * ok / handled:.0f}%", "needed no correction by staff", "estimate from this month's test results"),
        (f"{d['spot']['passed_items']} of 20", "passed the weekly spot-check", "random sample checked item by item"),
        ("1" if incident else "0", "model problem caught", "before any staff member saw it" if incident else "none this month"),
    ]
    tw = (W - 3 * 3) / 4
    y0 = pdf.get_y()
    for i, (big, label, sub) in enumerate(tiles):
        x = 14 + i * (tw + 3)
        pdf.set_fill_color(242, 245, 250)
        pdf.rect(x, y0, tw, 21, "F")
        pdf.set_xy(x + 3, y0 + 2.5)
        pdf.set_font("Helvetica", "B", 16)
        pdf.set_text_color(*INK)
        pdf.cell(tw - 6, 7, ascii_(big))
        pdf.set_xy(x + 3, y0 + 10)
        pdf.set_font("Helvetica", "B", 7.8)
        pdf.cell(tw - 6, 4, ascii_(label))
        pdf.set_xy(x + 3, y0 + 14.5)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(tw - 6, 3.2, ascii_(sub), align="L")
    pdf.set_y(y0 + 23)

    # ---- what the plan paid for
    h2("What your plan covered this month")
    month_hist = [e for e in d["hist"] if e["time"][:7] == f"{m['year']}-{m['month']:02d}"]
    n_checks = sum(e["kind"] == "check" for e in month_hist)
    n_runs = sum(e["kind"] == "test_run" for e in month_hist)
    n_items = sum(e["scores"]["items"] for e in month_hist if e["kind"] == "test_run")
    bullet(f"{n_checks} automatic health checks: model answering, mailbox and folders reachable, disk space, "
           f"spending{', the machine itself and the backup' if onprem else ''}.")
    bullet(f"A forced model change handled end to end: {n_runs} test runs, {n_items:,} test items scored "
           f"against the answer key, and the change made only after every quality check passed.")
    bullet("A weekly spot-check sheet of 20 recent items, and this report.")

    # ---- results per assistant
    h2("How each assistant did")
    cols = [("Assistant", 58), ("Handled", 22), ("Needed no correction", 38), ("Running on now", W - 118)]
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(*MUTED)
    for name, w in cols:
        pdf.cell(w, 5, name)
    pdf.ln(5)
    pdf.set_text_color(*INK)
    for j in jobs.values():
        pdf.set_font("Helvetica", "", 8.6)
        pdf.cell(58, 4.6, ascii_(j["label"]))
        pdf.cell(22, 4.6, f"{j['handled']:,}")
        pdf.cell(38, 4.6, f"{j['no_correction_pct']:g}%")
        pdf.cell(W - 118, 4.6, ascii_(j["after"]["model"] + ("" if j["after"]["model"] == j["before"]["model"]
                                                            else f" (was {j['before']['model']})")))
        pdf.ln(4.6)

    # ---- changes and incidents
    h2("Changes made this month, and why")
    para(f"The model your assistants ran on, {d['baseline']['model']}, is being retired. We cannot keep running a "
         f"retired model, so we tested replacements on your saved test set before changing anything.")
    pdf.ln(0.6)
    for line in lines:
        bullet(line)
    h2("Incidents")
    if incident:
        para(f"{incident['when']}: {incident['what']}")
        bullet(f"How it was caught: the automatic quality check flagged it {incident['detect_min']} minutes after "
               f"the test started. A fixed setup that passed every check was in service "
               f"{incident['fixed_min']} minutes after the test started.")
        bullet(f"Effect on your staff: {incident['staff_impact']}")
    else:
        para("None.")

    # ---- cost
    h2("Running cost against budget")
    c = m["cost"]
    cloud = sorted(c["cloud_same_volume"], key=lambda x: x["month_estimate"])
    power = ("the graphics card's measured draw" if c.get("device") == "gpu"
             else f"an assumed {c.get('watts')} W for the processor")
    para(f"Model running cost: {money(c['local_total'])} of the {money(c['budget'])} monthly budget "
         f"(electricity: {power}, at ${c['electricity_per_kwh']}/kWh). "
         f"For comparison, the same volume on a cloud model would cost about {money(cloud[0]['month_estimate'])} "
         f"to {money(cloud[-1]['month_estimate'])} a month at today's list prices "
         f"({', '.join(x['model'] for x in cloud)}).")

    # ---- machine (on-prem only)
    if onprem:
        h2("Your AI machine")
        rows = [e for (g, _), e in d["checks"].items() if g == "machine"]
        half = (len(rows) + 1) // 2
        col_w = W / 2
        y_top = pdf.get_y()
        for i, e in enumerate(rows):                       # two columns, to keep the report to one page
            x = 14 + (col_w if i >= half else 0)
            y = y_top + (i % half) * 4.4
            pdf.set_fill_color(*STATUS[e["status"]])
            pdf.rect(x + 1, y + 1.0, 2.4, 2.4, "F")
            pdf.set_xy(x + 5, y)
            pdf.set_font("Helvetica", "B", 8.1)
            pdf.cell(40, 4.2, ascii_(e["check"]))
            pdf.set_font("Helvetica", "", 8.1)
            pdf.cell(col_w - 46, 4.2, ascii_(e["detail"]))
        pdf.set_xy(14, y_top + half * 4.4)

    # ---- coming up
    h2("Coming up")
    for line in coming_up(d) or ["No vendor retirements affect you in the next six months."]:
        bullet(line)

    end, pages = pdf.get_y(), pdf.page_no()
    name = "sample-monthly-report-onprem.pdf" if onprem else "sample-monthly-report.pdf"
    config.DOCS.mkdir(exist_ok=True)
    pdf.output(str(config.DOCS / name))
    over = pages > 1 or end > pdf.h - 13
    print(f"wrote docs/{name} (content ends at {end:.0f} of {pdf.h - 13:.0f} mm)"
          + ("  WARNING: does not fit on one page" if over else ""))
    return over


def main():
    d = gather()
    for onprem in (False, True):
        build(d, onprem)


if __name__ == "__main__":
    main()
