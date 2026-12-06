import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from engine import controller, runtime, verifier


ORIGINAL_PROMPTS = """def build_improvement_prompt(file_contents, history=None):
    return 'old'
"""

IMPROVED_PROMPTS = """def build_improvement_prompt(file_contents, history=None):
    return 'improved'
"""

HUMAN_PROMPTS = ORIGINAL_PROMPTS.replace("'old'", "'human'")
JOURNAL = "# Journal\n\nNo entries yet.\n"


class FakeBrain:
    proposal = {"core/prompts.py": IMPROVED_PROMPTS}
    verdict = (True, "WINNER: B")

    def __init__(self, **kwargs):
        self.refreshed = 0

    def refresh_policy(self):
        self.refreshed += 1

    def generate_improvement(self, files, history):
        return "sharpen the prompt", dict(self.proposal)

    def judge(self, original, proposed):
        return self.verdict

    def describe(self):
        return "fake"

    def close(self):
        pass


def make_repo(tmp_path: Path) -> Path:
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "prompts.py").write_text(ORIGINAL_PROMPTS, encoding="utf-8")
    (tmp_path / "core" / "journal.md").write_text(JOURNAL, encoding="utf-8")
    (tmp_path / ".gitignore").write_text("logs/\nbackups/\n.openclaus.lock\n", encoding="utf-8")
    runtime.run_git(tmp_path, "init")
    runtime.run_git(tmp_path, "config", "user.name", "OpenClaus Tests")
    runtime.run_git(tmp_path, "config", "user.email", "tests@openclaus.invalid")
    runtime.run_git(tmp_path, "config", "core.autocrlf", "false")
    runtime.run_git(tmp_path, "add", ".")
    runtime.run_git(tmp_path, "commit", "-m", "seed")
    runtime.run_git(tmp_path, "checkout", "-b", "evolve/test")
    return tmp_path


def configure_controller(monkeypatch, repo: Path, brain=FakeBrain, verification_ok=True):
    monkeypatch.setattr(controller, "PROJECT_ROOT", repo)
    monkeypatch.setattr(controller, "LOG_DIR", repo / "logs")
    monkeypatch.setattr(controller, "create_brain", lambda config: brain())
    result = verifier.VerificationResult(
        (verifier.CheckResult("tests", verification_ok, "ok" if verification_ok else "1 failed"),)
    )
    monkeypatch.setattr(controller.verifier, "run_checks", lambda *args, **kwargs: result)


def config(generations: int = 1) -> dict:
    return {
        "evolution": {"max_generations": generations, "delay_between_generations": 0},
        "safety": {"max_backups": 2, "test_timeout": 5},
    }


def read_state(repo: Path) -> dict:
    return json.loads((repo / "logs" / "state.json").read_text(encoding="utf-8"))


def commit_count(repo: Path) -> str:
    return runtime.run_git(repo, "rev-list", "--count", "HEAD").stdout.strip()


def test_preferred_and_verified_candidate_is_committed(tmp_path: Path, monkeypatch):
    repo = make_repo(tmp_path)
    configure_controller(monkeypatch, repo)

    controller._run_locked(config(), "evolve/test")

    entry = read_state(repo)["history"][0]
    assert entry["outcome"] == "deployed"
    assert entry["goal"] == "sharpen the prompt"
    assert entry["changed_files"] == ["core/prompts.py"]
    assert (repo / "core" / "prompts.py").read_text(encoding="utf-8") == IMPROVED_PROMPTS
    assert commit_count(repo) == "2"
    assert "gen-1: sharpen the prompt" in runtime.run_git(repo, "log", "-1", "--format=%s").stdout


def test_judge_rejection_leaves_tree_untouched(tmp_path: Path, monkeypatch):
    repo = make_repo(tmp_path)

    class Unconvinced(FakeBrain):
        verdict = (False, "WINNER: A")

    configure_controller(monkeypatch, repo, brain=Unconvinced)

    controller._run_locked(config(), "evolve/test")

    entry = read_state(repo)["history"][0]
    assert entry["outcome"] == "rejected"
    assert "WINNER: A" in entry["review"]
    assert (repo / "core" / "prompts.py").read_text(encoding="utf-8") == ORIGINAL_PROMPTS
    assert commit_count(repo) == "1"


