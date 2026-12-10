"""The model-retirement drill, one step at a time (run_all.py runs them in order).

  python scripts/drill.py baseline   the current model on both jobs' frozen test sets; must pass every gate
  python scripts/drill.py swap       the "vendor" retires it: try each replacement (drill.toml) with no other
                                     change, until one fails a gate. Nothing goes live while this runs.
  python scripts/drill.py diagnose   list the failing replacement's mistakes on the training items only
  python scripts/drill.py fix        fix the failing replacement (prompt adjustment, else another model),
                                     re-run, and put it live only when every gate passes

Each step writes results/drill/<step>.json and appends its events to results/history.jsonl.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, gates, harness, llm  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402

DRILL = config.RESULTS / "drill"
JOBS = list(TASKS)


def save(step, obj):
    DRILL.mkdir(parents=True, exist_ok=True)
    (DRILL / f"{step}.json").write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8",
                                        newline="\n")
    return obj


def load(step):
    p = DRILL / f"{step}.json"
    if not p.exists():
        sys.exit(f"run `python scripts/drill.py {step}` first")
    return json.loads(p.read_text(encoding="utf-8"))


def test_and_gate(job, model, prompt, baseline_scores, step, note=""):
    run = harness.run(job, model, prompt, step=step, note=note)
    result = gates.check(job, run["scores"], baseline_scores or run["scores"])
    ok = gates.passed(result)
    harness.log({"kind": "gate_check", "step": step, "task": job, "model": model, "prompt": prompt,
                 "run_id": run["run_id"], "passed": ok, "gates": result})
    flag = "PASS" if ok else "FAIL"
    print(f"== {job} on {model} ({prompt}): {flag}")
    for g in result:
        print(f"   {'ok  ' if g['passed'] else 'FAIL'} {g['label']}: {g['now']} ({g['limit']})")
    return {"run": run, "gates": result, "passed": ok}


def baseline(cfg):
    model = cfg["retiring_model"]
    out = {"model": model, "jobs": {}}
    for job in JOBS:
        out["jobs"][job] = test_and_gate(job, model, f"{job}-office", None, "baseline", "approved setup")
    out["passed"] = all(j["passed"] for j in out["jobs"].values())
    harness.log({"kind": "approved", "step": "baseline", "model": model,
                 "prompts": {j: f"{j}-office" for j in JOBS}, "passed": out["passed"]})
    return save("baseline", out)


def swap(cfg):
    base = load("baseline")
    tried = []
    for cand in cfg["candidates"]:
        ev = harness.log({"kind": "swap", "step": "swap", "from": base["model"], "to": cand,
                          "why": "vendor retirement of the current model (drill)",
                          "live": False, "detail": "new model staged on the test bench; the old one stays live"})
        res = {"model": cand, "swapped_at": ev["time"], "jobs": {}}
        for job in JOBS:
            res["jobs"][job] = test_and_gate(job, cand, f"{job}-office", base["jobs"][job]["run"]["scores"],
                                             "swap", f"replacement candidate {cand}, prompt unchanged")
        res["passed"] = all(j["passed"] for j in res["jobs"].values())
        last = harness.history()[-1]
        res["checked_at"] = last["time"]
        harness.log({"kind": "alert" if not res["passed"] else "swap_verified", "step": "swap", "model": cand,
                     "failed_jobs": [j for j, r in res["jobs"].items() if not r["passed"]],
                     "swapped_at": res["swapped_at"]})
        tried.append(res)
        if not res["passed"]:
            break
    out = {"from": base["model"], "tried": tried,
           "regression": next((t["model"] for t in tried if not t["passed"]), None)}
    if out["regression"] is None:
        print("No candidate failed a gate: the swap is verified safe (see README, 'swap verified safe').")
    return save("swap", out)


def diagnose(cfg):
    """Run the failing replacement on the TRAINING split of each failing job and list its mistakes.
    The prompt fix is written from this file (and the validation split), never from the test set."""
    sw = load("swap")
    cand = sw["regression"]
    if cand is None:
        return save("diagnose", {"needed": False})
    failed = next(t for t in sw["tried"] if t["model"] == cand)
    out = {"needed": True, "model": cand, "jobs": {}}
    for job, res in failed["jobs"].items():
        if res["passed"]:
            continue
        before = harness.run(job, load("baseline")["model"], f"{job}-office", split="train", step="diagnose",
                             note="old model on training items, for comparison")
        after = harness.run(job, cand, f"{job}-office", split="train", step="diagnose",
                            note="failing replacement on training items")
        recs = [json.loads(line) for line in open(config.RUNS / f"{after['run_id']}.jsonl", encoding="utf-8")]
        mistakes = {}
        for r in recs:
            if r["right"]:
                continue
            if job == "email":
                keys = ([f"sorted {r['gold']} as {r['pred']}"] if r["pred"] != r["gold"] else []) + r["problems"]
            else:
                keys = [f"{f} wrong" for f, ok in r["correct"].items() if not ok] + \
                       [p.split(":")[0] for p in r["format_problems"]]
            for k in keys:
                mistakes.setdefault(k, []).append(r["id"])
        out["jobs"][job] = {"old_model_train": before["scores"], "new_model_train": after["scores"],
                            "mistakes": dict(sorted(mistakes.items(), key=lambda kv: -len(kv[1])))}
    return save("diagnose", out)


def fix(cfg):
    base, sw = load("baseline"), load("swap")
    cand = sw["regression"]
    if cand is None:
        return save("fix", {"needed": False})
    failed = next(t for t in sw["tried"] if t["model"] == cand)
    attempts = []
    final = {}
    for job in JOBS:
        if failed["jobs"][job]["passed"]:
            final[job] = {"model": cand, "prompt": f"{job}-office", "result": failed["jobs"][job]}
            continue
        fix_prompt = f"{job}-{cand.replace(':', '_')}-fix"
        done = None
        if (config.PROMPTS / f"{fix_prompt}.txt").exists():
            # Show the adjustment on the validation split first (this is the split it was written against).
            # The adjustment is judged on the validation split first, against the old model on the same items.
            # Only one that passes the gates there is worth a run on the frozen test set.
            val_old = harness.run(job, base["model"], f"{job}-office", split="val", step="fix",
                                  note="validation, old model (the bar to meet)")
            val_before = harness.run(job, cand, f"{job}-office", split="val", step="fix",
                                     note="validation, original prompt")
            val_after = harness.run(job, cand, fix_prompt, split="val", step="fix",
                                    note="validation, adjusted prompt")
            val_gates = gates.check(job, val_after["scores"], val_old["scores"])
            harness.log({"kind": "gate_check", "step": "fix_validation", "task": job, "model": cand,
                         "prompt": fix_prompt, "run_id": val_after["run_id"], "passed": gates.passed(val_gates),
                         "gates": val_gates, "split": "val"})
            attempt = {"job": job, "kind": "prompt adjustment", "model": cand, "prompt": fix_prompt,
                       "val_old": val_old["scores"], "val_before": val_before["scores"],
                       "val_after": val_after["scores"], "val_gates": val_gates, "passed": False,
                       "gates": val_gates, "tested_on": "validation"}
            if gates.passed(val_gates):
                r = test_and_gate(job, cand, fix_prompt, base["jobs"][job]["run"]["scores"], "fix",
                                  "prompt adjustment, frozen test set")
                attempt.update({"passed": r["passed"], "gates": r["gates"], "run_id": r["run"]["run_id"],
                                "tested_on": "test"})
                if r["passed"]:
                    done = {"model": cand, "prompt": fix_prompt, "result": r}
            else:
                print(f"== {job}: the prompt adjustment fails the gates on the validation items; "
                      f"not spending a test run on it")
            attempts.append(attempt)
        if not done:
            fb = cfg["fallback_model"]
            r = test_and_gate(job, fb, f"{job}-office", base["jobs"][job]["run"]["scores"], "fix",
                              f"different replacement model {fb}")
            attempts.append({"job": job, "kind": "different model", "model": fb, "prompt": f"{job}-office",
                             "passed": r["passed"], "gates": r["gates"], "run_id": r["run"]["run_id"]})
            if r["passed"]:
                done = {"model": fb, "prompt": f"{job}-office", "result": r}
        final[job] = done
    ok = all(v is not None for v in final.values())
    harness.log({"kind": "change_live" if ok else "alert", "step": "fix", "passed": ok,
                 "setup": {j: ({"model": v["model"], "prompt": v["prompt"]} if v else None) for j, v in final.items()}})
    return save("fix", {"needed": True, "candidate": cand, "attempts": attempts, "passed": ok,
                        "live": {j: ({"model": v["model"], "prompt": v["prompt"],
                                      "scores": v["result"]["run"]["scores"]} if v else None)
                                 for j, v in final.items()}})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["baseline", "swap", "diagnose", "fix"])
    a = ap.parse_args()
    cfg = config.load_toml("drill.toml")
    with llm.gpu_lock(f"plan 2 upkeep drill: {a.step}"):
        globals()[a.step](cfg)
