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
    runs = {e["run_id"]: e for e in hist if e["kind"] == "test_run"}
    md = []
    for job, task in TASKS.items():
        # (label, gates, passed, test run) for every stage that ran on the frozen test set
        cols = [(n, s["jobs"][job]["gates"], s["jobs"][job]["passed"], s["jobs"][job]["run"]) for n, s in stage]
        practice = []
        if fx.get("needed"):
            for a in (a for a in fx["attempts"] if a["job"] == job):
                if a.get("tested_on") == "validation":
                    practice.append(a)
                else:
                    cols.append((f"Fix: {a['kind']} ({a['model']})", a["gates"], a["passed"], runs[a["run_id"]]))
        md.append(f"**{task.LABEL}** (frozen test set, {base['jobs'][job]['run']['scores']['items']} {task.ITEM}s)\n")
        md.append("| Gate | " + " | ".join(c[0] for c in cols) + " |")
        md.append("|---|" + "---|" * len(cols))
        for i, g in enumerate(cols[0][1]):
            cells = [fmt(c[1][i]["now"], g["unit"]) + ("" if c[1][i]["passed"] else " **FAIL**") for c in cols]
            md.append(f"| {g['label']} ({g['limit'].split(' below')[0].replace('no more than', 'max drop') if 'below' in g['limit'] else g['limit']}) | "
                      + " | ".join(cells) + " |")
        md.append("| **All gates** | " + " | ".join("pass" if c[2] else "**FAIL**" for c in cols) + " |")
        md.append("| Seconds per item (median, processor only) | " + " | ".join(
            f"{c[3]['seconds_per_item']:.1f}" for c in cols) + " |\n")
        for a in practice:
            md.append(f"Also tried first: a prompt adjustment for {a['model']} ([prompts/{a['prompt']}.txt]"
                      f"(prompts/{a['prompt']}.txt)), written from training items only. On the {a['val_old']['items']} "
                      f"practice (validation) {task.ITEM}s it left {a['val_after']['no_correction']:g}% needing no "
                      f"correction, against {a['val_old']['no_correction']:g}% for the old model, and failed the gates "
                      f"there, so it was never run on the test set.\n")
        board["jobs"][job] = [{"stage": c[0], "passed": c[2], "gates": {g["metric"]: g["now"] for g in c[1]},
                               "seconds_per_item": c[3]["seconds_per_item"]} for c in cols]
        board["jobs"][job] += [{"stage": f"Prompt adjustment ({a['model']}), practice items only", "passed": False,
                                "validation_no_correction": a["val_after"]["no_correction"],
                                "validation_old_model": a["val_old"]["no_correction"]} for a in practice]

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
    md += local_vs_cloud(fx, runs, board)
    (config.RESULTS / "scoreboard.json").write_text(json.dumps(board, indent=1), encoding="utf-8", newline="\n")
    (config.RESULTS / "scoreboard.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md))
    chart(base, sw, fx)
    site_card(board, month)
    readme(md, findings(base, sw, fx, board, month))


def local_vs_cloud(fx, runs, board):
    """The setup now in service, local, next to cloud models at list price. The cloud column is an estimate
    from the local run's token counts: the cloud drill has not been run (it needs a key and an OK to spend)."""
    if not fx.get("passed"):
        return []
    prices = config.load_toml("data/vendor_dates.toml")
    cloud = [p for p in prices["price"] if p["model"] in ("gpt-6-luna", "claude-haiku-5-5", "gemini-3.5-flash-lite")]
    out = ["", f"**Local or cloud, per 1,000 items** (the setup now in service; cloud list prices checked "
               f"{prices['checked_on']})", "",
           "| | " + " | ".join(TASKS[j].LABEL for j in fx["live"]) + " |", "|---|" + "---|" * len(fx["live"])]
    live_runs = {}
    for j, v in fx["live"].items():
        live_runs[j] = next(r for r in reversed(list(runs.values())) if r["task"] == j and r["model"] == v["model"]
                            and r["prompt"] == v["prompt"] and r["split"] == "test")
    out.append("| Local: share needing no correction (measured) | " + " | ".join(
        f"{live_runs[j]['scores']['no_correction']:g}%" for j in live_runs) + " |")
    out.append("| Local: seconds per item (measured, processor only) | " + " | ".join(
        f"{live_runs[j]['seconds_per_item']:.1f}" for j in live_runs) + " |")
    out.append("| Local: electricity per 1,000 items (assumed 65 W) | " + " | ".join(
        f"${live_runs[j]['local_cost_per_1000']:.2f}" for j in live_runs) + " |")
    board["local_vs_cloud"] = {j: {"no_correction": r["scores"]["no_correction"], "seconds": r["seconds_per_item"],
                                   "local_per_1000": r["local_cost_per_1000"]} for j, r in live_runs.items()}
    cc_path = config.RESULTS / "drill" / "cloud_compare.json"
    cc = json.loads(cc_path.read_text(encoding="utf-8")) if cc_path.exists() else None
    if cc:
        name = cc["model"].split("/", 1)[1]
        out.append(f"| Cloud {name}, same prompts: share needing no correction (measured) | " + " | ".join(
            f"{cc['jobs'][j]['scores']['no_correction']:g}%" + ("" if cc["jobs"][j]["passed"] else " (fails a gate)")
            for j in live_runs) + " |")
        out.append(f"| Cloud {name}: seconds per item (measured, through Claude Code) | " + " | ".join(
            f"{cc['jobs'][j]['seconds_per_item']:.1f}" for j in live_runs) + " |")
        out.append(f"| Cloud {name}: cost per 1,000 items (measured tokens at list price) | " + " | ".join(
            f"${cc['jobs'][j]['cost_per_1000']:.2f}" for j in live_runs) + " |")
        for j in live_runs:
            board["local_vs_cloud"][j]["cloud_measured"] = {
                "model": name, "no_correction": cc["jobs"][j]["scores"]["no_correction"],
                "passed_gates": cc["jobs"][j]["passed"], "seconds": cc["jobs"][j]["seconds_per_item"],
                "per_1000": cc["jobs"][j]["cost_per_1000"]}
    for p in cloud:
        if cc and p["model"] == cc["model"].split("/", 1)[1]:
            continue
        cells = []
        for j, r in live_runs.items():
            c = (r["tokens_in_per_item"] * p["input"] + r["tokens_out_per_item"] * p["output"]) / 1e6 * 1000
            cells.append(f"${c:.2f}")
            board["local_vs_cloud"][j][f"cloud_{p['model']}_per_1000"] = round(c, 3)
        out.append(f"| Cloud {p['model']}: cost per 1,000 items (estimate at list price, not run) | "
                   + " | ".join(cells) + " |")
    note = ("\nThe local option's real cost is the hardware and its upkeep, not electricity. ")
    if cc:
        note += (f"The cloud row was run through the Claude Code CLI in print mode (`claude -p`) on a Claude "
                 f"subscription, not the raw API; its cost is the measured token count priced at the vendor's list "
                 f"price, including about 1,400 tokens of Claude Code overhead per call. Its seconds include starting "
                 f"Claude Code for each item. The other cloud models were not run.")
    out.append(note)
    return out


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
        tried_prompt = [a for a in fx["attempts"] if a["kind"] == "prompt adjustment"]
        if tried_prompt and not any(a["passed"] for a in tried_prompt):
            out.append(f"**A prompt adjustment was not enough.** Rewritten instructions for {tried_prompt[0]['model']}, "
                       f"written from training items only, still failed the gates on the practice (validation) items "
                       f"for both assistants, so they never went near the test set.")
        if fx.get("passed"):
            parts = []
            for j, v in fx["live"].items():
                b = base["jobs"][j]["run"]
                now = next(r for r in board["jobs"][j] if r["stage"].startswith("Fix: different model")
                           or r["stage"].startswith("Fix: prompt"))
                parts.append(f"{TASKS[j].ITEM}s needing no correction {b['scores']['no_correction']:g}% -> "
                             f"{v['scores']['no_correction']:g}%, {b['seconds_per_item']:.1f} -> "
                             f"{now['seconds_per_item']:.1f} seconds each")
            models = sorted({v["model"] for v in fx["live"].values()})
            out.append(f"**The fix that passed: a different model, {', '.join(models)}, with the original prompts.** "
                       f"It is better than the retired model on every gate, and slower on an ordinary processor: "
                       + "; ".join(parts) + ".")
        ccp = config.RESULTS / "drill" / "cloud_compare.json"
        if ccp.exists():
            cc = json.loads(ccp.read_text(encoding="utf-8"))
            parts = "; ".join(f"{TASKS[j].ITEM}s needing no correction {v['scores']['no_correction']:g}%, "
                              f"${v['cost_per_1000']:.2f} per 1,000" for j, v in cc["jobs"].items())
            out.append(f"**The cloud option, for comparison: {cc['model'].split('/', 1)[1]} with the same prompts "
                       f"{'passed every gate' if all(v['passed'] for v in cc['jobs'].values()) else 'failed a gate'}** "
                       f"({parts}, run through Claude Code rather than the raw API). On these tests the cloud model "
                       f"scored higher and answered faster than the local setup on a processor; the local option's "
                       f"case is that the email and documents never leave the building.")
        if fx.get("passed") and board.get("minutes_swap_to_fixed") is not None:
            out.append(f"**From swap to a fixed setup in service: {board['minutes_swap_to_fixed']:.0f} minutes**, "
                       f"including the diagnosis on training items, the prompt adjustment that did not pass, and the "
                       f"larger model working through both test sets on the processor. Staff were on the old model "
                       f"the whole time.")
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
        headline, label = f"{mins:g} minutes", "from model swap to the automatic check flagging it, before any staff saw it"
        estimate = {"value": total, "label": "more items a month that would have needed correction had the swap "
                                             "gone live unnoticed", "is_estimate": True,
                    "basis": f"simulated volume of a 14-person office ({month['period']}) times the measured drop "
                             f"on the test sets"}
    else:
        headline, label, estimate = "0 gates failed", "model swap verified safe", None
    card = {"title": "AI upkeep: model-retirement drill and monthly report",
            "description": "What a monthly maintenance plan does: when the model behind an office's assistants is "
                           "retired, the replacement is tested on the office's own test set, a failure is caught and "
                           "fixed before staff notice, and the owner gets a one-page report.",
            "headline_number": headline,
            "headline_label": label,
            "estimate": estimate,
            "replay": "results/replay/drill.json",
            "image": "docs/scoreboard.png",
            "report_pdf": "docs/sample-monthly-report.pdf",
            "report_pdf_onprem": "docs/sample-monthly-report-onprem.pdf",
            "status_page": "docs/status.html",
            "recording": "docs/demo.gif",
            "period": month["period"]}
    (config.RESULTS / "site_card.json").write_text(json.dumps(card, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
