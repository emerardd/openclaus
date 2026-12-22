from core.prompts import build_improvement_prompt


def test_long_failure_shows_context_and_final_diagnostic_in_existing_budget():
    error = "contract check:\n" + ("trace line\n" * 100) + "TypeError: missing history"
    # A verification failure can be recorded after both reviews favored the edit.
    entry = {"generation": 2, "outcome": "verification_failed", "error": error,
             "review": "Both reviewers preferred the proposal."}
    prompt = build_improvement_prompt({}, [entry])
    detail = next(line.strip() for line in prompt.splitlines() if 'contract check:' in line)
    assert detail.startswith("contract check:")
    assert detail.endswith("TypeError: missing history")
    assert len(detail) <= 300


def test_short_failure_survives_without_an_ellipsis():
    entry = {"outcome": "write_failed", "error": "flush:\n disk full"}
    prompt = build_improvement_prompt({}, [entry])
    assert "flush: disk full" in [line.strip() for line in prompt.splitlines()]