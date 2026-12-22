from core.prompts import build_improvement_prompt


def test_kept_feedback_reaches_the_prompt_the_next_generation_reads():
    history = [{
        "generation": 3, "goal": "shorten the prompt", "outcome": "deployed",
        "review": "Same guidance without the duplicate example.",
    }]
    prompt = build_improvement_prompt({}, history)
    assert "shorten the prompt" in prompt
    assert "KEPT" in prompt
    assert "without the duplicate example" in prompt