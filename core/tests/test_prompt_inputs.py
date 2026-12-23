from core.prompts import build_improvement_prompt


def test_public_prompt_exposes_current_sources_and_previous_goal_together():
    files = {
        "core/journal.md": "# Notes\n保留示例中的两个空格：a  b\n",
        "core/prompts.py": "def build_improvement_prompt(files, history):\n    return 'seed policy'\n",
        "core/tests/test_spacing.py": "def test_indent():\n    assert 'left  right'.count(' ') == 2\n",
    }
    history = [{"generation": 3, "outcome": "no_changes", "goal": "Keep the spacing example intact"}]

    prompt = build_improvement_prompt(files, history)

    for path, source in files.items():
        assert f"--- {path} ---\n{source}" in prompt
    assert history[0]["goal"] in prompt


def test_reader_sees_when_an_older_goal_fell_out_of_the_window():
    history = [{"goal": f"window-goal-{i}!"} for i in range(11)]
    prompt = build_improvement_prompt({}, history)
    assert "10 of 11" in prompt
    assert history[0]["goal"] not in prompt
    assert all(entry["goal"] in prompt for entry in history[1:])
