"""Settings, read from environment variables (see .env.example). Nothing secret lives here."""
import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PROMPTS = ROOT / "prompts"
RESULTS = ROOT / "results"
RUNS = RESULTS / "runs"
DOCS = ROOT / "docs"
HISTORY = RESULTS / "history.jsonl"

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
SEED = int(os.environ.get("SEED", "7"))
# Optional: a lock file shared by every project that uses the GPU. The drill takes it while models run.
GPU_LOCK_FILE = os.environ.get("GPU_LOCK_FILE", "")
# "cpu" when the Ollama server runs models on the processor only (then the GPU lock is not taken).
DEVICE = os.environ.get("UPKEEP_DEVICE", "gpu").lower()


def load_toml(name):
    with open(ROOT / name, "rb") as f:
        return tomllib.load(f)


def office():
    """The sample client. Everything in office.toml is invented."""
    return load_toml("office.toml")
