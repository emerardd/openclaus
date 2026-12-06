"""Trusted generation and taste judge, independent of the model backend.

API credentials never enter evolvable modules.  The judge prompt lives here, in
the trusted kernel, so a candidate can change what it writes but not the
standard it is judged by.
"""

from __future__ import annotations

import importlib
import re

from core import prompts
from engine.backends import Backend, backend_names, create_backend
from engine.candidate import parse_goal, parse_model_response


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
    """Generate with one backend and judge with another (or the same)."""

    def __init__(self, generator: Backend, judge: Backend | None = None):
        self.generator = generator
        self.judge_backend = judge or generator

    def describe(self) -> str:
        names = [_describe(self.generator)]
        if self.judge_backend is not self.generator:
            names.append(f"judge {_describe(self.judge_backend)}")
        return ", ".join(names)

    def close(self) -> None:
        self.generator.close()
        if self.judge_backend is not self.generator:
            self.judge_backend.close()

    def refresh_policy(self) -> None:
        """Load the committed prompt module; it was verified before commit."""
        importlib.reload(prompts)

    def generate_improvement(
        self, file_contents: dict[str, str], history: list | None = None
    ) -> tuple[str, dict[str, str]]:
        prompt = prompts.build_improvement_prompt(file_contents, history or [])
        response = self.generator.complete(prompt, temperature=0.7)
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
            response = self.judge_backend.complete(prompt, temperature=0.0)
            won = parse_winner(response) == candidate_label
            accepted = accepted and won
            verdicts.append(
                f"[candidate as {candidate_label}: {'preferred' if won else 'not preferred'}] "
                + response.strip()[-1200:]
            )
        return accepted, "\n\n".join(verdicts)


def create_brain(config: dict) -> Brain:
    generator_name, judge_name = backend_names(config)
    generator = create_backend(generator_name, config)
    judge = generator if judge_name == generator_name else create_backend(judge_name, config)
    return Brain(generator, judge)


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


def _describe(backend: Backend) -> str:
    describe = getattr(backend, "describe", None)
    return describe() if callable(describe) else getattr(backend, "name", "backend")
