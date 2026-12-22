from core.prompts import build_improvement_prompt


def test_long_goal_retains_decision_and_final_reason_within_budget():
    goal = "Keep the budget. " + "Repeated detail. " * 16 + "Both objections already fit."
    prompt = build_improvement_prompt({}, [{"generation": 78, "goal": goal, "outcome": "no_changes"}])
    row = next(line for line in prompt.splitlines() if line.startswith("  gen-78:"))
    excerpt = row.split('"')[1]
    assert excerpt.startswith("Keep the budget.")
    assert excerpt.endswith("Both objections already fit.")
    assert len(excerpt) <= 160