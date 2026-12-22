from core.prompts import _format_history


def test_kept_generation_retains_why_the_judge_preferred_it():
    summary = _format_history([{
        "generation": 3, "goal": "shorten the prompt", "outcome": "deployed",
        "review": "Same guidance without the duplicate example.",
    }])
    assert "KEPT" in summary
    assert "without the duplicate example" in summary