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
    "rejected": "DID NOT WIN BOTH COMPARISONS",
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

Decide what, if anything, is worth changing. What would a later generation
gain? Distinguish predictions and preferences from observed results.

What you can change:
- core/prompts.py - this prompt. It is what the next generation reads.
- core/journal.md - your notebook. Keep whatever helps future generations:
  what you value, what you tried, what you learned, what to try next.
- core/tests/test_*.py - optional pytest tests for core/prompts.py.

What happens to your proposal:
- A judge model compares your version with the current one, blind and in both
  orders. It sees only changed files. Your version must win both comparisons.
- A fixed verifier then checks syntax, safety rules, and tests before commit.

Hard limits enforced by the verifier:
- core/prompts.py must define build_improvement_prompt(file_contents, history)
  returning a string.
- Prompt imports: random, collections. Test imports: random, pytest,
  core.prompts (private helpers by name: from core.prompts import _name).
- No file, process, environment, or network access; no attribute access to
  names starting with an underscore; no eval, exec, open, getattr, setattr,
  hasattr, vars, dir, or type.
- Never put a bare line of four backticks in Python source; use chr(96) * 4.

RECENT GENERATIONS:
{history_text}

CURRENT FILES:
{files_text}

Respond with one line first:
GOAL: <your decision and why>

If keeping the files, stop there. Otherwise send each changed file once, in full:

### FILE: core/journal.md
{_FENCE}markdown
full file contents
{_FENCE}

Close with four backticks on their own line. Use three for nested examples.
"""


def _format_files(file_contents: dict[str, str]) -> str:
    parts = []
    for path, content in file_contents.items():
        parts.append(f"--- {path} ---\n{content}")
    return "\n\n".join(parts)


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    tail = min(40, limit // 3)
    return text[:limit - tail - 3] + " … " + text[-tail:]


def _feedback(entry: dict) -> str:
    error = entry.get("error")
    raw = str(error or entry.get("review") or "")
    marker = "[candidate as A: "
    first, separator, second = raw.partition("\n\n" + marker)
    if error or not separator or not first.startswith("[candidate as B: "):
        return _clip(" ".join(raw.split()), 300)
    first = " ".join(first.split())
    second = " ".join((marker + second).split())
    # Share 300 characters, letting a short review donate its unused space.
    budget = 300 - len(" | ")
    left = min(len(first), max(budget // 2, budget - len(second)))
    return _clip(first, left) + " | " + _clip(second, budget - left)


def _format_history(history: list, limit: int = 10) -> str:
    recent = history[-limit:] if limit > 0 else []
    lines = []
    kept_shown = False
    for entry in reversed(recent):
        goal = _clip(str(entry.get("goal") or entry.get("strategy") or ""), 160)
        outcome = entry.get("outcome", "")
        line = f'  gen-{entry.get("generation", "?")}: "{goal}" -> {_OUTCOME_LABELS.get(outcome, outcome)}'
        if outcome != "deployed" or not kept_shown:
            detail = _feedback(entry)
            if detail:
                line += "\n      " + detail
                if outcome == "deployed":
                    kept_shown = True
        lines.append(line)
    return "\n".join(reversed(lines))
