"""Pass/fail gates, read from gates.toml. A run is compared with the approved baseline for the same task.

Gate kinds:
  max_drop = N   the score may fall by at most N points from the baseline
  max_rise = N   a count may rise by at most N from the baseline (0 = must not rise)
  max = N        an absolute ceiling, whatever the baseline was
"""
from . import config
from .tasks import TASKS


def load():
    return config.load_toml("gates.toml")


def check(task_name, scores, baseline):
    task = TASKS[task_name]
    out = []
    for metric, rule in load()[task_name].items():
        label, unit, _ = task.METRICS[metric]
        now, before = scores.get(metric), baseline.get(metric)
        if "max_drop" in rule:
            ok = now is not None and now >= before - rule["max_drop"]
            limit = f"no more than {rule['max_drop']:g} points below {before:g}%"
        elif "max_rise" in rule:
            ok = now is not None and now <= before + rule["max_rise"]
            limit = f"no more than {before + rule['max_rise']:g}" if rule["max_rise"] else f"must not rise above {before:g}"
        else:
            ok = now is not None and now <= rule["max"]
            limit = f"at most {rule['max']:g}"
        out.append({"metric": metric, "label": label, "unit": unit, "baseline": before, "now": now,
                    "limit": limit, "passed": bool(ok)})
    return out


def passed(results):
    return all(g["passed"] for g in results)
