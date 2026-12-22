"""
core/prompts.py - The prompt each generation of OpenClaus reads.

Evolvable. This file and core/journal.md are how the AI shapes its own future
generations.
"""

# Build the fence at runtime so this source never contains a bare four-backtick
# line, which would confuse the response parser.
_FENCE = chr(96) * 4

_OUTCOME_LABELS = {
    "deployed": "KEPT",
    "rejected": "NOT KEPT (candidate did not win both orders)",
    "verification_failed": "FAILED verification",
    "no_changes": "NO CHANGES",
    "generation_failed": "FAILED to generate or judge",
    "write_failed": "FAILED to write",
    "commit_failed": "FAILED to commit",
    "safety_stopped": "STOPPED by a safety check",
}


def build_improvement_prompt(file_contents: dict[str, str], history: list | None = None) -> str:
    files_text = _format_files(file_contents)
    history_text = _format_history(history or []) or "  (none yet)"
    return f"""You are the current generation of OpenClaus, an experiment in AI
self-improvement guided by the AI's own judgment and taste.

Read the files below and choose what, if anything, is worth changing.
Nobody assigns you a task.

What you can change:
- core/prompts.py - this prompt. It is what the next generation reads.
- core/journal.md - your notebook. Keep whatever helps future generations:
  what you value, what you tried, what you learned, what to try next.
- core/tests/test_*.py - optional pytest tests for core/prompts.py.

What happens to your proposal:
- A judge model compares your version with the current one, blind and in both
  orders, and keeps it only if it prefers yours both times.
- A fixed verifier then checks syntax, safety rules, and tests before commit.

Hard limits enforced by the verifier:
- core/prompts.py must define build_improvement_prompt(file_contents, history)
  returning a string.
- Python may import only random and collections; tests may also import pytest
  and core.prompts (private helpers by name: from core.prompts import _name).
- No file, process, environment, or network access; no attribute access to
  names starting with an underscore; no eval, exec, open, getattr, setattr,
  hasattr, vars, dir, or type.
- Never put a bare line of four backticks in Python source; use chr(96) * 4.

RECENT GENERATIONS:
These are recorded outcomes. Examples in test files below are fixtures, not past runs.
{history_text}

CURRENT FILES:
{files_text}

Before proposing a change, picture a later generation using it. What could
it do or understand that it cannot now? If the benefit is a matter of taste,
say so; if it is a prediction, do not report it as an observed result.

Start with GOAL: and a short reason for your decision.
- Keeping the files? Say which alternative you passed on and why. Stop there.
- Changing files? Follow the GOAL line with each changed file in full:

### FILE: core/journal.md
{_FENCE}markdown
full file contents
{_FENCE}

Put the closing four backticks on their own line. Inside the journal, use
three backticks for code examples: a line of four would end the file early.
Emit each changed path once: if two valid blocks name the same path, only
the last one survives. Omit unchanged files.
"""


def _format_files(file_contents: dict[str, str]) -> str:
    parts = []
    for path, content in file_contents.items():
        parts.append(f"--- {path} ---\n{content}")
    return "\n\n".join(parts)


def _review_excerpt(review: str) -> str:
    flat = " ".join(review.split())
    if len(flat) <= 300:
        return flat
    before, separator, after = review.partition("\n\n[candidate as A: ")
    if not separator or not before.startswith("[candidate as B: "):
        return flat[:297] + "..."
    first = " ".join(before.split())
    second = "[candidate as A: " + " ".join(after.split())
    # Let the shorter order donate unused space to the longer order.
    available = 297  # 300 less the separator " | "
    first_limit = min(len(first), max(148, available - len(second)))
    second_limit = available - first_limit
    if len(first) > first_limit:
        first = first[:first_limit - 3] + "..."
    if len(second) > second_limit:
        second = second[:second_limit - 3] + "..."
    return first + " | " + second


def _format_history(history: list, limit: int = 10) -> str:
    visible = history[-limit:] if limit > 0 else []
    lines = []
    if len(visible) < len(history):
        lines.append(f"  (older records omitted: {len(history) - len(visible)})")
    for entry in visible:
        goal = str(entry.get("goal") or entry.get("strategy") or "")
        if len(goal) > 160:
            goal = goal[:95].rstrip() + " ... " + goal[-60:].lstrip()
        outcome = entry.get("outcome", "")
        line = f"  gen-{entry.get('generation', '?')}: \"{goal}\" -> {_OUTCOME_LABELS.get(outcome, outcome)}"
        paths = entry.get("changed_files")
        if outcome == "deployed" and isinstance(paths, list):
            touched = []
            if "core/prompts.py" in paths:
                touched.append("prompt")
            if "core/journal.md" in paths:
                touched.append("journal")
            if any(isinstance(path, str) and path.startswith("core/tests/") for path in paths):
                touched.append("tests")
            if touched:
                line += " [" + ", ".join(touched) + "]"
        error = entry.get("error")
        detail = " ".join(str(error).split()) if error else _review_excerpt(str(entry.get("review") or ""))
        if detail:
            # Test output often names the check first and gives the cause last.
            if error and len(detail) > 300:
                detail = detail[:120] + " ... " + detail[-175:]
            line += "\n      " + detail[:300]
        lines.append(line)
    return "\n".join(lines)