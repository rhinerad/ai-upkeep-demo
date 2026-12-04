"""The drill in one table (results/scoreboard.md + .json), the chart (docs/scoreboard.png) and the card the
portfolio site reads (results/site_card.json). Every number comes from results/; nothing is typed in.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402


def load(step):
    return json.loads((config.RESULTS / "drill" / f"{step}.json").read_text(encoding="utf-8"))


def fmt(v, unit):
    return "n/a" if v is None else f"{v:g}%" if unit == "%" else f"{v:g}"


def minutes(a, b):
    import datetime as dt
    return round((dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)).total_seconds() / 60, 1)


def main():
    base, sw, fx = load("baseline"), load("swap"), load("fix")
    month = json.loads((config.RESULTS / "month.json").read_text(encoding="utf-8"))
    hist = harness.history()
    bad = next((t for t in sw["tried"] if not t["passed"]), None)
    stage = [("Before (" + base["model"] + ")", base)]
    stage += [(f"Swap to {t['model']}", t) for t in sw["tried"]]
    board = {"retiring_model": base["model"], "candidates_tried": [t["model"] for t in sw["tried"]],
             "regression_model": sw["regression"], "jobs": {}}
    md = []
    for job, task in TASKS.items():
        cols = [(n, s["jobs"][job]["gates"], s["jobs"][job]["passed"]) for n, s in stage]
        if fx.get("needed"):
            att = [a for a in fx["attempts"] if a["job"] == job]
            for a in att:
                where = " - practice items only, not good enough to test" if a.get("tested_on") == "validation" else ""
                cols.append((f"Fix: {a['kind']} ({a['model']}{where})", a["gates"], a["passed"]))
        md.append(f"**{task.LABEL}** (frozen test set, {base['jobs'][job]['run']['scores']['items']} {task.ITEM}s)\n")
        md.append("| Gate | " + " | ".join(c[0] for c in cols) + " |")
        md.append("|---|" + "---|" * len(cols))
        for i, g in enumerate(cols[0][1]):
            cells = [fmt(c[1][i]["now"], g["unit"]) + ("" if c[1][i]["passed"] else " **FAIL**") for c in cols]
            md.append(f"| {g['label']} ({g['limit'].split(' below')[0].replace('no more than', 'max drop') if 'below' in g['limit'] else g['limit']}) | "
                      + " | ".join(cells) + " |")
        md.append("| **All gates** | " + " | ".join("pass" if c[2] else "**FAIL**" for c in cols) + " |\n")
        board["jobs"][job] = [{"stage": c[0], "passed": c[2], "gates": {g["metric"]: g["now"] for g in c[1]}}
                              for c in cols]

    extra = []
    if bad:
        alert = harness.first_failure(bad["model"])
        live = next((e for e in hist if e["kind"] == "change_live"), None)
        board["minutes_swap_to_detection"] = minutes(bad["swapped_at"], alert["time"])
        board["minutes_swap_to_fixed"] = minutes(bad["swapped_at"], live["time"]) if live else None
        extra.append(f"| Time from swap to detection | {board['minutes_swap_to_detection']:g} minutes, no person involved |")
        if live:
            extra.append(f"| Time from swap to fixed setup live | {board['minutes_swap_to_fixed']:g} minutes |")
        # Items that would have gone wrong in a month, had the failing swap gone live unnoticed
        est = {}
        for job, task in TASKS.items():
            b = base["jobs"][job]["run"]["scores"]
            n = bad["jobs"][job]["run"]["scores"]
            vol = month["jobs"][job]["handled"]
            extra_wrong = round(vol * (b["no_correction"] - n["no_correction"]) / 100)
            est[job] = {"monthly_volume": vol, "no_correction_before": b["no_correction"],
                        "no_correction_after_swap": n["no_correction"], "extra_items_needing_correction": extra_wrong}
            if job == "email":
                u = round(vol * (n["urgent_missed"] - b["urgent_missed"]) / n["items"])
                est[job]["extra_urgent_missed"] = u
            extra.append(f"| {task.LABEL}: extra {task.ITEM}s needing correction in a month, had the swap gone live "
                         f"(estimate) | {extra_wrong:+,} (of {vol:,}; {b['no_correction']:g}% -> {n['no_correction']:g}% "
                         f"needing no correction on the test set) |")
            if job == "email":
                u = est[job]["extra_urgent_missed"]
                extra.append(f"| ...of which urgent jobs missed (estimate) | {u:+,} " + (
                    "(the test set is 1/4 urgent, more than a real inbox, so this is on the high side) |" if u
                    else "(urgent jobs missed did not change on the test set) |"))
        board["month_estimate"] = est
    md.append("| | |\n|---|---|")
    md += extra
    md.append(f"\nMonthly volume is the simulated {month['period']} at the volume assumptions in `office.toml` "
              f"({month['workdays']} working days).")
    (config.RESULTS / "scoreboard.json").write_text(json.dumps(board, indent=1), encoding="utf-8", newline="\n")
    (config.RESULTS / "scoreboard.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md))
    chart(base, sw, fx)
    site_card(board, month)
    readme(md, findings(base, sw, fx, board, month))


def findings(base, sw, fx, board, month):
    out = []
    bad = next((t for t in sw["tried"] if not t["passed"]), None)
    safe = [t["model"] for t in sw["tried"] if t["passed"]]
    if safe:
        out.append(f"**Not every swap breaks something.** {', '.join(safe)} passed every gate with no change at all: "
                   f"a \"swap verified safe\" month, which is also what the plan pays for.")
    if bad:
        fails = []
        for job, res in bad["jobs"].items():
            for g in res["gates"]:
                if not g["passed"]:
                    u = "%" if g["unit"] == "%" else ""
                    fails.append(f"{g['label'].lower()} went from {g['baseline']:g}{u} to {g['now']:g}{u}")
        out.append(f"**A drop-in replacement was not safe.** Swapping {base['model']} for {bad['model']}, with the "
                   f"prompt unchanged: " + "; ".join(fails) + ".")
        out.append(f"**The check caught it in {board['minutes_swap_to_detection']:g} minutes, with no person "
                   f"involved,** while the old model was still serving the office. Had the swap gone live unnoticed, "
                   f"that is an estimated " + ", ".join(
                       f"{v['extra_items_needing_correction']:,} more {TASKS[j].ITEM}s" for j, v in
                       board["month_estimate"].items() if v["extra_items_needing_correction"] > 0)
                   + f" a month needing correction at the sample volume ({month['period']}, simulated).")
    if fx.get("needed"):
        for a in fx["attempts"]:
            res = "passed every gate" if a["passed"] else "still failed a gate"
            what = "A prompt adjustment written from training items only" if a["kind"] == "prompt adjustment" \
                else f"Switching to {a['model']}"
            if a.get("tested_on") == "validation":
                res = ("was not enough: on the practice (validation) items it still failed the gates against the "
                       "old model, so it never went near the test set")
            out.append(f"**{what}** for the {TASKS[a['job']].LABEL.lower()}: {res}.")
        if fx.get("passed") and board.get("minutes_swap_to_fixed") is not None:
            out.append(f"**From swap to a fixed setup in service: {board['minutes_swap_to_fixed']:g} minutes.**")
    return out


def readme(table_md, bullets):
    p = config.ROOT / "README.md"
    if not p.exists():
        return
    s = p.read_text(encoding="utf-8")

    def put(s, tag, body):
        a, b = f"<!-- {tag}:start -->", f"<!-- {tag}:end -->"
        i, j = s.index(a) + len(a), s.index(b)
        return s[:i] + "\n" + body + "\n" + s[j:]

    s = put(s, "results", "\n".join(table_md))
    s = put(s, "findings", "\n".join(f"- {b}" for b in bullets))
    p.write_text(s, encoding="utf-8", newline="\n")


def chart(base, sw, fx):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # one panel per job, headline gate: share of items needing no correction at each stage
    stages = [("Before", base)] + [(f"Swap:\n{t['model']}", t) for t in sw["tried"]]
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig, axes = plt.subplots(1, len(TASKS), figsize=(11, 4.3), dpi=200)
    for ax, (job, task) in zip(axes, TASKS.items()):
        labels, vals, colors = [], [], []
        for n, s in stages:
            labels.append(n)
            vals.append(s["jobs"][job]["run"]["scores"]["no_correction"])
            colors.append("#9aa0a6" if n == "Before" else ("#2e7d32" if s["jobs"][job]["passed"] else "#c62828"))
        if fx.get("needed"):
            live = fx["live"][job]
            labels.append(f"After fix:\n{live['model']}")
            vals.append(live["scores"]["no_correction"])
            colors.append("#2e7d32" if fx["passed"] else "#c62828")
        bars = ax.bar(range(len(vals)), vals, color=colors, width=0.62, edgecolor="white", linewidth=2)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 2, f"{v:g}%", ha="center", fontsize=10.5, fontweight="bold")
        ax.set_ylim(0, 105)
        ax.set_xticks(range(len(vals)), labels, fontsize=8.5, color="#444")
        ax.yaxis.grid(True, color="#e6e6e6")
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.tick_params(length=0)
        ax.set_title(f"{task.LABEL}\n", loc="left", fontsize=11.5, fontweight="bold")
        ax.text(0, 1.03, f"% of test {task.ITEM}s needing no correction. Red = failed a gate", transform=ax.transAxes,
                fontsize=8.3, color="#666")
    fig.suptitle(f"Model retirement drill: {base['model']} retired", x=0.012, ha="left", fontsize=13.5,
                 fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    config.DOCS.mkdir(exist_ok=True)
    fig.savefig(config.DOCS / "scoreboard.png", facecolor="white")


def site_card(board, month):
    if board.get("regression_model"):
        mins = board["minutes_swap_to_detection"]
        est = board["month_estimate"]
        total = sum(v["extra_items_needing_correction"] for v in est.values())
        headline = (f"A model swap that would have put about {total:,} more items a month in front of staff for "
                    f"correction was caught in {mins:g} minutes, before anyone saw it")
    else:
        headline = "Model swap verified safe: every quality gate held"
    card = {"title": "AI upkeep: model-retirement drill and monthly report",
            "description": "What a monthly maintenance plan does: when the model behind an office's assistants is "
                           "retired, the replacement is tested on the office's own test set, a failure is caught and "
                           "fixed before staff notice, and the owner gets a one-page report.",
            "headline_number": headline,
            "image": "docs/scoreboard.png",
            "report_pdf": "docs/sample-monthly-report.pdf",
            "report_pdf_onprem": "docs/sample-monthly-report-onprem.pdf",
            "status_page": "docs/status.html",
            "recording": "docs/demo.gif",
            "period": month["period"]}
    (config.RESULTS / "site_card.json").write_text(json.dumps(card, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
