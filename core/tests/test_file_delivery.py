from core.prompts import build_improvement_prompt


def test_successor_can_read_each_file_with_its_own_complete_body():
    first = "def test_first():\n    assert (\n        2 + 2\n    ) == 4\n"
    second = "def test_second():\n    assert '雪' != '{snow}'\n"
    files = {"core/tests/test_first.py": first, "core/tests/test_second.py": second}
    prompt = build_improvement_prompt(files)
    for path, body in files.items():
        assert f"--- {path} ---\n{body}" in prompt