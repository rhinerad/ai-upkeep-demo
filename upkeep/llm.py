"""Talking to Ollama, sharing the GPU politely, and measuring power draw while a model runs."""
import contextlib
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

from . import config


def dspy_lm(model, temperature=0.0, max_tokens=700):
    """A DSPy LM for an Ollama model. Thinking is off so every model answers the same way."""
    import dspy

    return dspy.LM("ollama_chat/" + model, api_base=config.OLLAMA_URL, api_key="",
                   temperature=temperature, max_tokens=max_tokens, cache=False, think=False, seed=config.SEED)


def ollama_get(path, timeout=10):
    with urllib.request.urlopen(config.OLLAMA_URL + path, timeout=timeout) as r:
        return json.load(r)


def ollama_post(path, body, timeout=120):
    req = urllib.request.Request(config.OLLAMA_URL + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def model_digest(model):
    """The exact build of a local model, so the history says precisely what ran."""
    for m in ollama_get("/api/tags").get("models", []):
        if m["name"] == model or m["name"] == model + ":latest":
            return m.get("digest", "")[:12]
    return None


def unload(model):
    with contextlib.suppress(Exception):
        ollama_post("/api/generate", {"model": model, "keep_alive": 0})


# ---- the shared GPU ----

def _alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _busy_processes():
    """Other GPU jobs that may not use the lock file: training, replay evals, a ComfyUI render server,
    or simply a card that is already working hard."""
    found = []
    try:
        import psutil
        for p in psutil.process_iter(["pid", "cmdline"]):
            args = [a.lower() for a in (p.info.get("cmdline") or [])]
            script = os.path.basename(args[1]) if len(args) > 1 else ""
            if p.info["pid"] == os.getpid() or not args or not args[0].endswith(("python.exe", "python")):
                continue
            if script.startswith(("replay_eval", "train_")) or (script == "main.py" and "comfyui" in args[1]):
                found.append(p.info["pid"])
    except ImportError:
        pass
    # Utilization is reported but does not block: an always-on service (for example an image-captioning
    # server) can keep the card busy all day, and this job is light inference only.
    r = gpu_utilization()
    if r is not None and r > 20:
        print(f"note: GPU already {r}% busy with another service; timings will be slower than on a quiet card",
              flush=True)
    return found


def gpu_utilization():
    if not shutil.which("nvidia-smi"):
        return None
    out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout.strip().splitlines()
    return int(out[0]) if out and out[0].strip().isdigit() else None


def _lock_holder(lock):
    if not os.path.exists(lock):
        return None
    try:
        info = json.load(open(lock, encoding="utf-8"))
    except (OSError, ValueError):
        return "unreadable lock"
    pid = info.get("pid")
    if isinstance(pid, int) and not _alive(pid):
        return None                                   # stale lock from a process that has ended
    return info


@contextlib.contextmanager
def gpu_lock(note="plan 2 upkeep drill"):
    """Hold the shared GPU lock file (if GPU_LOCK_FILE is set) for the length of a GPU job."""
    lock = config.GPU_LOCK_FILE
    waited = False
    while True:
        holder = _lock_holder(lock) if lock else None
        busy = _busy_processes()
        if not holder and not busy:
            break
        if not waited:
            print(f"GPU in use ({holder or 'busy processes ' + str(busy)}); waiting...", flush=True)
            waited = True
        time.sleep(30)
    if lock:
        with open(lock, "w", encoding="utf-8") as f:
            json.dump({"plan": 2, "pid": os.getpid(), "job": note,
                       "started": dt.datetime.now().isoformat(timespec="seconds")}, f)
    try:
        yield
    finally:
        if lock:
            with contextlib.suppress(OSError, ValueError):
                if json.load(open(lock, encoding="utf-8")).get("pid") == os.getpid():
                    os.remove(lock)


# ---- power and temperature ----

def gpu_reading():
    """One nvidia-smi reading, or None on a machine without an NVIDIA card."""
    if not shutil.which("nvidia-smi"):
        return None
    out = subprocess.run(["nvidia-smi", "--query-gpu=power.draw,temperature.gpu,memory.used,memory.total,name,"
                          "driver_version", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout.strip().splitlines()
    if not out:
        return None
    p = [x.strip() for x in out[0].split(",")]
    num = lambda v: float(v) if v.replace(".", "", 1).isdigit() else None  # noqa: E731
    return {"watts": num(p[0]), "temp_c": num(p[1]), "mem_used_mb": num(p[2]), "mem_total_mb": num(p[3]),
            "gpu": p[4], "driver": p[5]}


class PowerMeter:
    """Samples GPU power once a second in the background while a test run is going."""

    def __init__(self):
        self.samples, self.temps, self._stop = [], [], threading.Event()

    def __enter__(self):
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()
        return self

    def _loop(self):
        while not self._stop.is_set():
            r = gpu_reading()
            if r and r["watts"] is not None:
                self.samples.append(r["watts"])
                self.temps.append(r["temp_c"])
            self._stop.wait(1.0)

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join(timeout=5)

    @property
    def mean_watts(self):
        return round(sum(self.samples) / len(self.samples), 1) if self.samples else None

    @property
    def max_temp(self):
        return max(self.temps) if self.temps else None
