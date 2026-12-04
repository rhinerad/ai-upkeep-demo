"""Upkeep harness: run frozen test sets against a named model and prompt, check gates, keep a history."""
import os

# litellm (used by DSPy) otherwise downloads its price list from GitHub on import, which can hang for
# minutes on a machine with restricted internet. Local models need no price list.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
