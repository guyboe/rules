"""Shared fixtures for the CLI tests."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def pytest_configure(config):
    config.addinivalue_line("markers", "manual: needs uv and the network")


@pytest.fixture
def store(tmp_path: Path) -> Path:
    target = tmp_path / "rules-store"
    target.mkdir()
    for name in (
        "pyproject.toml",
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
        ROOT / "rules",
        target / "rules",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    hook = target / "hooks" / "pre-commit"
    hook.chmod(0o755)
    return target


def run(
    store: Path | None,
    *args: str,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    # A nested uv run must not see the outer uv environment pointer.
    env.pop("VIRTUAL_ENV", None)
    if store is not None:
        env["RULES_DIR"] = str(store)
    else:
        # No store given: the checkout under test doubles as the data store.
        env.setdefault("RULES_DIR", str(ROOT))
    return subprocess.run(
        ["uv", "run", "--frozen", "--project", str(ROOT), "rules", *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=None if cwd is None else str(cwd),
        check=False,
        timeout=120,
    )
