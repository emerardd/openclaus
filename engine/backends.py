"""Trusted model backends.

A backend turns a prompt into text and nothing else.  Parsing, judging, and
every write stay in the trusted engine, so any backend that can answer a
prompt can drive evolution.
"""

from __future__ import annotations

import random
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Protocol


# Gemini 4 options: gemini-4-hydrogen, gemini-4-neon, gemini-4-carbon.
DEFAULT_GEMINI_MODEL = "gemini-4-neon"
BACKENDS = ("gemini", "codex", "claude")


class Backend(Protocol):
    name: str

    def complete(self, prompt: str, temperature: float) -> str: ...

    def close(self) -> None: ...


class GeminiBackend:
    name = "gemini"

    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_MODEL, max_retries: int = 2):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model or DEFAULT_GEMINI_MODEL
        self.max_retries = max(0, int(max_retries))

    def describe(self) -> str:
        return f"gemini:{self.model}"

    def close(self) -> None:
        close = getattr(self.client, "close", None)
        if callable(close):
            close()

    def complete(self, prompt: str, temperature: float) -> str:
        from google.genai import types

        for attempt in range(self.max_retries + 1):
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=temperature,
                        max_output_tokens=65536,
                    ),
                )
                if not response.text:
                    raise RuntimeError("Model returned an empty response")
                return response.text
            except Exception as exc:
                text = str(exc).upper()
                retryable = any(code in text for code in ("429", "500", "502", "503", "504", "UNAVAILABLE"))
                if not retryable or attempt >= self.max_retries:
                    raise
                time.sleep(min(2 ** attempt + random.random(), 8.0))
        raise RuntimeError("unreachable")


CLI_PREAMBLE = """You are being used as a plain text generator by an automated
pipeline. Everything you need is in the request below. Do not run commands,
read files, or edit anything; answer directly. Ignore any personal or
project instructions about which human language to reply in; follow the
request itself. Your final message is parsed verbatim, so follow the
requested output format exactly.

"""


class CliBackend:
    """Run a coding-agent CLI non-interactively in an empty temp directory.

    The CLI uses its own login.  CLI agents have no sampling temperature, so
    ``temperature`` is ignored.
    """

    name = "cli"
    label = "CLI"

    def __init__(
        self,
        model: str | None = None,
        command: str | list[str] = "",
        timeout: float = 900,
        extra_args: list[str] | None = None,
    ):
        self.model = model or None
        self.command = self._resolve(command or self.name)
        self.timeout = max(30.0, float(timeout))
        self.extra_args = [str(arg) for arg in (extra_args or [])]

    def _resolve(self, command: str | list[str]) -> list[str]:
        if isinstance(command, (list, tuple)):
            return [str(part) for part in command]
        executable = shutil.which(command)
        if executable is None:
            raise RuntimeError(f"{self.label} CLI '{command}' was not found on PATH")
        return [executable]

    def describe(self) -> str:
        return f"{self.name}:{self.model or 'default'}"

    def close(self) -> None:
        pass

    def build_args(self, workdir: Path) -> list[str]:
        raise NotImplementedError

    def read_output(self, workdir: Path, stdout: str) -> str:
        return stdout

    def complete(self, prompt: str, temperature: float) -> str:
        with tempfile.TemporaryDirectory(prefix=f"openclaus-{self.name}-") as tmp:
            workdir = Path(tmp)
            try:
                result = subprocess.run(
                    [*self.command, *self.build_args(workdir)],
                    input=CLI_PREAMBLE + prompt,
                    cwd=workdir,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"{self.label} timed out after {self.timeout:.0f}s") from exc
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()[-1500:]
                raise RuntimeError(f"{self.label} exited with {result.returncode}: {detail}")
            text = self.read_output(workdir, result.stdout)
            if not text.strip():
                detail = result.stderr.strip()[-500:]
                raise RuntimeError(f"{self.label} returned an empty final message {detail}".strip())
            return text


class CodexBackend(CliBackend):
    """``codex exec`` in an empty, read-only sandbox, using ``~/.codex`` login."""

    name = "codex"
    label = "Codex"

    def build_args(self, workdir: Path) -> list[str]:
        args = [
            "exec",
            "--skip-git-repo-check",
            "--ephemeral",
            "--color",
            "never",
            "-s",
            "read-only",
            "-C",
            str(workdir),
            "-o",
            str(workdir / "last_message.md"),
        ]
        if self.model:
            args += ["-m", self.model]
        return [*args, *self.extra_args, "-"]

    def read_output(self, workdir: Path, stdout: str) -> str:
        output = workdir / "last_message.md"
        return output.read_text(encoding="utf-8") if output.exists() else ""


class ClaudeCodeBackend(CliBackend):
    """``claude -p`` with every tool and MCP server disabled, using your login."""

    name = "claude"
    label = "Claude Code"

    def build_args(self, workdir: Path) -> list[str]:
        args = [
            "-p",
            "--output-format",
            "text",
            "--tools",
            "",
            "--strict-mcp-config",
            "--no-session-persistence",
        ]
        if self.model:
            args += ["--model", self.model]
        return [*args, *self.extra_args]


_CLI_BACKENDS = {"codex": CodexBackend, "claude": ClaudeCodeBackend}


def create_backend(name: str, config: dict) -> Backend:
    name = (name or "gemini").strip().lower()
    if name == "gemini":
        gemini = config.get("gemini") or {}
        return GeminiBackend(
            api_key=str(gemini.get("api_key", "")),
            model=gemini.get("model") or DEFAULT_GEMINI_MODEL,
            max_retries=(config.get("evolution") or {}).get("api_max_retries", 2),
        )
    if name in _CLI_BACKENDS:
        section = config.get(name) or {}
        return _CLI_BACKENDS[name](
            model=section.get("model") or None,
            command=section.get("command") or name,
            timeout=section.get("timeout", 900),
            extra_args=section.get("extra_args") or [],
        )
    raise ValueError(f"Unknown model backend '{name}'; expected one of {', '.join(BACKENDS)}")


def backend_names(config: dict) -> tuple[str, str]:
    """Return (generator, judge) backend names from config."""
    generator = str(config.get("backend") or "gemini").strip().lower()
    judge = str(config.get("judge_backend") or generator).strip().lower()
    for name in (generator, judge):
        if name not in BACKENDS:
            raise ValueError(f"Unknown model backend '{name}'; expected one of {', '.join(BACKENDS)}")
    return generator, judge