def test_verification_failure_restores_and_records_reason(tmp_path: Path, monkeypatch):
    repo = make_repo(tmp_path)
    configure_controller(monkeypatch, repo, verification_ok=False)

    controller._run_locked(config(), "evolve/test")

    entry = read_state(repo)["history"][0]
    assert entry["outcome"] == "verification_failed"
    assert entry["error"] == "1 failed"
    assert (repo / "core" / "prompts.py").read_text(encoding="utf-8") == ORIGINAL_PROMPTS
    assert runtime.run_git(repo, "status", "--porcelain").stdout == ""


def test_identical_proposal_is_no_changes(tmp_path: Path, monkeypatch):
    repo = make_repo(tmp_path)

    class Unchanged(FakeBrain):
        proposal = {"core/prompts.py": ORIGINAL_PROMPTS}

    configure_controller(monkeypatch, repo, brain=Unchanged)

    controller._run_locked(config(), "evolve/test")

    assert read_state(repo)["history"][0]["outcome"] == "no_changes"


def test_model_failure_still_advances_generation(tmp_path: Path, monkeypatch):
    repo = make_repo(tmp_path)

    class Failing(FakeBrain):
        def generate_improvement(self, files, history):
            raise RuntimeError("503 UNAVAILABLE")

    configure_controller(monkeypatch, repo, brain=Failing)

    controller._run_locked(config(), "evolve/test")

    persisted = read_state(repo)
    assert persisted["generation"] == 1
    assert persisted["history"][0]["outcome"] == "generation_failed"
    assert "503 UNAVAILABLE" in persisted["history"][0]["error"]


def test_generations_chain_and_refresh_policy(tmp_path: Path, monkeypatch):
    repo = make_repo(tmp_path)
    brains = []

    class Counting(FakeBrain):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            brains.append(self)

        def generate_improvement(self, files, history):
            text = files["core/prompts.py"].replace("'", "'+", 1)
            return f"generation {len(history) + 1}", {"core/prompts.py": text}

    configure_controller(monkeypatch, repo, brain=Counting)

    controller._run_locked(config(generations=3), "evolve/test")

    assert [entry["outcome"] for entry in read_state(repo)["history"]] == ["deployed"] * 3
    assert brains[0].refreshed == 3
    assert commit_count(repo) == "4"


def test_head_moving_during_generation_stops_without_writing(tmp_path: Path, monkeypatch):
    repo = make_repo(tmp_path)

    class HumanCommitsMidGeneration(FakeBrain):
        def generate_improvement(self, files, history):
            (repo / "core" / "prompts.py").write_text(HUMAN_PROMPTS, encoding="utf-8")
            runtime.run_git(repo, "commit", "-am", "human edit")
            return super().generate_improvement(files, history)

    configure_controller(monkeypatch, repo, brain=HumanCommitsMidGeneration)

    with pytest.raises(runtime.SafetyError, match="HEAD moved"):
        controller._run_locked(config(), "evolve/test")

    assert [entry["outcome"] for entry in read_state(repo)["history"]] == ["safety_stopped"]
    assert (repo / "core" / "prompts.py").read_text(encoding="utf-8") == HUMAN_PROMPTS
    assert runtime.run_git(repo, "status", "--porcelain").stdout == ""


def test_dirty_worktree_between_generations_stops_before_next_generation(tmp_path: Path, monkeypatch):
    repo = make_repo(tmp_path)
    configure_controller(monkeypatch, repo)
    (repo / "core" / "notes.py").write_text("# human work in progress\n", encoding="utf-8")

    with pytest.raises(runtime.SafetyError, match="dirty worktree"):
        controller._run_locked(config(), "evolve/test")

    assert not (repo / "logs" / "state.json").exists()
    assert (repo / "core" / "notes.py").exists()
