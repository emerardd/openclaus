from engine.candidate import parse_goal, parse_model_response


def test_parse_model_response_uses_four_backtick_fences():
    fence = chr(96) * 4
    response = f"### FILE: core/prompts.py\n{fence}python\ndef hello():\n    return 1\n{fence}"

    parsed = parse_model_response(response)

    assert parsed["core/prompts.py"] == "def hello():\n    return 1"


def test_parse_model_response_supports_mixed_fence_styles():
    three = chr(96) * 3
    four = chr(96) * 4
    response = (
        f"**core/prompts.py**\n{four}python\ndef one():\n    pass\n{four}\n"
        f"{three}python core/tests/test_two.py\ndef two():\n    pass\n{three}"
    )

    assert set(parse_model_response(response)) == {"core/prompts.py", "core/tests/test_two.py"}


def test_parse_model_response_detects_test_filename_inside_block():
    fence = chr(96) * 3
    response = f"{fence}python\n# core/tests/test_internal.py\ndef value():\n    return 42\n{fence}"

    parsed = parse_model_response(response)

    assert "core/tests/test_internal.py" in parsed


def test_parse_model_response_rejects_unclosed_fence():
    fence = chr(96) * 4
    response = f"### FILE: core/prompts.py\n{fence}python\ndef value():\n    return 1\n"

    assert parse_model_response(response) == {}


def test_parse_model_response_skips_patch_and_invalid_python():
    fence = chr(96) * 3
    patch = f"### FILE: core/prompts.py\n{fence}\n--- a/core/prompts.py\n+++ b/core/prompts.py\n@@\n{fence}"
    invalid = f"### FILE: core/prompts.py\n{fence}\ndef broken(\n{fence}"

    assert parse_model_response(patch) == {}
    assert parse_model_response(invalid) == {}


def test_parse_model_response_accepts_journal_with_inner_code_fences():
    four = chr(96) * 4
    three = chr(96) * 3
    journal = f"# Journal\n\n{three}python\nprint('x')\n{three}\n\n--- learned something"
    response = f"GOAL: keep notes\n\n### FILE: core/journal.md\n{four}markdown\n{journal}\n{four}"

    parsed = parse_model_response(response)

    assert parsed == {"core/journal.md": journal + "\n"}


def test_parse_model_response_rejects_other_markdown_files():
    four = chr(96) * 4
    response = f"### FILE: core/notes.md\n{four}markdown\n# notes\n{four}"

    assert parse_model_response(response) == {}


def test_parse_goal_reads_self_chosen_goal():
    assert parse_goal("intro\n**GOAL:** tighten the journal format\n") == "tighten the journal format"
    assert parse_goal("no goal line") == "(goal not stated)"
