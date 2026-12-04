"""The weekly spot-check: pull 20 recent items for a person at the office to check, on a simple sheet.

In a client install the 20 items come from the last week's mail and documents. In this demo they are drawn
from the frozen test items, as answered by the setup that is live now. Two files are written:

  results/spot-check/sheet-blank.csv    what the office manager gets: what the assistant did, a PASS/FAIL column
  results/spot-check/sheet-graded.csv   the same sheet graded against the answer key, standing in for the person

The graded result (n of 20 passed) goes into the monthly report as the error spot-check.
"""
import csv
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402

OUT = config.RESULTS / "spot-check"


def main():
    month = json.loads((config.RESULTS / "month.json").read_text(encoding="utf-8"))
    hist = harness.history()
    rows = []
    for job in TASKS:
        live = month["jobs"][job]["after"]
        run = [e for e in hist if e["kind"] == "test_run" and e["task"] == job and e["model"] == live["model"]
               and e["prompt"] == live["prompt"] and e["split"] == "test"][-1]
        preds = [json.loads(line) for line in open(config.RUNS / f"{run['run_id']}.jsonl", encoding="utf-8")]
        rows += [(job, p) for p in preds]
    rng = random.Random(f"spot-check-{month['period']}")
    pick = rng.sample(rows, 20)
    OUT.mkdir(parents=True, exist_ok=True)
    blank = [["#", "assistant", "item", "what the assistant did", "PASS or FAIL", "note"]]
    graded = [blank[0][:4] + ["result (answer key)", "what was wrong"]]
    for i, (job, p) in enumerate(pick, 1):
        if job == "email":
            did = f"sorted as {p['pred'] or '(unreadable)'}; " + ("no reply drafted" if not p["reply"] else
                                                                 "drafted: " + p["reply"][:90].replace("\n", " ") + "...")
            wrong = ([f"should be {p['gold']}"] if p["pred"] != p["gold"] else []) + p["problems"]
        else:
            did = "; ".join(f"{k}={v}" for k, v in p["got"].items() if k in ("document_number", "date", "total"))
            wrong = [f"{k} wrong" for k, ok in p["correct"].items() if not ok] + p["format_problems"]
        blank.append([i, TASKS[job].LABEL, p["id"], did, "", ""])
        graded.append([i, TASKS[job].LABEL, p["id"], did, "PASS" if p["right"] else "FAIL", "; ".join(wrong)])
    for name, data in (("sheet-blank.csv", blank), ("sheet-graded.csv", graded)):
        with open(OUT / name, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(data)
    passed = sum(r[4] == "PASS" for r in graded[1:])
    harness.log({"kind": "check", "group": "routine", "check": "Weekly spot-check (20 items)",
                 "status": "green" if passed >= 18 else "amber" if passed >= 15 else "red",
                 "detail": f"{passed} of 20 passed (graded against the answer key)", "passed_items": passed})
    print(f"spot-check: {passed} of 20 passed")


if __name__ == "__main__":
    main()
