import sys
from pathlib import Path

import pytest

from engine import backends, model_client


FAKE_CODEX = r'''
import json, sys
from pathlib import Path
args = sys.argv[1:]
prompt = sys.stdin.read()
if "FAIL" in prompt:
    print("boom", file=sys.stderr)
    raise SystemExit(3)
payload = json.dumps({"args": args, "cwd": str(Path.cwd()), "prompt_tail": prompt[-20:]})
if "-o" in args:
    Path(args[args.index("-o") + 1]).write_text(payload, encoding="utf-8")
else:
    print(payload)
'''


def fake_codex(tmp_path: Path) -> list[str]:
    script = tmp_path / "fake_codex.py"
    script.write_text(FAKE_CODEX, encoding="utf-8")
    return [sys.executable, str(script)]


def test_backend_names_default_to_gemini_and_judge_follows_generator():
    assert backends.backend_names({}) == ("gemini", "gemini")
    assert backends.backend_names({"backend": "codex"}) == ("codex", "codex")
    assert backends.backend_names({"backend": "codex", "judge_backend": "gemini"}) == ("codex", "gemini")


def test_unknown_backend_is_rejected():
    with pytest.raises(ValueError, match="Unknown model backend"):
        backends.backend_names({"backend": "gpt"})


def test_codex_backend_runs_read_only_in_empty_workdir(tmp_path: Path):
    import json

    backend = backends.CodexBackend(model="gpt-test", command=fake_codex(tmp_path))

    payload = json.loads(backend.complete("hello world prompt", temperature=0.7))

    args = payload["args"]
    assert args[0] == "exec"
    assert args[args.index("-s") + 1] == "read-only"
    assert args[args.index("-m") + 1] == "gpt-test"
    assert "--ephemeral" in args and "--skip-git-repo-check" in args
    assert args[-1] == "-"
    workdir = Path(args[args.index("-C") + 1])
    assert workdir.name.startswith("openclaus-codex-")
    assert not workdir.exists()
    assert payload["prompt_tail"].endswith("hello world prompt")


def test_codex_backend_omits_model_when_unset_and_reports_failures(tmp_path: Path):
    backend = backends.CodexBackend(command=fake_codex(tmp_path))

    with pytest.raises(RuntimeError, match="exited with 3: boom"):
        backend.complete("FAIL", temperature=0.0)


def test_codex_backend_requires_cli_on_path():
    with pytest.raises(RuntimeError, match="not found on PATH"):
        backends.CodexBackend(command="definitely-not-a-real-codex-binary")


def test_create_brain_uses_codex_without_gemini_key(tmp_path: Path):
    config = {
        "backend": "codex",
        "codex": {"command": fake_codex(tmp_path), "model": "m"},
    }

    brain = model_client.create_brain(config)

    assert isinstance(brain.generator, backends.CodexBackend)
    assert brain.judge_backend is brain.generator
    assert brain.describe() == "codex:m"


def test_claude_code_backend_disables_tools_and_persistence(tmp_path: Path):
    import json

    backend = backends.ClaudeCodeBackend(model="claude-test", command=fake_codex(tmp_path))

    payload = json.loads(backend.complete("judge this", temperature=0.0))

    args = payload["args"]
    assert args[0] == "-p"
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--output-format") + 1] == "text"
    assert args[args.index("--model") + 1] == "claude-test"
    assert "--strict-mcp-config" in args and "--no-session-persistence" in args
    assert Path(payload["cwd"]).name.startswith("openclaus-claude-")
    assert payload["prompt_tail"].endswith("judge this")


def test_mixed_backends_codex_writes_claude_judges(tmp_path: Path):
    config = {
        "backend": "codex",
        "judge_backend": "claude",
        "codex": {"command": fake_codex(tmp_path)},
        "claude": {"command": fake_codex(tmp_path), "model": "opus"},
    }

    brain = model_client.create_brain(config)

    assert isinstance(brain.generator, backends.CodexBackend)
    assert isinstance(brain.judge_backend, backends.ClaudeCodeBackend)
    assert brain.describe() == "codex:default, judge claude:opus"
