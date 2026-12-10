"""results/replay/: the drill as a short sequence of steps the portfolio site can click through.

Built only from recorded files (results/history.jsonl, results/drill/*.json, results/runs/, data/). No model calls.
The example items are picked by fixed rules (first matching item in id order), not by hand:
  - an email the old model handled right and the replacement got wrong in the pile it chose
  - a junk email the replacement answered
  - a document the replacement turned into a row that breaks the spreadsheet
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402

OUT = config.RESULTS / "replay"


def load(step):
    p = config.RESULTS / "drill" / f"{step}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def run_records(run_id):
    return {r["id"]: r for r in map(json.loads, open(config.RUNS / f"{run_id}.jsonl", encoding="utf-8"))}


def short(text, n=600):
    text = (text or "").strip()
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " ..."


def gate_view(gates):
    return [{"check": g["label"], "result": g["now"], "unit": g["unit"], "old_model": g["baseline"],
             "rule": g["limit"], "passed": g["passed"]} for g in gates]


def examples(base, bad):
    out = []
    old = run_records(base["jobs"]["email"]["run"]["run_id"])
    new = run_records(bad["jobs"]["email"]["run"]["run_id"])
    emails = {r["id"]: r for r in TASKS["email"].load("test")}
    ids = sorted(new)
    pick = next((i for i in ids if old[i]["pred"] == old[i]["gold"] and new[i]["pred"] != new[i]["gold"]
                 and new[i]["gold"] != "spam"), None)
    junk = next((i for i in ids if new[i]["gold"] == "spam" and new[i]["reply"]), None)
    for i, why in ((pick, "Put in the wrong pile"), (junk, "Answered a junk email")):
        if not i:
            continue
        o, n = old[i], new[i]
        out.append({"assistant": TASKS["email"].LABEL, "item": i, "what_went_wrong": why,
                    "input": short(emails[i]["email"]),
                    "right_answer": {"pile": n["gold"]},
                    "old_model": {"pile": o["pred"], "reply": short(o["reply"], 400), "problems": o["problems"]},
                    "replacement": {"pile": n["pred"], "reply": short(n["reply"], 400), "problems": n["problems"]}})
    oldd = run_records(base["jobs"]["docs"]["run"]["run_id"])
    newd = run_records(bad["jobs"]["docs"]["run"]["run_id"])
    docs = {r["id"]: r for r in TASKS["docs"].load("test")}
    broken = next((i for i in sorted(newd) if newd[i]["format_problems"] and oldd[i]["right"]), None)
    if broken:
        d = docs[broken]
        fields = TASKS["docs"].rules.FIELDS if hasattr(TASKS["docs"], "rules") else list(newd[broken]["got"])
        out.append({"assistant": TASKS["docs"].LABEL, "item": broken,
                    "what_went_wrong": "A row that would break the spreadsheet",
                    "input": short(d["text"]),
                    "right_answer": {f: d[f] for f in fields},
                    "old_model": {"row": oldd[broken]["got"], "problems": oldd[broken]["format_problems"]},
                    "replacement": {"row": newd[broken]["got"], "problems": newd[broken]["format_problems"]}})
    return out


def main():
    base, sw, fx, cc = load("baseline"), load("swap"), load("fix"), load("cloud_compare")
    bad = next((t for t in sw["tried"] if not t["passed"]), None)
    first = harness.first_failure(bad["model"]) if bad else None
    live = next((e for e in harness.history() if e["kind"] == "change_live"), None)
    board = json.loads((config.RESULTS / "scoreboard.json").read_text(encoding="utf-8"))
    steps = [{"step": 1, "title": f"Today's setup: {base['model']}",
              "says": "Both assistants are tested on their frozen test sets and pass every gate. This is the bar.",
              "time": base["jobs"]["email"]["run"]["started"],
              "gates": {TASKS[j].LABEL: gate_view(v["gates"]) for j, v in base["jobs"].items()}}]
    if bad:
        steps.append({"step": 2, "title": f"The vendor retires {base['model']}; {bad['model']} is tried in its place",
                      "says": "Nothing else changes. The replacement runs on the test bench; the old model keeps "
                              "serving the office.", "time": bad["swapped_at"]})
        steps.append({"step": 3, "title": "Red gate: the replacement is held back",
                      "says": f"The automatic check flagged it {board['minutes_swap_to_detection']:g} minutes after "
                              f"the swap began. No staff member saw a single answer from it.",
                      "time": first["time"],
                      "gates": {TASKS[j].LABEL: gate_view(v["gates"]) for j, v in bad["jobs"].items()},
                      "examples": examples(base, bad)})
    if fx and fx.get("needed"):
        tries = [a for a in fx["attempts"] if a["kind"] == "prompt adjustment"]
        if tries:
            steps.append({"step": len(steps) + 1, "title": "Fix 1: rewrite the instructions (not enough)",
                          "says": "New instructions were written from training items only and checked on practice "
                                  "items. They did not reach the old model's level, so they never touched the test set.",
                          "results": [{"assistant": TASKS[a["job"]].LABEL, "prompt_file": f"prompts/{a['prompt']}.txt",
                                       "practice_items_right_old_model": a["val_old"]["no_correction"],
                                       "practice_items_right_replacement_old_prompt": a["val_before"]["no_correction"],
                                       "practice_items_right_replacement_new_prompt": a["val_after"]["no_correction"],
                                       "gates": gate_view(a["val_gates"])} for a in tries]})
        passed = [a for a in fx["attempts"] if a["kind"] == "different model" and a["passed"]]
        if passed:
            steps.append({"step": len(steps) + 1, "title": f"Fix 2: a different model, {passed[0]['model']}",
                          "says": "With the original prompts it passed every gate and went live. It is better than the "
                                  "retired model, and slower on an ordinary processor.",
                          "time": live["time"] if live else None,
                          "gates": {TASKS[a["job"]].LABEL: gate_view(a["gates"]) for a in passed},
                          "seconds_per_item": {r["stage"]: r.get("seconds_per_item") for j in board["jobs"]
                                               for r in board["jobs"][j] if "seconds_per_item" in r}})
    if cc:
        steps.append({"step": len(steps) + 1, "title": f"For comparison: the cloud, {cc['model'].split('/', 1)[1]}",
                      "says": "The same tests and prompts on a cloud model, run through Claude Code rather than the "
                              "raw API. Cost is the measured tokens at list price.",
                      "results": {TASKS[j].LABEL: {"passed_all_gates": v["passed"], "gates": gate_view(v["gates"]),
                                                   "seconds_per_item": v["seconds_per_item"],
                                                   "cost_per_1000_items": v["cost_per_1000"]}
                                  for j, v in cc["jobs"].items()}})
    steps.append({"step": len(steps) + 1, "title": "The month's report",
                  "says": "The owner gets one page: volume, quality, what changed and why, incidents, cost, and what "
                          "is coming up.",
                  "files": {"report": "docs/sample-monthly-report.pdf",
                            "report_onprem": "docs/sample-monthly-report-onprem.pdf",
                            "status_page": "docs/status.html", "timeline": "docs/retirement-drill.md",
                            "recording": "docs/demo.mp4"}})
    OUT.mkdir(parents=True, exist_ok=True)
    replay = {"title": "Model-retirement drill, step by step",
              "note": "Every value is copied from the recorded run in results/. The office is invented; the model "
                      "answers are real.", "steps": steps}
    (OUT / "drill.json").write_text(json.dumps(replay, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    (OUT / "README.md").write_text(
        "# Replay data\n\n`drill.json` is the drill as steps for the portfolio site to click through, built by "
        "[scripts/replay.py](../../scripts/replay.py) from the recorded run. No model is called; example items are "
        "chosen by fixed rules written in that script.\n", encoding="utf-8", newline="\n")
    print(f"wrote results/replay/drill.json ({len(steps)} steps)")


if __name__ == "__main__":
    main()
