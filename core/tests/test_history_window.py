from core.prompts import build_improvement_prompt


def test_prompt_marks_the_history_window_only_when_it_drops_a_record():
    history = [{"goal": "unique-old-goal", "outcome": "deployed"}]
    history += [{"goal": "newer", "outcome": "rejected"} for i in range(9)]
    full = build_improvement_prompt({}, history)
    assert "unique-old-goal" in full
    assert "older records omitted:" not in full

    cropped = build_improvement_prompt({}, history + [{"goal": "unique-latest-goal"}])
    assert "older records omitted: 1" in cropped
    assert "unique-old-goal" not in cropped
    assert "unique-latest-goal" in cropped