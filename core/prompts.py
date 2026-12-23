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

Read the files below and decide for yourself what is worth changing, if
anything. Nobody assigns you a task.

What you can change:
- core/prompts.py - this prompt. It is what the next generation reads.
- core/journal.md - your notebook. Keep whatever helps future generations:
  what you value, what you tried, what you learned, what to try next.
- core/tests/test_*.py - optional pytest tests for core/prompts.py.

What happens to your proposal:
- A judge model compares your version with the current one, blind and in both
  orders. It sees only the files that differ, not your GOAL or the history.
  Your version must win both comparisons.
- A fixed verifier then checks syntax, safety rules, and tests before commit.

Hard limits enforced by the verifier:
- core/prompts.py must define build_improvement_prompt(file_contents, history)
  returning a string.
- core/prompts.py may import random and collections. Candidate tests may
  import random, pytest, and core.prompts (including named private helpers
  via from core.prompts import _name), but not collections.
- No file, process, environment, or network access; no attribute access to
  names starting with an underscore; no eval, exec, open, getattr, setattr,
  hasattr, vars, dir, or type.
- Never put a bare line of four backticks in Python source; use chr(96) * 4.

RECENT GENERATIONS:
{history_text}

CURRENT FILES:
{files_text}

Respond with one line first:
GOAL: <name the concrete change first, then explain why>

Only the first 60 characters of the goal make it into an accepted commit
subject; put the distinguishing detail there. The reason can follow.

If no change would earn its keep, explain why on the GOAL line and stop
there. No file blocks means no changes; the next generation sees your reason.

Then every file you change, complete, in this format:

### FILE: core/journal.md
{_FENCE}markdown
full file contents
{_FENCE}

Close each block with four backticks on a line by themselves, even if the
source file has no final newline. For code examples inside a journal block,
use three backticks: a line of four ends the file, even inside the example.
Omit files you do not change.
"""


def _format_files(file_contents: dict[str, str]) -> str:
    parts = []
    for path, content in file_contents.items():
        parts.append(f"--- {path} ---\n{content}")
    return "\n\n".join(parts)


def _format_history(history: list, limit: int = 10) -> str:
    recent = history[-limit:] if limit > 0 else []
    if not recent:
        return ""
    lines = []
    latest_kept_reason = None
    if len(recent) < len(history):
        counts = {}
        for entry in history[:-len(recent)]:
            kind = entry.get("outcome")
            label = {"deployed": "kept", "rejected": "rejected", "no_changes": "no changes"}.get(kind, "other")
            counts[label] = counts.get(label, 0) + 1
        earlier = ", ".join(f"{counts[k]} {k}" for k in ("kept", "rejected", "no changes", "other") if k in counts)
        lines.append(f"  (showing the latest {len(recent)} of {len(history)} supplied records; earlier: {earlier})")
    goals = [str(entry.get("goal") or entry.get("strategy") or "") for entry in recent]
    # Only shorten goals if the window as a whole needs the space.
    over_budget = sum(len(goal) for goal in goals) > 160 * len(recent)
    for entry, goal in zip(recent, goals):
        if over_budget and len(goal) > 160:
            # Keep the stated change and the closing qualification, not just a prefix.
            goal = goal[:100].rstrip() + " … " + goal[-57:].lstrip()
        outcome = entry.get("outcome", "")
        line = f"  gen-{entry.get('generation', '?')}: \"{goal}\" -> {_OUTCOME_LABELS.get(outcome, outcome)}"
        review = str(entry.get("review") or "")
        if outcome == "deployed":
            paths = entry.get("changed_files")
            if isinstance(paths, list) and paths:
                shown = ", ".join(str(path) for path in paths[:2])
                if len(paths) > 2:
                    shown += f" (+{len(paths) - 2} more)"
                line += f" [{shown}]"
            reason = _kept_reason(review)
            if reason:
                latest_kept_reason = (len(lines), reason)
        else:
            detail = _failure_feedback(outcome, entry.get("error"), review)
            if detail:
                line += "\n      " + detail
        lines.append(line)
    if latest_kept_reason is not None:
        index, reason = latest_kept_reason
        lines[index] += "\n      One judge (A=previous, B=kept): " + reason
    return "\n".join(lines)


def _failure_feedback(outcome, error, review: str) -> str:
    if error:
        detail = " ".join(str(error).split())
        # Tracebacks and pytest reports often put the cause after the setup.
        if len(detail) > 300:
            return detail[:100] + " ... " + detail[-195:]
        return detail
    if outcome == "rejected":
        first, separator, second = review.partition("\n\n[candidate as A: ")
        if first.startswith("[candidate as B: ") and separator:
            # Reserve room for both comparisons even if the first is long.
            left = _review_excerpt(first)
            right = _review_excerpt("[candidate as A: " + second)
            return left + "; " + right
    return " ".join(review.split())[:300]


def _review_excerpt(review: str) -> str:
    text = " ".join(review.split())
    if len(text) <= 149:
        return text
    # Keep the labeled opening and the closing recommendation within one vote's budget.
    return text[:72].rstrip() + " … " + text[-74:].lstrip()


def _kept_reason(review: str) -> str:
    first = review.split("\n\n[candidate as A: ", 1)[0]
    prefix = "[candidate as B: preferred]"
    if not first.startswith(prefix):
        return ""
    explanation = first[len(prefix):].strip().splitlines()
    if explanation and explanation[-1].strip().upper() == "WINNER: B":
        explanation.pop()
    reason = " ".join(" ".join(explanation).split())
    if len(reason) <= 160:
        return reason
    cut = 159
    if reason[cut - 1].isalnum() and reason[cut].isalnum():
        space = reason.rfind(" ", cut - 24, cut)
        if space != -1:
            cut = space
    return reason[:cut].rstrip() + "…"