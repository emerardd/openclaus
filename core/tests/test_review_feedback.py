from core.prompts import _format_history


def test_split_verdict_keeps_both_orders_in_one_bounded_excerpt():
    first = "[candidate as B: preferred] Clear. " + "More praise. " * 80
    second = "[candidate as A: not preferred] The example lost its units."
    rendered = _format_history([{"outcome": "rejected", "review": first + "\n\n" + second}])
    excerpt = rendered.splitlines()[-1].strip()
    assert "[candidate as B: preferred]" in excerpt
    assert second in excerpt
    assert len(excerpt) <= 300


def test_unstructured_review_and_error_still_work():
    entry = {"outcome": "rejected", "review": "Legacy\nreason"}
    assert "Legacy reason" in _format_history([entry])
    entry["error"] = "More pressing"
    assert "More pressing" in _format_history([entry])
    assert "Legacy reason" not in _format_history([entry])