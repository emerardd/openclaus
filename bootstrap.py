"""Immutable launcher for the trusted OpenClaus runtime.

Usage:
  python bootstrap.py
  python bootstrap.py --dry-run
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def load_config() -> dict:
    import yaml

    config_path = PROJECT_ROOT / "config.yaml"
    example_path = PROJECT_ROOT / "config.example.yaml"
    if not config_path.exists():
        if example_path.exists():
            shutil.copy(example_path, config_path)
            print("[BOOTSTRAP] Created config.yaml from config.example.yaml")
            print("[BOOTSTRAP] Set the Gemini API key and restart.")
            raise SystemExit(0)
        raise SystemExit("[BOOTSTRAP] config.yaml is missing")

    with config_path.open("r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    if not isinstance(config, dict):
        raise SystemExit("[BOOTSTRAP] config.yaml must contain a mapping")

    from engine.backends import backend_names

    try:
        used = set(backend_names(config))
    except ValueError as exc:
        raise SystemExit(f"[BOOTSTRAP] {exc}") from exc
    if "gemini" in used:
        api_key = str((config.get("gemini") or {}).get("api_key", ""))
        if not api_key or api_key.startswith("YOUR_"):
            raise SystemExit("[BOOTSTRAP] Set a valid Gemini API key in config.yaml")
    return config


def ensure_git_repo() -> None:
    if (PROJECT_ROOT / ".git").exists():
        return
    print("[BOOTSTRAP] Initializing git repository...")
    subprocess.run(["git", "init"], cwd=PROJECT_ROOT, check=True)
    subprocess.run(["git", "add", "."], cwd=PROJECT_ROOT, check=True)
    subprocess.run(
        ["git", "commit", "-m", "gen-0: initial code"],
        cwd=PROJECT_ROOT,
        check=True,
    )


def run_verification() -> bool:
    from engine.verifier import run_checks

    return run_checks(PROJECT_ROOT).ok


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OpenClaus trusted launcher")
    parser.add_argument("--dry-run", action="store_true", help="verify without evolving")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    print("[BOOTSTRAP] OpenClaus trusted runtime starting...")
    ensure_git_repo()
    if args.dry_run:
        ok = run_verification()
        print(f"[BOOTSTRAP] Verification: {'OK' if ok else 'FAILED'}")
        return 0 if ok else 1

    # Policy code is imported into this process, so verify it before starting.
    if not run_verification():
        print("[BOOTSTRAP] Verification failed; refusing to start evolution")
        return 1

    from engine.controller import run
    from engine.runtime import SafetyError

    try:
        run(load_config())
    except SafetyError as exc:
        print(f"[BOOTSTRAP] SAFETY STOP: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
