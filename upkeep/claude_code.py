"""A DSPy language model that answers through the Claude Code CLI in print mode (`claude -p`), instead of the
raw API. Used for the cloud comparison, so it runs on a Claude subscription with no API key.

Model names look like "claudecode/claude-haiku-5-5". Each call starts a fresh, tool-less Claude Code session in an
empty folder, with the task's own instructions as the whole system prompt. Claude Code still adds a little
overhead to every call (about 1,400 input tokens); those tokens are counted in the cost too, so the cost at
list price is slightly high rather than low. Claude Code does not expose temperature, so answers can vary a
little between runs.
"""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import dspy
import litellm

PREFIX = "claudecode/"


class ClaudeCodeLM(dspy.BaseLM):
    def __init__(self, model, max_tokens=700, timeout=300):
        super().__init__(model=model, model_type="chat", temperature=0.0, max_tokens=max_tokens, cache=False)
        self.cli = shutil.which("claude")
        if not self.cli:
            raise SystemExit("the claude CLI (Claude Code) is not on PATH")
        self.timeout = timeout
        self.workdir = tempfile.mkdtemp(prefix="upkeep-cc-")   # empty folder: no project files or CLAUDE.md
        self.cli_cost_usd = 0.0

    def forward(self, prompt=None, messages=None, **kwargs):
        messages = messages or [{"role": "user", "content": prompt}]
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        user = "\n\n".join(f"{m['content']}" for m in messages if m["role"] != "system")
        # The instructions go in a file: on Windows `claude` is a .cmd shim, and cmd.exe cuts a command-line
        # argument at its first line break, so a multi-line --system-prompt would arrive as its first line only.
        sp = Path(self.workdir) / "system-prompt.txt"
        sp.write_text(system or "You are a helpful assistant.", encoding="utf-8")
        cmd = [self.cli, "-p", "--model", self.model.split("/", 1)[1], "--output-format", "json", "--tools", "",
               "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "",
               "--system-prompt-file", str(sp)]
        out = subprocess.run(cmd, input=user, capture_output=True, text=True, encoding="utf-8",
                             cwd=self.workdir, timeout=self.timeout)
        data = json.loads(out.stdout)
        if data.get("is_error"):
            raise RuntimeError(f"claude -p failed: {data.get('result', '')[:200]}")
        u = data.get("usage", {})
        tok_in = (u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                  + u.get("cache_read_input_tokens", 0))
        tok_out = u.get("output_tokens", 0)
        self.cli_cost_usd += data.get("total_cost_usd") or 0.0
        return litellm.ModelResponse(
            model=self.model,
            choices=[{"index": 0, "finish_reason": "stop", "message": {"role": "assistant",
                                                                        "content": data.get("result", "")}}],
            usage={"prompt_tokens": tok_in, "completion_tokens": tok_out, "total_tokens": tok_in + tok_out})
