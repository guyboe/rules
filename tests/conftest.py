"""Shared fixtures for the CLI tests."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin" / "rules"


def pytest_configure(config):
    config.addinivalue_line("markers", "manual: needs uv and the network")


@pytest.fixture
def store(tmp_path: Path) -> Path:
    target = tmp_path / "rules-store"
    target.mkdir()
    for name in (
        "bin/rules",
        "python.rules",
        "python.glossary",
        "rules.tx",
        "glossary.tx",
        "semantics.md",
        "agents/opencode/embed.md",
        "agents/opencode/rules.add.md",
        "agents/opencode/rules.check.md",
        "hooks/pre-commit",
    ):
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, path)
    shutil.copytree(
        ROOT / "rules_core",
        target / "rules_core",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    hook = target / "hooks" / "pre-commit"
    hook.chmod(0o755)
    (target / "bin" / "rules").chmod(0o755)
    return target


def run(
    store: Path | None,
    *args: str,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    if store is not None:
        env["RULES_DIR"] = str(store)
    return subprocess.run(
        [str(CLI), *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=None if cwd is None else str(cwd),
        check=False,
        timeout=60,
    )
