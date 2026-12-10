"""Cloud side of the drill.

  python scripts/cloud_drill.py --compare      the frozen test sets on the cloud comparison model (Claude Haiku
                                               5.5 through the Claude Code CLI), gated against the local baseline.
                                               Needs UPKEEP_ALLOW_CLOUD=1; otherwise it skips. Writes
                                               results/drill/cloud_compare.json

A cloud model version change (for example a Gemini Flash-Lite version being retired), written but not run:

  python scripts/cloud_drill.py --estimate     no API calls: estimate what the drill would cost
  python scripts/cloud_drill.py --run          run it (needs the provider's API key in the environment and
                                               UPKEEP_ALLOW_CLOUD=1; stops before going over the cap)

The models are set in drill.toml under [cloud]. Results go to results/drill/cloud.json and history.jsonl.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, gates, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402


def estimate(cfg):
    hist = [e for e in harness.history() if e["kind"] == "test_run" and e["split"] == "test"]
    per_job = {}
    for job in TASKS:
        runs = [e for e in hist if e["task"] == job]
        if not runs:
            sys.exit("run the local drill first: its token counts are used for the estimate")
        per_job[job] = (max(e["tokens_in_per_item"] for e in runs), max(e["tokens_out_per_item"] for e in runs))
    out, total = [], 0.0
    for model in (cfg["retiring_model"], cfg["replacement"]):
        pin, pout = harness.cloud_price(model)
        for job, (tin, tout) in per_job.items():
            n = len(TASKS[job].load("test")) + 1                      # +1 warm-up call
            c = n * (tin * pin + tout * pout) / 1e6
            total += c
            out.append({"model": model, "job": job, "items": n, "est_cost": round(c, 4)})
    # a fix round (validation + test again) can roughly double the replacement's share
    worst = round(total * 2, 2)
    res = {"checked_prices_on": config.load_toml("data/vendor_dates.toml")["checked_on"], "runs": out,
           "estimate_one_pass": round(total, 2), "estimate_with_fix_round": worst,
           "cap": config.load_toml("costs.toml")["budget"]["cloud_drill_cap"],
           "note": "Estimate from the local models' token counts; cloud tokenizers differ, so treat it as rough."}
    (config.RESULTS / "cloud_estimate.json").write_text(json.dumps(res, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(res, indent=1))
    return res


def run(cfg):
    cap = config.load_toml("costs.toml")["budget"]["cloud_drill_cap"]
    est = estimate(cfg)
    if est["estimate_with_fix_round"] > cap:
        sys.exit(f"estimated cost ${est['estimate_with_fix_round']} is over the ${cap} cap in costs.toml")
    spent, res = 0.0, {"baseline": {}, "swap": {}}
    for step, model in (("baseline", cfg["retiring_model"]), ("swap", cfg["replacement"])):
        for job in TASKS:
            r = harness.run(job, model, f"{job}-office", step=f"cloud_{step}", note="cloud drill")
            spent += r["cloud_cost"]
            base = res["baseline"].get(job, {}).get("scores")
            g = gates.check(job, r["scores"], base or r["scores"])
            harness.log({"kind": "gate_check", "step": f"cloud_{step}", "task": job, "model": model,
                         "prompt": f"{job}-office", "run_id": r["run_id"], "passed": gates.passed(g), "gates": g})
            res[step][job] = {"scores": r["scores"], "gates": g, "passed": gates.passed(g), "cost": r["cloud_cost"]}
            print(f"{step} {job} {model}: {'PASS' if gates.passed(g) else 'FAIL'}  (spent so far ${spent:.2f})")
            if spent > cap:
                sys.exit(f"stopped: spend ${spent:.2f} passed the ${cap} cap")
    res["spent"] = round(spent, 4)
    (config.RESULTS / "drill" / "cloud.json").write_text(json.dumps(res, indent=1), encoding="utf-8", newline="\n")


def compare(cfg):
    import os
    out_path = config.RESULTS / "drill" / "cloud_compare.json"
    if os.environ.get("UPKEEP_ALLOW_CLOUD") != "1":
        print("cloud comparison skipped: set UPKEEP_ALLOW_CLOUD=1 to allow it (it uses a Claude subscription)")
        return
    model = cfg["comparison_model"]
    cap = config.load_toml("costs.toml")["budget"]["cloud_drill_cap"]
    base = json.loads((config.RESULTS / "drill" / "baseline.json").read_text(encoding="utf-8"))
    res, spent = {"model": model, "via": "Claude Code CLI in print mode (claude -p), not the raw API",
                  "jobs": {}}, 0.0
    for job in TASKS:
        r = harness.run(job, model, f"{job}-office", step="cloud_compare",
                        note="cloud comparison through Claude Code, original prompt")
        spent += r["cloud_cost"] or 0
        recs = [json.loads(x) for x in open(config.RUNS / f"{r['run_id']}.jsonl", encoding="utf-8")]
        failed_calls = sum(str(x.get("raw", "")).startswith("<error") or any(
            "unparseable" in p for p in x.get("format_problems", [])) for x in recs)
        if failed_calls > 2:
            sys.exit(f"{failed_calls} calls to {model} failed (for example a usage limit or sign-in problem): "
                     f"not a model result, so nothing is saved. Remove run {r['run_id']} and try again later.")
        g = gates.check(job, r["scores"], base["jobs"][job]["run"]["scores"])
        harness.log({"kind": "gate_check", "step": "cloud_compare", "task": job, "model": model,
                     "prompt": f"{job}-office", "run_id": r["run_id"], "passed": gates.passed(g), "gates": g})
        res["jobs"][job] = {"scores": r["scores"], "gates": g, "passed": gates.passed(g),
                            "seconds_per_item": r["seconds_per_item"], "cost_list_price": r["cloud_cost"],
                            "cost_per_1000": r["cloud_cost_per_1000"], "tokens_in_per_item": r["tokens_in_per_item"],
                            "tokens_out_per_item": r["tokens_out_per_item"], "run_id": r["run_id"]}
        print(f"{job} on {model}: {'PASS' if gates.passed(g) else 'FAIL'}  "
              f"(list-price cost so far ${spent:.3f})")
        for x in g:
            print(f"   {'ok  ' if x['passed'] else 'FAIL'} {x['label']}: {x['now']} ({x['limit']})")
        if spent > cap:
            sys.exit(f"stopped: spend ${spent:.2f} passed the ${cap} cap")
    res["cost_list_price_total"] = round(spent, 4)
    out_path.write_text(json.dumps(res, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--compare", action="store_true")
    g.add_argument("--estimate", action="store_true")
    g.add_argument("--run", action="store_true")
    a = ap.parse_args()
    cfg = config.load_toml("drill.toml")["cloud"]
    compare(cfg) if a.compare else estimate(cfg) if a.estimate else run(cfg)
