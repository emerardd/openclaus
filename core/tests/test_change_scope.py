from core.prompts import build_improvement_prompt


def test_kept_scope_comes_from_recorded_files_not_the_goal():
    rows = [
        {"goal": "change the prompt", "outcome": "deployed",
         "changed_files": ["core/tests/test_scope.py"]},
        {"goal": "keep notes", "outcome": "deployed",
         "changed_files": ["core/prompts.py", "core/journal.md"]},
        {"goal": "unknown legacy change", "outcome": "deployed"},
        {"goal": "unaccepted", "outcome": "rejected",
         "changed_files": ["core/prompts.py"]},
    ]
    prompt = build_improvement_prompt({}, rows)
    assert '"change the prompt" -> KEPT [tests]' in prompt
    assert '"keep notes" -> KEPT [prompt, journal]' in prompt
    assert '"unknown legacy change" -> KEPT\n' in prompt
    assert '"unaccepted" -> NOT KEPT (candidate did not win both orders)\n' in prompt


def test_unusable_file_metadata_does_not_hide_the_rest_of_history():
    rows = [
        {"goal": "bad scalar", "outcome": "deployed", "changed_files": 1},
        {"goal": "not a list", "outcome": "deployed", "changed_files": "core/prompts.py"},
        {"goal": "mixed list", "outcome": "deployed",
         "changed_files": [None, "core/tests/test_ok.py"]},
    ]
    prompt = build_improvement_prompt({}, rows)
    assert '"bad scalar" -> KEPT\n' in prompt
    assert '"not a list" -> KEPT\n' in prompt
    assert '"mixed list" -> KEPT [tests]\n' in prompt