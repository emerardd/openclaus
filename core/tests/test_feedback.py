from core.prompts import build_improvement_prompt


def test_split_review_keeps_both_orders_and_closing_advice():
    review = "[candidate as B: preferred] Clear.\n\n[candidate as A: not preferred] "
    review += "detail " * 25 + "missing units " + "detail " * 60 + "Add seconds."
    prompt = build_improvement_prompt({}, [{"outcome": "rejected", "review": review}])
    line = next(s.strip() for s in prompt.splitlines() if "Clear." in s)
    assert "not preferred" in line and "missing units" in line
    assert line.endswith("Add seconds.") and len(line) <= 300


def test_latest_kept_review_and_failure_cause():
    prompt = build_improvement_prompt({}, [
        {"outcome": "deployed", "review": "Older praise"},
        {"outcome": "deployed", "review": "Useful example"},
        {"outcome": "verification_failed", "error": "trace " * 90 + "missing import"},
    ])
    assert "Useful example" in prompt and "Older praise" not in prompt
    assert "missing import" in prompt
