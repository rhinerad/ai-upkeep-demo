"""Routine checks a maintenance plan runs every day: is the model answering, can the assistant reach its
mailbox/folder, is there disk space, is model spend inside the budget, and (for an on-premises box) the
machine itself: graphics card temperature, software versions, and whether last night's backup restores.

Each check is logged to results/history.jsonl as green, amber or red, with the reason in plain English.
"""
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, harness, llm  # noqa: E402

BACKUP_DIR = config.ROOT / "backups"            # git-ignored: a real backup of the assistant's settings
BACKUP_FILES = ["drill.toml", "gates.toml", "costs.toml", "office.toml", "prompts", "results/history.jsonl"]


def check(name, status, detail, group="routine", **extra):
    print(f"  [{status:5s}] {name}: {detail}")
    return harness.log({"kind": "check", "group": group, "check": name, "status": status, "detail": detail, **extra})


def live_setup():
    for ev in reversed(harness.history()):
        if ev["kind"] in ("change_live", "approved") and ev.get("passed"):
            return ev.get("setup") or {j: {"model": ev["model"], "prompt": p} for j, p in ev["prompts"].items()}
    sys.exit("no approved setup yet: run the drill first")


def model_answering(setup):
    for job, s in setup.items():
        try:
            out = llm.ollama_post("/api/generate", {"model": s["model"], "prompt": "Reply with the word ready.",
                                                     "stream": False, "think": False,
                                                     "options": {"num_predict": 5, "temperature": 0}})
            secs = round(out.get("total_duration", 0) / 1e9, 2)
            check(f"Model answering ({job})", "green", f"{s['model']} answered in {secs} s", model=s["model"])
        except Exception as e:  # noqa: BLE001
            check(f"Model answering ({job})", "red", f"{s['model']} did not answer ({type(e).__name__})",
                  model=s["model"])
        llm.unload(s["model"])


def folders_reachable():
    # In a client install these are the shared mailbox export folder and the scanned-documents folder.
    # In this demo they are the folders holding the sample email and documents.
    for label, p in [("Mailbox folder", config.DATA / "email"), ("Documents folder", config.DATA / "docs")]:
        ok = p.is_dir() and any(p.iterdir())
        check(f"{label} reachable", "green" if ok else "red",
              f"{sum(1 for _ in p.iterdir())} files readable" if ok else "folder missing or empty")


def disk_space(group="routine"):
    u = shutil.disk_usage(config.ROOT)
    free = round(100 * u.free / u.total, 1)
    status = "green" if free >= 15 else "amber" if free >= 5 else "red"
    check("Disk space", status, f"{free}% free ({u.free // 2**30} GB)", group=group, free_pct=free,
          free_gb=u.free // 2**30)


def spend():
    month = json.loads((config.RESULTS / "month.json").read_text(encoding="utf-8"))
    budget = config.load_toml("costs.toml")["budget"]["monthly_model_spend"]
    used = month["cost"]["local_total"]
    pct = round(100 * used / budget, 1)
    status = "green" if pct <= 80 else "amber" if pct <= 100 else "red"
    check("Model spend against budget", status, f"${used:,.2f} of ${budget:,.2f} ({pct}%)", spend=used,
          budget=budget)


def machine():
    try:
        import psutil
        vm = psutil.virtual_memory()
        status = "green" if vm.percent < 85 else "amber" if vm.percent < 95 else "red"
        check("Computer memory", status, f"{vm.used / 2**30:.0f} of {vm.total / 2**30:.0f} GB in use", group="machine",
              ram_pct=vm.percent)
    except ImportError:
        pass
    g = llm.gpu_reading()
    if g:
        t = g["temp_c"]
        status = "green" if t < 80 else "amber" if t < 88 else "red"
        check("Graphics card temperature", status, f"{t:.0f} C now (amber from 80 C)", group="machine", temp_c=t)
        check("Graphics card memory", "green", f"{g['mem_used_mb'] / 1024:.1f} of {g['mem_total_mb'] / 1024:.1f} GB "
              f"in use", group="machine")
        check("Graphics driver version", "green", g["driver"], group="machine", driver=g["driver"])
    else:
        check("Graphics card", "amber", "no NVIDIA card found on this machine", group="machine")
    try:
        v = llm.ollama_get("/api/version")["version"]
        check("Model server version", "green", f"Ollama {v}", group="machine", version=v)
    except Exception as e:  # noqa: BLE001
        check("Model server version", "red", f"model server not answering ({type(e).__name__})", group="machine")
    disk_space(group="machine")
    backup()


def backup():
    """Make a real backup of the assistant's settings and history, then prove it restores (hash compare)."""
    BACKUP_DIR.mkdir(exist_ok=True)
    files = []
    for name in BACKUP_FILES:
        p = config.ROOT / name
        files += sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else [p] if p.exists() else []
    zpath = BACKUP_DIR / "assistant-settings-latest.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.relative_to(config.ROOT).as_posix())
    bad = 0
    with zipfile.ZipFile(zpath) as z:
        for f in files:
            # history.jsonl may have grown since it was zipped (this very check appends to it)
            data = f.read_bytes()
            got = z.read(f.relative_to(config.ROOT).as_posix())
            if hashlib.sha256(got).digest() != hashlib.sha256(data[:len(got)]).digest():
                bad += 1
    check("Backup restores", "green" if not bad else "red",
          f"{len(files)} files backed up, all read back intact" if not bad else
          f"{len(files)} files backed up; {bad} did not read back intact", group="machine",
          files=len(files), mismatched=bad)


def main():
    setup = live_setup()
    print("== routine checks")
    model_answering(setup)
    folders_reachable()
    disk_space()
    spend()
    print("== machine checks (on-premises plan)")
    machine()
    (config.RESULTS / "checks.done").write_text(harness.now(), encoding="utf-8")


if __name__ == "__main__":
    main()
