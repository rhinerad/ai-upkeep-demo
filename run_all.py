"""One command for the whole drill and the reports: python run_all.py

Steps that already have output are skipped, so you can stop and re-run. Pass --fresh to redo everything
(this clears results/history.jsonl and re-runs every model; needs Ollama and the models in drill.toml).
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable

STEPS = [
    ("drill 1: baseline on the current model", [PY, "scripts/drill.py", "baseline"], "results/drill/baseline.json"),
    ("drill 2: the vendor retires it; try replacements", [PY, "scripts/drill.py", "swap"], "results/drill/swap.json"),
    ("drill 3: diagnose on training items", [PY, "scripts/drill.py", "diagnose"], "results/drill/diagnose.json"),
    ("drill 4: fix and re-test", [PY, "scripts/drill.py", "fix"], "results/drill/fix.json"),
    ("cloud comparison (Claude Haiku via Claude Code; skipped unless UPKEEP_ALLOW_CLOUD=1)",
     [PY, "scripts/cloud_drill.py", "--compare"], "results/drill/cloud_compare.json"),
    ("the sample month", [PY, "scripts/month.py"], "results/month.json"),
    ("routine and machine checks", [PY, "scripts/routine_checks.py"], "results/checks.done"),
    ("weekly spot-check sheet", [PY, "scripts/weekly_sample.py"], "results/spot-check/sheet-graded.csv"),
    ("scoreboard, chart and site card", [PY, "scripts/scoreboard.py"], None),
    ("monthly report PDFs", [PY, "scripts/report.py"], None),
    ("replay data for the site", [PY, "scripts/replay.py"], None),
    ("status page", [PY, "scripts/status_page.py"], None),
    ("drill write-up", [PY, "scripts/writeup.py"], None),
    ("90-second recording", [PY, "scripts/recording.py"], "docs/demo.mp4"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()
    if a.fresh:
        for p in ("results/drill", "results/runs", "results/spot-check"):
            shutil.rmtree(ROOT / p, ignore_errors=True)
        for p in ("results/history.jsonl", "results/month.json", "results/checks.done"):
            (ROOT / p).unlink(missing_ok=True)
    for name, cmd, done in STEPS:
        if done and (ROOT / done).exists():
            print(f"== skip: {name} ({done} exists)")
            continue
        print(f"== {name}", flush=True)
        subprocess.run(cmd, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
