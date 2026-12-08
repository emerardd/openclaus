import json
import os
from pathlib import Path

import pytest

from engine import candidate, runtime, state, verifier


def test_candidate_writer_allows_policy_journal_and_tests(tmp_path: Path):
    (tmp_path / "core").mkdir()

    candidate.write_files(
        tmp_path,
        {
            "core/prompts.py": "def value():\n    return 1\n",
            "core/journal.md": "# Journal\n",
            "core/tests/test_value.py": "def test_value():\n    pass\n",
        },
    )

    assert (tmp_path / "core" / "prompts.py").read_text(encoding="utf-8").endswith("return 1\n")
    assert (tmp_path / "core" / "journal.md").read_text(encoding="utf-8") == "# Journal\n"
    assert (tmp_path / "core" / "tests" / "test_value.py").exists()


@pytest.mark.parametrize(
    "path",
    [
        "bootstrap.py",
        "engine/verifier.py",
        "core/health.py",
        "core/strategy.py",
        "core/notes.md",
        "tests/acceptance/test_bypass.py",
        "core/tests/../../engine/verifier.py",
    ],
)
def test_candidate_writer_rejects_trusted_paths(tmp_path: Path, path: str):
    (tmp_path / "core").mkdir()

    with pytest.raises(ValueError, match="Refusing"):
        candidate.write_files(tmp_path, {path: "pass\n"})


def test_parser_discards_protected_output():
    fence = "`" * 4
    response = f"### FILE: engine/verifier.py\n{fence}python\ndef bypass():\n    return True\n{fence}"

    assert candidate.parse_model_response(response) == {}


def test_policy_safety_rejects_file_and_system_access():
    imported = verifier.check_policy_source("core/prompts.py", "import os\n")
    opened = verifier.check_policy_source("core/prompts.py", "def x():\n    return open('x')\n")

    assert imported.ok is False
    assert opened.ok is False


def test_policy_safety_allows_random_and_collections():
    source = "import random\nfrom collections import defaultdict\ndef choose():\n    return random.Random(1)\n"

    assert verifier.check_policy_source("core/prompts.py", source).ok is True


def test_candidate_test_cannot_import_trusted_engine():
    result = verifier.check_candidate_test_source(
        "core/tests/test_bypass.py",
        "from engine import verifier\ndef test_bypass():\n    assert verifier\n",
    )

    assert result.ok is False


def test_state_has_one_final_outcome_per_generation(tmp_path: Path):
    current = state.fresh_state("evolve/test")
    state.record_outcome(current, 1, "first goal", "generation_failed")
    state.record_outcome(current, 1, "second goal", "deployed", commit="abc")
    state.save_state(tmp_path, current)
    loaded = state.load_state(tmp_path, "evolve/test")

    assert loaded["generation"] == 1
    assert loaded["history"] == [current["history"][0]]
    assert loaded["history"][0]["outcome"] == "deployed"
    assert loaded["history"][0]["commit"] == "abc"
    assert loaded["history"][0]["goal"] == "second goal"


def test_state_normalizes_legacy_success(tmp_path: Path):
    payload = {
        "generation": 2,
        "branch": "evolve/test",
        "history": [{"generation": 2, "strategy": "s", "outcome": "deploying"}],
    }
    (tmp_path / "state.json").write_text(json.dumps(payload), encoding="utf-8")

    loaded = state.load_state(tmp_path, "evolve/test")

    assert loaded["history"][0]["outcome"] == "deployed"


@pytest.mark.parametrize(("generation", "failure"), [(2, "deploy_failed"), ("2", "commit_failed")])
def test_state_prefers_final_legacy_outcome(tmp_path: Path, generation: int | str, failure: str):
    provisional = {"generation": generation, "outcome": "deploying", "timestamp": "before"}
    final = {"generation": 2, "outcome": failure, "timestamp": "after", "error": "rolled back"}
    rejected = {"generation": 3, "outcome": "rejected"}
    history = [provisional, rejected, final]
    payload = {"branch": "evolve/test", "generation": 3, "history": history}
    (tmp_path / "state.json").write_text(json.dumps(payload), encoding="utf-8")

    loaded = state.load_state(tmp_path, "evolve/test")

    assert loaded["history"] == [rejected, final]
    state.save_state(tmp_path, loaded)
    assert state.load_state(tmp_path, "evolve/test") == loaded


