from core.prompts import _format_history


def test_split_verdict_keeps_both_orders_in_one_bounded_excerpt():
    first = "[candidate as B: preferred] Clear. " + "More praise. " * 80 + "Keep the units next time."
    second = "[candidate as A: not preferred] The example lost its units."
    rendered = _format_history([{"outcome": "rejected", "review": first + "\n\n" + second}])
    excerpt = rendered.splitlines()[-1].strip()
    assert "[candidate as B: preferred]" in excerpt
    assert "Keep the units next time." in excerpt
    assert second in excerpt
    assert len(excerpt) <= 300


def test_unstructured_review_and_error_still_work():
    entry = {"outcome": "rejected", "review": "Legacy\nreason"}
    assert "Legacy reason" in _format_history([entry])
    entry["error"] = "More pressing"
    assert "More pressing" in _format_history([entry])
    assert "Legacy reason" not in _format_history([entry])


def test_failed_generation_keeps_error_context_and_final_cause():
    error = "policy import failed: " + "frame detail\n" * 60 + "ValueError: empty policy"
    entry = {"outcome": "verification_failed", "error": error}
    excerpt = _format_history([entry]).splitlines()[-1].strip()
    assert excerpt.startswith("policy import failed:")
    assert excerpt.endswith("ValueError: empty policy")
    assert len(excerpt) <= 300


def test_window_counts_supplied_records_not_generation_numbers():
    history = [
        {"generation": 8, "goal": "omitted goal"},
        {"generation": 20, "goal": "first visible goal"},
        {"generation": 31, "goal": "second visible goal"},
    ]
    excerpt = _format_history(history, limit=2)
    assert "2 of 3" in excerpt
    assert "omitted goal" not in excerpt
    assert excerpt.index("first visible goal") < excerpt.index("second visible goal")
    assert _format_history(history, limit=0) == ""


def test_only_latest_available_kept_reason_is_shown_as_one_judgment():
    def review(reason):
        return "[candidate as B: preferred] " + reason + "\n\nWINNER: B\n\n[candidate as A: preferred] Other judge."

    history = [
        {"generation": 4, "outcome": "deployed", "review": review("Old reason.")},
        {"generation": 5, "outcome": "deployed", "review": review("Keeps the units.")},
        {
            "generation": 6,
            "outcome": "deployed",
            "review": "[candidate as B: preferred] WINNER: B\n\n[candidate as A: preferred] WINNER: A",
        },
        {"generation": 7, "outcome": "no_changes", "goal": "Wait for evidence"},
    ]
    excerpt = _format_history(history)
    assert excerpt.index("gen-5") < excerpt.index("Keeps the units.") < excerpt.index("gen-6")
    assert "Old reason." not in excerpt and "Other judge." not in excerpt
    assert "WINNER:" not in excerpt


def test_kept_excerpt_decodes_blind_labels_and_marks_truncation():
    reason = "A mentions units. B preserves the units. " + "Supporting detail. " * 18
    record = {"outcome": "deployed", "review": "[candidate as B: preferred] " + reason}
    excerpt = _format_history([record]).splitlines()[-1]
    assert "A=previous" in excerpt and "B=kept" in excerpt
    quote = excerpt[excerpt.index("A mentions units."):]
    assert quote.endswith("…") and len(quote) <= 160

def test_kept_excerpt_avoids_partial_words_but_handles_unspaced_text():
    prefix = "[candidate as B: preferred] "
    sentence = "Short words. " * 12
    for reason, expected in [
        (sentence + "unmistakable improvement", sentence.rstrip() + "…"),
        ("界" * 170, "界" * 159 + "…"),
    ]:
        quote = _format_history([{"outcome": "deployed", "review": prefix + reason}])
        assert quote.endswith(": " + expected)


def test_committed_paths_distinguish_a_kept_change_from_a_proposal():
    history = [
        {"generation": 8, "outcome": "deployed", "changed_files": ["core/journal.md"]},
        {"generation": 9, "outcome": "rejected", "changed_files": ["core/prompts.py"]},
        {"generation": 10, "outcome": "deployed"},
    ]
    excerpt = _format_history(history)
    assert "core/journal.md" in excerpt.splitlines()[0]
    assert "core/prompts.py" not in excerpt
    assert "[]" not in excerpt


def test_long_goal_preserves_both_the_change_and_its_qualification():
    goal = "Compare parser outputs: " + "same result; " * 15 + "only on archived responses."
    rendered = _format_history([{"goal": goal, "outcome": "no_changes"}])
    shown = rendered.split('"')[1]
    assert shown.startswith("Compare parser outputs:")
    assert shown.endswith("only on archived responses.")
    assert " … " in shown and len(shown) <= 160
    exact = "x" * 160
    assert exact in _format_history([{"goal": exact}])


def test_long_goal_stays_whole_if_short_neighbors_leave_room():
    long_goal = "a" * 150 + " only for archived responses"
    history = [{"goal": "Keep."}, {"goal": long_goal}]
    assert long_goal in _format_history(history)
    assert long_goal not in _format_history(history, limit=1)


def test_earlier_counts_exclude_visible_records_and_group_unrecognized_outcomes():
    old = ["deployed", "rejected", "no_changes", "deployed", "unknown"]
    history = [{"outcome": outcome} for outcome in old] + [{"outcome": "rejected"}]
    header = _format_history(history, limit=1).splitlines()[0]
    assert "latest 1 of 6" in header
    # Count each omitted outcome once; the display order is not part of the count.
    groups = header.split("earlier: ", 1)[1].rstrip(")").split(", ")
    assert sorted(groups) == sorted(["2 kept", "1 rejected", "1 no changes", "1 other"])
    assert "earlier:" not in _format_history(history, limit=6)
