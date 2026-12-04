"""docs/retirement-drill.md: the drill as a timeline a business owner can follow.

Written from results/history.jsonl and results/drill/*.json; every time and number comes from those files.
"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402


def t(iso):
    return dt.datetime.fromisoformat(iso).strftime("%H:%M")


def minutes(a, b):
    return round((dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)).total_seconds() / 60)


def gate_lines(gates):
    return "; ".join(f"{g['label'].lower()} {g['now']:g}{'%' if g['unit'] == '%' else ''}"
                     f" ({'ok' if g['passed'] else 'FAILED: ' + g['limit']})" for g in gates)


def main():
    r = config.RESULTS / "drill"
    base, sw, fx = (json.loads((r / f"{s}.json").read_text(encoding="utf-8")) for s in ("baseline", "swap", "fix"))
    hist = harness.history()
    cfg = config.load_toml("drill.toml")
    office = config.office()
    day = dt.date.fromisoformat(hist[0]["time"][:10])
    out = [f"# The model-retirement drill, {day:%B %d, %Y}", "",
           f"*{office['name']} is a made-up office. The test results below are real runs of this repo's scripts on "
           f"the sample test sets; nothing was edited by hand. This page is written by "
           f"[scripts/writeup.py](../scripts/writeup.py) from `results/`.*", "",
           "## What happened, in one paragraph", ""]
    bad = next((x for x in sw["tried"] if not x["passed"]), None)
    live = next((e for e in hist if e["kind"] == "change_live"), None)
    if bad:
        alert = next(e for e in hist if e["kind"] == "alert" and e.get("model") == bad["model"])
        failed_jobs = [TASKS[j].LABEL.lower() for j, v in bad["jobs"].items() if not v["passed"]]
        out.append(
            f"The office's two assistants ran on **{base['model']}**. In the drill, its vendor retires it. "
            + (f"We first tried {', '.join(x['model'] for x in sw['tried'] if x['passed'])}, which passed every check. " if any(x['passed'] for x in sw['tried']) else "")
            + f"The replacement **{bad['model']}**, with no other change, **failed the quality gates for the "
            f"{' and the '.join(failed_jobs)}**. The automatic check caught it {minutes(bad['swapped_at'], alert['time'])} "
            f"minutes after the swap started, on the test bench, while the old model was still serving the office. "
            + (f"After a fix it passed every gate and went live {minutes(bad['swapped_at'], live['time'])} minutes "
               f"after the swap began. Staff never handled a single item on the broken setup." if live else
               "No fix passed yet, so the old model stays in service."))
    else:
        out.append(f"Every replacement tried ({', '.join(x['model'] for x in sw['tried'])}) passed every gate: "
                   f"the swap is verified safe, which is also a normal month.")
    out += ["", "## Timeline", "", "| Time | What happened | Who did it |", "|---|---|---|"]
    for e in hist:
        k = e["kind"]
        if k == "gate_check":
            res = "passed every gate" if e["passed"] else "**FAILED** a gate"
            out.append(f"| {t(e['time'])} | {TASKS[e['task']].LABEL} on `{e['model']}` (`{e['prompt']}`): {res}. "
                       f"{gate_lines(e['gates'])} | automatic check |")
        elif k == "approved":
            out.append(f"| {t(e['time'])} | Baseline recorded: `{e['model']}` is the approved setup | automatic check |")
        elif k == "swap":
            out.append(f"| {t(e['time'])} | Vendor retires `{e['from']}`. Replacement `{e['to']}` put on the test "
                       f"bench with no other change; the old model keeps serving the office | upkeep provider |")
        elif k == "alert":
            jobs = ", ".join(TASKS[j].LABEL for j in e.get("failed_jobs", []))
            out.append(f"| {t(e['time'])} | **Red alert**: {jobs or 'the change'} failed. The change is held back "
                       f"| automatic check |")
        elif k == "swap_verified":
            out.append(f"| {t(e['time'])} | `{e['model']}` verified safe on both jobs | automatic check |")
        elif k == "test_run" and e["split"] == "val":
            out.append(f"| {t(e['time'])} | Fix checked on the practice (validation) set: `{e['prompt']}` on "
                       f"`{e['model']}`, {e['scores']['no_correction']:g}% of items right | upkeep provider |")
        elif k == "change_live":
            setup = ", ".join(f"{TASKS[j].LABEL} on `{s['model']}` with `{s['prompt']}`" for j, s in e["setup"].items())
            out.append(f"| {t(e['time'])} | Fixed setup goes live: {setup} | upkeep provider |")
    if fx.get("needed"):
        out += ["", "## The fix", ""]
        for a in fx["attempts"]:
            job = TASKS[a["job"]].LABEL
            if a["kind"] == "prompt adjustment":
                note = cfg.get("fix_notes", {}).get(a["prompt"], "")
                out.append(f"- **{job}, prompt adjustment** ([prompts/{a['prompt']}.txt](../prompts/{a['prompt']}.txt)). "
                           f"{note}. Written by looking only at mistakes on the training and validation items, never the "
                           f"test set. On the validation set, items right went from {a['val_before']['no_correction']:g}% "
                           f"to {a['val_after']['no_correction']:g}%. On the frozen test set: "
                           f"{'passed every gate' if a['passed'] else 'still failed: ' + gate_lines([g for g in a['gates'] if not g['passed']])}.")
            else:
                out.append(f"- **{job}, a different model** (`{a['model']}`, original prompt): "
                           f"{'passed every gate' if a['passed'] else 'failed: ' + gate_lines([g for g in a['gates'] if not g['passed']])}.")
    out += ["", "## Why the drill is set up this way", "",
            "- **The test set is frozen.** The same 80 emails and 80 documents (from the two earlier demos) are "
            "used for every run, and no prompt or fix was written by looking at them.",
            "- **The order of candidates was fixed before any test ran** ([drill.toml](../drill.toml)), so the "
            "regression shown was not picked after the fact.",
            "- **The gates are written down in advance** ([gates.toml](../gates.toml)) in office terms: urgent jobs "
            "missed must not rise, documents fully right may not drop more than 2 points, no row may break the "
            "spreadsheet.",
            "- **Nothing goes live until every gate passes.** A failed swap costs the office nothing, because the old "
            "model keeps working until the new setup is proven.", ""]
    (config.DOCS / "retirement-drill.md").write_text("\n".join(out), encoding="utf-8", newline="\n")
    print("wrote docs/retirement-drill.md")


if __name__ == "__main__":
    main()