def test_state_does_not_merge_unnumbered_history(tmp_path: Path):
    history = [{"outcome": "rejected", "goal": goal} for goal in ("first", "second")]
    payload = {"branch": "evolve/test", "history": history}
    (tmp_path / "state.json").write_text(json.dumps(payload), encoding="utf-8")

    assert state.load_state(tmp_path, "evolve/test")["history"] == history


def test_state_archives_another_branch_without_overwrite(tmp_path: Path):
    previous = state.fresh_state("evolve/old")
    state.record_outcome(previous, 1, "s", "deployed")
    state.save_state(tmp_path, previous)

    loaded = state.load_state(tmp_path, "evolve/new")
    archives = list((tmp_path / "states").glob("state_evolve_old_*.json"))

    assert loaded == state.fresh_state("evolve/new")
    assert len(archives) == 1


def test_unknown_outcome_fails_closed():
    with pytest.raises(state.StateError, match="Unknown final outcome"):
        state.record_outcome(state.fresh_state("evolve/test"), 1, "s", "deploying-now")


@pytest.mark.parametrize("branch", ["main", "", "feature/test"])
def test_evolution_rejects_non_evolve_branches(branch: str):
    with pytest.raises(runtime.SafetyError, match="Refusing to evolve"):
        runtime.validate_branch_name(branch)


def test_evolution_accepts_named_evolve_branch():
    runtime.validate_branch_name("evolve/seed-v0.8")


@pytest.mark.parametrize(
    "source",
    [
        "import random\ndef f():\n    return random._os.system('x')\n",
        "import collections\ndef f():\n    return collections._sys.modules\n",
        "from random import _os\n",
        "def f():\n    return getattr((), 'x')\n",
        "def f():\n    return __builtins__\n",
        "def f():\n    g = (i for i in ())\n    return g.gi_frame.f_globals\n",
    ],
)
def test_policy_safety_rejects_private_and_introspection_escapes(source: str):
    assert verifier.check_policy_source("core/prompts.py", source).ok is False


def test_candidate_test_may_import_private_policy_helper_by_name():
    allowed = "from core.prompts import _format_history\ndef test_x():\n    assert _format_history([]) == ''\n"
    attribute = "from core import prompts\ndef test_x():\n    assert prompts._format_history([]) == ''\n"
    wrapper = "from core import codemod\ndef test_x():\n    assert codemod\n"

    assert verifier.check_candidate_test_source("core/tests/test_a.py", allowed).ok is True
    assert verifier.check_candidate_test_source("core/tests/test_a.py", attribute).ok is False
    assert verifier.check_candidate_test_source("core/tests/test_a.py", wrapper).ok is False


def test_backup_rotation_keeps_fresh_backup_across_evolve_lines(tmp_path: Path):
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "prompts.py").write_text("X = 1\n", encoding="utf-8")
    for generation in range(8, 33):
        stale = tmp_path / "backups" / f"gen_{generation:04d}_20260322_150000_000000"
        stale.mkdir(parents=True)
        os.utime(stale, (1_700_000_000 + generation, 1_700_000_000 + generation))

    fresh = candidate.backup_current(tmp_path, 1)
    candidate.cleanup_old_backups(tmp_path, 20, keep=fresh)

    assert fresh.is_dir()
    assert len(list((tmp_path / "backups").iterdir())) == 20
    assert not (tmp_path / "backups" / "gen_0008_20260322_150000_000000").exists()
    candidate.restore_backup(tmp_path, fresh)
