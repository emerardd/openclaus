from engine.model_client import Brain, parse_winner


def make_brain(responses):
    brain = Brain.__new__(Brain)
    prompts = []

    def fake_call(prompt, temperature):
        prompts.append(prompt)
        return responses[len(prompts) - 1]

    brain._call = fake_call
    return brain, prompts


ORIGINAL = {"core/prompts.py": "OLD = 1\n", "core/journal.md": "# Journal\n"}
PROPOSED = {"core/prompts.py": "NEW = 1\n"}


def test_candidate_must_win_in_both_orders():
    brain, prompts = make_brain(["reason\nWINNER: B", "reason\nWINNER: A"])

    accepted, judgement = brain.judge(ORIGINAL, PROPOSED)

    assert accepted is True
    assert "OLD = 1" in prompts[0].split("Version B")[0]
    assert "NEW = 1" in prompts[1].split("Version B")[0]
    assert "# Journal" not in prompts[0]
    assert judgement.count("preferred") == 2


def test_position_bias_is_not_acceptance():
    brain, _ = make_brain(["WINNER: B", "WINNER: B"])

    accepted, judgement = brain.judge(ORIGINAL, PROPOSED)

    assert accepted is False
    assert "not preferred" in judgement


def test_new_file_is_shown_as_absent_in_current_version():
    brain, prompts = make_brain(["WINNER: B", "WINNER: A"])

    brain.judge(ORIGINAL, {"core/tests/test_new.py": "def test_x():\n    pass\n"})

    assert "(absent)" in prompts[0]


def test_parse_winner_uses_final_verdict_and_tolerates_markdown():
    assert parse_winner("WINNER: A\nOn reflection...\n**WINNER: B**") == "B"
    assert parse_winner("I cannot decide") is None
