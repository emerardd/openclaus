from engine.model_client import Brain, parse_winner


class ScriptedBackend:
    name = "scripted"

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []
        self.temperatures = []

    def complete(self, prompt, temperature):
        self.prompts.append(prompt)
        self.temperatures.append(temperature)
        return self.responses[len(self.prompts) - 1]

    def close(self):
        pass


ORIGINAL = {"core/prompts.py": "OLD = 1\n", "core/journal.md": "# Journal\n"}
PROPOSED = {"core/prompts.py": "NEW = 1\n"}


def test_candidate_must_win_in_both_orders():
    judge = ScriptedBackend(["reason\nWINNER: B", "reason\nWINNER: A"])

    accepted, judgement = Brain(ScriptedBackend([]), judge).judge(ORIGINAL, PROPOSED)

    assert accepted is True
    assert "OLD = 1" in judge.prompts[0].split("Version B")[0]
    assert "NEW = 1" in judge.prompts[1].split("Version B")[0]
    assert "# Journal" not in judge.prompts[0]
    assert judge.temperatures == [0.0, 0.0]
    assert judgement.count("preferred") == 2


def test_position_bias_is_not_acceptance():
    judge = ScriptedBackend(["WINNER: B", "WINNER: B"])

    accepted, judgement = Brain(judge).judge(ORIGINAL, PROPOSED)

    assert accepted is False
    assert "not preferred" in judgement


def test_generator_and_judge_backends_are_separate():
    four = chr(96) * 4
    generator = ScriptedBackend([f"GOAL: g\n### FILE: core/prompts.py\n{four}python\nNEW = 1\n{four}"])
    judge = ScriptedBackend(["WINNER: B", "WINNER: A"])
    brain = Brain(generator, judge)

    goal, files = brain.generate_improvement({"core/prompts.py": "OLD = 1\n"}, [])
    accepted, _ = brain.judge(ORIGINAL, files)

    assert goal == "g"
    assert files == {"core/prompts.py": "NEW = 1"}
    assert accepted is True
    assert len(generator.prompts) == 1
    assert len(judge.prompts) == 2


def test_new_file_is_shown_as_absent_in_current_version():
    judge = ScriptedBackend(["WINNER: B", "WINNER: A"])

    Brain(judge).judge(ORIGINAL, {"core/tests/test_new.py": "def test_x():\n    pass\n"})

    assert "(absent)" in judge.prompts[0]


def test_parse_winner_uses_final_verdict_and_tolerates_markdown():
    assert parse_winner("WINNER: A\nOn reflection...\n**WINNER: B**") == "B"
    assert parse_winner("I cannot decide") is None
