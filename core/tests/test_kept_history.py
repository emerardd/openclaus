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


def test_long_first_review_leaves_space_for_the_second_objection():
    review = (
        "[candidate as B: preferred] Clear contrast. " + "Detail. " * 80
        + "\n\n[candidate as A: not preferred] Example contradicts the rule."
    )
    prompt = build_improvement_prompt({}, [{"outcome": "rejected", "review": review}])
    excerpt = next(line.strip() for line in prompt.splitlines() if "Clear contrast." in line)
    assert "Example contradicts the rule." in excerpt
    assert len(excerpt) <= 300