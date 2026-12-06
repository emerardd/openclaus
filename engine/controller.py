"""Trusted evolution controller.

Each generation the model chooses its own goal and proposes new versions of the
evolvable files.  A fixed judge compares the proposal with the current version
by taste; the fixed verifier then checks safety and tests.  This module owns
writes, verification, state, and Git, so candidates cannot approve or commit
themselves.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from engine import candidate, runtime, state as state_store, verifier
from engine.model_client import DEFAULT_MODEL, Brain


PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = PROJECT_ROOT / "logs"


def run(config: dict) -> None:
    """Run autonomous evolution on a clean ``evolve/*`` branch."""
    branch, _head = runtime.ensure_safe_context(PROJECT_ROOT)
    with runtime.EvolutionLock(PROJECT_ROOT):
        _run_locked(config, branch)


def _run_locked(config: dict, branch: str) -> None:
    gemini_config = config["gemini"]
    evolution_config = config["evolution"]
    safety_config = config["safety"]
    brain = Brain(
        api_key=gemini_config["api_key"],
        model=gemini_config.get("model") or DEFAULT_MODEL,
        max_retries=evolution_config.get("api_max_retries", 2),
    )
    try:
        state = state_store.load_state(LOG_DIR, branch)
        generation = int(state["generation"])
        maximum = int(evolution_config.get("max_generations", 50))
        delay = max(0, float(evolution_config.get("delay_between_generations", 5)))
        _log(f"Trusted controller starting on {branch} at generation {generation}")

        while generation < maximum:
            # Re-check before consuming a generation number: a human commit,
            # branch switch, or uncommitted edit between generations stops the run.
            live_branch, expected_head = runtime.ensure_safe_context(PROJECT_ROOT)
            if live_branch != branch:
                raise runtime.SafetyError(
                    f"Branch changed from {branch} to {live_branch}; refusing to continue"
                )
            generation += 1
            started = time.monotonic()
            _log(f"GENERATION {generation}")
            run_generation(brain, state, generation, expected_head, started, safety_config)
            _pause(delay)

        _log(f"Reached max_generations ({maximum}). Stopping.")
    finally:
        brain.close()


def run_generation(
    brain,
    state: dict,
    generation: int,
    expected_head: str,
    started: float,
    safety_config: dict,
) -> str:
    """Run one generation and return its final outcome."""
    # The committed prompt module is the one the model should read and use.
    brain.refresh_policy()
    original = candidate.read_evolvable_files(PROJECT_ROOT)
    goal = "(goal not stated)"

    try:
        goal, proposed = brain.generate_improvement(original, state["history"])
    except Exception as exc:
        return _finish(state, generation, goal, "generation_failed", started,
                       error=f"{type(exc).__name__}: {exc}")
    _log(f"Goal: {goal}")

    proposed = {path: text for path, text in proposed.items() if original.get(path) != text}
    if not proposed:
        return _finish(state, generation, goal, "no_changes", started)
    changed = sorted(proposed)

    try:
        accepted, judgement = brain.judge(original, proposed)
    except Exception as exc:
        return _finish(state, generation, goal, "generation_failed", started,
                       error=f"Judge failed: {type(exc).__name__}: {exc}",
                       changed_files=changed)
    if not accepted:
        return _finish(state, generation, goal, "rejected", started,
                       review=judgement[:2000], changed_files=changed)

    try:
        _ensure_unchanged(expected_head)
    except runtime.SafetyError as exc:
        _finish(state, generation, goal, "safety_stopped", started, error=str(exc))
        raise

    backup_path = candidate.backup_current(PROJECT_ROOT, generation)
    candidate.cleanup_old_backups(
        PROJECT_ROOT, int(safety_config.get("max_backups", 20)), keep=backup_path
    )
    try:
        candidate.write_files(PROJECT_ROOT, proposed)
    except Exception as exc:
        candidate.restore_backup(PROJECT_ROOT, backup_path)
        return _finish(state, generation, goal, "write_failed", started,
                       error=f"{type(exc).__name__}: {exc}", changed_files=changed)

    verification = verifier.run_checks(
        PROJECT_ROOT, timeout=int(safety_config.get("test_timeout", 60))
    )
    if not verification.ok:
        candidate.restore_backup(PROJECT_ROOT, backup_path)
        failed = next((check for check in verification.checks if not check.ok), None)
        return _finish(state, generation, goal, "verification_failed", started,
                       error=failed.message[-1500:] if failed else "verification failed",
                       review=judgement[:2000], changed_files=changed)

    try:
        commit = runtime.commit_core(
            PROJECT_ROOT, f"gen-{generation}: {goal[:60]}", expected_head
        )
    except runtime.SafetyError as exc:
        runtime.unstage_core(PROJECT_ROOT)
        candidate.restore_backup(PROJECT_ROOT, backup_path)
        _finish(state, generation, goal, "safety_stopped", started,
                error=str(exc), changed_files=changed)
        raise
    except Exception as exc:
        runtime.unstage_core(PROJECT_ROOT)
        candidate.restore_backup(PROJECT_ROOT, backup_path)
        return _finish(state, generation, goal, "commit_failed", started,
                       error=f"{type(exc).__name__}: {exc}", changed_files=changed)

    return _finish(state, generation, goal, "deployed", started,
                   commit=commit, changed_files=changed, review=judgement[:2000])


def _ensure_unchanged(expected_head: str) -> None:
    """Refuse to write a candidate built from a stale or edited tree."""
    head = runtime.current_head(PROJECT_ROOT)
    if head != expected_head:
        raise runtime.SafetyError(
            f"HEAD moved from {expected_head[:12]} to {head[:12]} during candidate generation"
        )
    runtime.ensure_clean_worktree(PROJECT_ROOT)


def _finish(
    state: dict,
    generation: int,
    goal: str,
    outcome: str,
    started: float,
    **metadata: object,
) -> str:
    duration = round(time.monotonic() - started, 3)
    state_store.record_outcome(
        state,
        generation,
        goal,
        outcome,
        duration_seconds=duration,
        **metadata,
    )
    state_store.save_state(LOG_DIR, state)
    _log(f"Generation {generation} finished: {outcome} ({duration:.3f}s)")
    return outcome


def _pause(delay: float) -> None:
    if delay:
        time.sleep(delay)


def _log(message: str) -> None:
    timestamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{timestamp}] {message}"
    print(line, flush=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with (LOG_DIR / "evolution.log").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")
