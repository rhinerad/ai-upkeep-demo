"""The regression harness: run a frozen test set against a named model and prompt, score it, log it.

Every run appends one line to results/history.jsonl and saves every answer to results/runs/<run_id>.jsonl.
"""
import datetime as dt
import hashlib
import json
import statistics
import time

from . import config, llm
from .tasks import TASKS


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def log(event):
    """Append one event (a test run, a swap, a gate verdict, a check) to the history file."""
    config.RESULTS.mkdir(exist_ok=True)
    event = {"time": now(), **event}
    with open(config.HISTORY, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def history():
    if not config.HISTORY.exists():
        return []
    return [json.loads(line) for line in open(config.HISTORY, encoding="utf-8") if line.strip()]


def prompt_text(name):
    return (config.PROMPTS / f"{name}.txt").read_text(encoding="utf-8")


def costs():
    return config.load_toml("costs.toml")


def run(task_name, model, prompt, split="test", step="", note=""):
    """Run one task's frozen `split` against `model` with prompt file prompts/<prompt>.txt."""
    import dspy

    task = TASKS[task_name]
    text = prompt_text(prompt)
    rows = task.load(split)
    program = task.make_program(text)
    lm = llm.dspy_lm(model)
    run_id = f"{dt.datetime.now():%Y%m%d-%H%M%S}-{task_name}-{model.replace(':', '_').replace('/', '_')}"
    config.RUNS.mkdir(parents=True, exist_ok=True)
    started = now()
    recs, secs = [], []
    with dspy.context(lm=lm, adapter=dspy.ChatAdapter()):
        task.predict(program, rows[0])                           # warm-up: load the model before timing
        lm.history.clear()
        with llm.PowerMeter() as meter:
            for i, row in enumerate(rows, 1):
                t0 = time.perf_counter()
                rec = task.predict(program, row)
                rec["seconds"] = round(time.perf_counter() - t0, 3)
                secs.append(rec["seconds"])
                recs.append(rec)
                print(f"  {i:3d}/{len(rows)} {task_name} {model:16s} {'ok ' if rec['right'] else 'FIX'} "
                      f"{rec['seconds']:5.2f}s", flush=True)
    with open(config.RUNS / f"{run_id}.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tok_in = sum((h.get("usage") or {}).get("prompt_tokens", 0) or 0 for h in lm.history)
    tok_out = sum((h.get("usage") or {}).get("completion_tokens", 0) or 0 for h in lm.history)
    c = costs()["local"]
    total_s = sum(secs)
    kwh = (meter.mean_watts or 0) * total_s / 3600 / 1000
    record = {
        "kind": "test_run", "step": step, "note": note, "run_id": run_id, "started": started,
        "task": task_name, "model": model, "model_build": llm.model_digest(model), "prompt": prompt,
        "prompt_sha": hashlib.sha256(text.encode()).hexdigest()[:12], "split": split,
        "scores": task.summarize(recs),
        "seconds_per_item": round(statistics.median(secs), 3),
        "total_seconds": round(total_s, 1),
        "tokens_in_per_item": round(tok_in / len(recs)), "tokens_out_per_item": round(tok_out / len(recs)),
        "gpu_mean_watts": meter.mean_watts, "gpu_max_temp_c": meter.max_temp,
        "local_cost_per_1000": round(kwh * c["electricity_per_kwh"] / len(recs) * 1000, 4) if meter.mean_watts else None,
    }
    llm.unload(model)
    return log(record)
