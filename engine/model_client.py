"""Trusted Gemini client and taste judge.

API credentials never enter evolvable modules.  The judge prompt lives here, in
the trusted kernel, so a candidate can change what it writes but not the
standard it is judged by.
"""

from __future__ import annotations

import importlib
import random
import re
import time

from google import genai
from google.genai import types

from core import prompts
from engine.candidate import parse_goal, parse_model_response


# Gemini 4 options: gemini-4-hydrogen, gemini-4-neon, gemini-4-carbon.
DEFAULT_MODEL = "gemini-4-neon"

JUDGE_PROMPT = """You are judging two versions of the evolvable part of OpenClaus, a
system in which an AI repeatedly improves the prompt and notes that guide its
own future generations.

Decide which version you would rather keep and build on. Use your own judgment
and taste: insight, clarity, usefulness to future generations, and whether the
difference is a real improvement rather than churn. Longer is not better by
itself, and neither is adding rules.

Only files that differ are shown. "(absent)" means the file does not exist in
that version.

@@FILES@@

Give a short explanation, then end with a final line that is exactly one of:
WINNER: A
WINNER: B
"""

_WINNER_RE = re.compile(r"^\s*\**\s*WINNER:\s*\**\s*([AB])\b", re.I | re.M)


class Brain:
    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, max_retries: int = 2):
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.max_retries = max(0, int(max_retries))

    def close(self) -> None:
        close = getattr(self.client, "close", None)
        if callable(close):
            close()

    def refresh_policy(self) -> None:
        """Load the committed prompt module; it was verified before commit."""
        importlib.reload(prompts)

    def _call(self, prompt: str, temperature: float) -> str:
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
                delay = min(2 ** attempt + random.random(), 8.0)
                time.sleep(delay)
        raise RuntimeError("unreachable")

    def generate_improvement(
        self, file_contents: dict[str, str], history: list | None = None
    ) -> tuple[str, dict[str, str]]:
        prompt = prompts.build_improvement_prompt(file_contents, history or [])
        response = self._call(prompt, temperature=0.7)
        return parse_goal(response), parse_model_response(response)

    def judge(self, original: dict[str, str], proposed: dict[str, str]) -> tuple[bool, str]:
        """Blind pairwise comparison in both orders; the candidate must win twice."""
        candidate_files = {**original, **proposed}
        paths = sorted(proposed)
        verdicts: list[str] = []
        accepted = True
        for candidate_label, version_a, version_b in (
            ("B", original, candidate_files),
            ("A", candidate_files, original),
        ):
            prompt = JUDGE_PROMPT.replace("@@FILES@@", format_versions(version_a, version_b, paths))
            response = self._call(prompt, temperature=0.0)
            winner = parse_winner(response)
            won = winner == candidate_label
            accepted = accepted and won
            verdicts.append(
                f"[candidate as {candidate_label}: {'preferred' if won else 'not preferred'}] "
                + response.strip()[-1200:]
            )
        return accepted, "\n\n".join(verdicts)


def format_versions(version_a: dict[str, str], version_b: dict[str, str], paths: list[str]) -> str:
    parts = []
    for path in paths:
        for label, files in (("A", version_a), ("B", version_b)):
            content = files.get(path)
            parts.append(
                f"===== Version {label}: {path} =====\n"
                + (content if content is not None else "(absent)")
            )
    return "\n\n".join(parts)


def parse_winner(response: str) -> str | None:
    matches = _WINNER_RE.findall(response)
    return matches[-1].upper() if matches else None
