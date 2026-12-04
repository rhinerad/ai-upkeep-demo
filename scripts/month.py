"""The sample month: turn the measured test results into one month at a client office.

The volume is SIMULATED (a seeded random number of emails and documents per working day, around the
assumptions in office.toml). Everything else is measured: the share of items needing no correction, and the
running cost per item, both come from the drill's test runs of whichever setup was live on that day.

Output: results/month.json
"""
import calendar
import datetime as dt
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402


def drill(step):
    return json.loads((config.RESULTS / "drill" / f"{step}.json").read_text(encoding="utf-8"))


def poisson(rng, mean):
    # Knuth's method; fine for means under a few hundred
    import math
    L, k, p = math.exp(-mean), 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


def main():
    office = config.office()
    base, sw, fx = drill("baseline"), drill("swap"), drill("fix")
    hist = harness.history()
    live_ev = next((e for e in hist if e["kind"] == "change_live"), None)
    change_day = dt.date.fromisoformat((live_ev or hist[-1])["time"][:10])
    year, month = change_day.year, change_day.month
    days = [dt.date(year, month, d) for d in range(1, calendar.monthrange(year, month)[1] + 1)]
    workdays = [d for d in days if d.weekday() < 5]
    rng = random.Random(f"{year}-{month}-{office['name']}")

    # Which setup was live, and its measured test results, per job
    before = {j: {"model": base["model"], "prompt": f"{j}-office", "run": base["jobs"][j]["run"]} for j in TASKS}
    after = {}
    if fx.get("needed") and fx.get("passed"):
        runs = {e["run_id"]: e for e in hist if e["kind"] == "test_run"}
        for j in TASKS:
            live = fx["live"][j]
            run = next(e for e in hist if e["kind"] == "test_run" and e["model"] == live["model"]
                       and e["prompt"] == live["prompt"] and e["task"] == j and e["split"] == "test"
                       and e["step"] in ("swap", "fix"))
            after[j] = {"model": live["model"], "prompt": live["prompt"], "run": runs[run["run_id"]]}
    else:
        after = before

    jobs = {}
    for j, task in TASKS.items():
        mean = office["volume"]["emails_per_workday" if j == "email" else "documents_per_workday"]
        n_before = n_after = ok_before = ok_after = 0.0
        for d in workdays:
            n = poisson(rng, mean)
            if d < change_day:
                n_before += n
            else:
                n_after += n
        rb, ra = before[j]["run"], after[j]["run"]
        ok_before = n_before * rb["scores"]["no_correction"] / 100
        ok_after = n_after * ra["scores"]["no_correction"] / 100
        total = int(n_before + n_after)
        cost = (n_before * (rb["local_cost_per_1000"] or 0) + n_after * (ra["local_cost_per_1000"] or 0)) / 1000
        jobs[j] = {"label": task.LABEL, "item": task.ITEM, "handled": total,
                   "no_correction_pct": round(100 * (ok_before + ok_after) / total, 1) if total else None,
                   "needing_correction": round(total - ok_before - ok_after),
                   "before": {"model": before[j]["model"], "prompt": before[j]["prompt"], "items": int(n_before),
                              "no_correction": rb["scores"]["no_correction"]},
                   "after": {"model": after[j]["model"], "prompt": after[j]["prompt"], "items": int(n_after),
                             "no_correction": ra["scores"]["no_correction"]},
                   "local_cost": round(cost, 2),
                   "tokens_per_item": {"in": ra["tokens_in_per_item"], "out": ra["tokens_out_per_item"]}}

    prices = config.load_toml("data/vendor_dates.toml")["price"]
    cloud = []
    for p in prices:
        c = sum(jobs[j]["handled"] * (jobs[j]["tokens_per_item"]["in"] * p["input"]
                                      + jobs[j]["tokens_per_item"]["out"] * p["output"]) / 1e6 for j in jobs)
        cloud.append({"vendor": p["vendor"], "model": p["model"], "month_estimate": round(c, 2)})
    out = {
        "period": f"{calendar.month_name[month]} {year}", "year": year, "month": month,
        "workdays": len(workdays), "change_day": change_day.isoformat(),
        "simulated_volume": True,
        "jobs": jobs,
        "cost": {"local_total": round(sum(v["local_cost"] for v in jobs.values()), 2),
                 "budget": config.load_toml("costs.toml")["budget"]["monthly_model_spend"],
                 "electricity_per_kwh": config.load_toml("costs.toml")["local"]["electricity_per_kwh"],
                 "device": after[next(iter(after))]["run"].get("device"),
                 "watts": after[next(iter(after))]["run"].get("watts"),
                 "cloud_same_volume": cloud},
        "regression_caught": sw.get("regression"),
    }
    (config.RESULTS / "month.json").write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps({k: out[k] for k in ("period", "workdays", "change_day", "cost")}, indent=1))


if __name__ == "__main__":
    main()
