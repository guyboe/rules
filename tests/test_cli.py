"""Tests for the rules CLI."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from conftest import run

CHECK = "agents/opencode/rules.check.md"


class TestWake:
    def test_wake_prints_policy(self, store: Path) -> None:
        result = run(store, "wake")
        assert result.returncode == 0
        assert "[general]" in result.stdout
        assert "GE0001 PREFER simple_design OVER deduplication" in result.stdout

    def test_wake_prints_version_line(self, store: Path) -> None:
        result = run(store, "wake")
        assert result.stdout.startswith("RULES v1.1 @ ")
        assert "(clean)" in result.stdout.splitlines()[0]

    def test_wake_prints_pointer(self, store: Path) -> None:
        result = run(store, "wake")
        assert "rules get rules.tx" in result.stdout
        assert "rules get semantics.md" in result.stdout

    def test_wake_prints_glossary(self, store: Path) -> None:
        result = run(store, "wake")
        assert "abbreviations — " in result.stdout
        assert result.stdout.index("[general]") < result.stdout.index("abbreviations — ")

    def test_wake_without_git_repository(self, store: Path) -> None:
        result = run(store, "wake")
        assert result.returncode == 0
        assert not result.stderr.strip()

    def test_wake_missing_store(self, tmp_path: Path) -> None:
        result = run(tmp_path / "absent", "wake")
        assert result.returncode == 2
        assert "not installed" in result.stderr
        assert "rules init" in result.stderr

    def test_wake_reports_dirty_store(self, store: Path) -> None:
        git = ["git", "-C", str(store)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run(
            [
                *git,
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@t",
                "commit",
                "-qm",
                "one",
            ],
            check=True,
        )
        (store / "python.rules").write_text("[general]\nAVOID x\n", encoding="utf-8")
        result = run(store, "wake")
        assert "(dirty)" in result.stdout.splitlines()[0]


class TestVersion:
    def test_version_without_git(self, store: Path) -> None:
        result = run(store, "version")
        assert result.returncode == 0
        assert "unknown" in result.stdout


class TestShow:
    def test_show_lists_scopes(self, store: Path) -> None:
        result = run(store, "show")
        assert result.returncode == 0
        assert "[general]" in result.stdout
        assert "[types]" in result.stdout

    def test_show_scope_prints_policies(self, store: Path) -> None:
        result = run(store, "show", "filesystem")
        assert "FI0001 PREFER pathlib.Path OVER os.path" in result.stdout
        assert "[general]" not in result.stdout

    def test_show_target_prints_matching_line(self, store: Path) -> None:
        result = run(store, "show", "getattr_or_dict_get")
        assert "MO0002 FORBID getattr_or_dict_get" in result.stdout

    def test_show_scope_ignores_glossary(self, store: Path) -> None:
        result = run(store, "show", "documentation")
        assert result.returncode == 0
        assert "—" not in result.stdout
        assert "AVOID docstrings" in result.stdout

    def test_show_target_ignores_glossary(self, store: Path) -> None:
        result = run(store, "show", "getattr_or_dict_get")
        assert result.returncode == 0
        assert result.stdout.strip().splitlines() == [
            "MO0002 FORBID getattr_or_dict_get WHEN accessing_declared_pydantic_or_dataclass_fields"
        ]

    def test_show_by_id(self, store: Path) -> None:
        result = run(store, "show", "EX0001")
        assert result.returncode == 0
        assert result.stdout.strip().splitlines() == ["EX0001 FORBID bare_except"]

    def test_show_unknown_topic(self, store: Path) -> None:
        result = run(store, "show", "nonsense")
        assert result.returncode == 2
        assert "[general]" in result.stderr


class TestGet:
    def test_get_grammar(self, store: Path) -> None:
        result = run(store, "get", "rules.tx")
        assert result.returncode == 0
        assert "Model:" in result.stdout

    def test_get_embed_file(self, store: Path) -> None:
        result = run(store, "get", "agents/opencode/embed.md")
        assert result.returncode == 0
        assert result.stdout == (store / "agents/opencode/embed.md").read_text(encoding="utf-8")

    def test_get_add_command_file(self, store: Path) -> None:
        result = run(store, "get", "agents/opencode/rules.add.md")
        assert result.returncode == 0
        assert "Stage 1" in result.stdout

    def test_get_check_command_file(self, store: Path) -> None:
        result = run(store, "get", "agents/opencode/rules.check.md")
        assert result.returncode == 0
        assert "Stage" in result.stdout

    def test_get_glossary_file(self, store: Path) -> None:
        result = run(store, "get", "python.glossary")
        assert result.returncode == 0
        assert "simple_design — " in result.stdout

    def test_get_glossary_grammar(self, store: Path) -> None:
        result = run(store, "get", "glossary.tx")
        assert result.returncode == 0
        assert "GlossaryModel:" in result.stdout

    def test_get_unknown_file(self, store: Path) -> None:
        result = run(store, "get", "nope.md")
        assert result.returncode == 2
        assert "semantics.md" in result.stderr


class TestUsage:
    def test_usage_lists_commands(self) -> None:
        """Typer reports an unknown command on stderr; the exit code stays 2."""
        result = run(None, "nonsense")
        assert result.returncode == 2
        assert "nonsense" in result.stderr

    def test_no_arguments_prints_usage(self) -> None:
        result = run(None)
        assert result.returncode == 0
        assert "rules wake" in result.stdout


class TestScriptMetadata:
    def test_cli_is_a_uv_tool_entry_point(self, store: Path) -> None:
        text = (store / "pyproject.toml").read_text(encoding="utf-8")
        assert "[project.scripts]" in text
        assert 'rules = "rules.cli:app"' in text
        assert 'requires-python = ">=3.13"' in text
        assert "typer==0.29.3" in text


class TestPull:
    def test_pull_without_remote_reports_failure(self, store: Path) -> None:
        result = run(store, "pull")
        assert result.returncode == 1
        assert "pull" in result.stderr.lower()

    def test_pull_failure_stays_quiet_inside_wake(self, store: Path) -> None:
        result = run(store, "wake")
        assert result.returncode == 0
        assert "pull failed" not in result.stderr


class TestInit:
    def test_init_prints_install_block(self, store: Path) -> None:
        result = run(store, "init")
        assert result.returncode == 0
        assert "uv tool install" in result.stdout
        assert "rules wake" in result.stdout
        assert "AGENTS.md" in result.stdout

    def test_init_prints_opencode_embed_block(self, store: Path) -> None:
        result = run(store, "init")
        assert result.returncode == 0
        assert "instructions" in result.stdout
        assert f"{store}/agents/opencode/embed.md" in result.stdout
        assert "commands/rules" in result.stdout
        assert f"{store}/agents/opencode/rules.add.md" in result.stdout
        assert f"{store}/agents/opencode/rules.check.md" in result.stdout


class TestPrompt:
    def test_prompt_prints_agents_block(self, store: Path) -> None:
        result = run(store, "prompt")
        assert result.returncode == 0
        assert result.stdout.startswith("# Rules\n\n")
        assert result.stdout == (store / "agents/opencode/embed.md").read_text(encoding="utf-8")
        assert "rules wake" in result.stdout
        assert "rules init" in result.stdout

    def test_prompt_mentions_glossary(self, store: Path) -> None:
        result = run(store, "prompt")
        assert "python.glossary" in result.stdout
        assert "alphabetical" in result.stdout

    def test_prompt_requires_check_before_commit(self, store: Path) -> None:
        result = run(store, "prompt")
        assert result.returncode == 0
        assert "Before every commit" in result.stdout
        assert "/rules/check" in result.stdout
        assert "rules check" in result.stdout
        assert "external linter" in result.stdout

    def test_prompt_missing_embed_file(self, tmp_path: Path) -> None:
        target = tmp_path / "rules-store"
        target.mkdir()
        (target / "python.rules").write_text("[general]\n", encoding="utf-8")
        (target / "agents").mkdir()
        (target / "agents/opencode").mkdir()
        (target / "agents/opencode/rules.add.md").write_text("---\ndescription: probe\n---\nx\n", encoding="utf-8")
        result = run(target, "prompt")
        assert result.returncode == 2
        assert "embed.md is missing" in result.stderr

    def test_prompt_block_is_part_of_init_output(self, store: Path) -> None:
        prompt = run(store, "prompt")
        init = run(store, "init")
        assert prompt.returncode == 0
        assert prompt.stdout.strip() in init.stdout


class TestCheck:
    def test_check_prints_command_body(self, store: Path) -> None:
        result = run(store, "check")
        assert result.returncode == 0
        assert result.stdout == (store / CHECK).read_text(encoding="utf-8")

    def test_check_mentions_stages_and_no_edit(self, store: Path) -> None:
        result = run(store, "check")
        assert result.returncode == 0
        assert "Stage 1" in result.stdout
        assert "Make NO edits" in result.stdout

    def test_check_missing_command_file(self, tmp_path: Path) -> None:
        target = tmp_path / "rules-store"
        target.mkdir()
        (target / "python.rules").write_text("[general]\n", encoding="utf-8")
        result = run(target, "check")
        assert result.returncode == 2
        assert "rules.check.md is missing" in result.stderr


class TestValidate:
    @pytest.mark.manual
    def test_validate_accepts_shipped_policy(self) -> None:
        result = run(None, "validate")
        assert result.returncode == 0, result.stderr
        assert "OK" in result.stdout

    @pytest.mark.manual
    def test_validate_rejects_broken_policy(self, store: Path) -> None:
        (store / "python.rules").write_text("[aa]\nAA0001 PREFER x\n", encoding="utf-8")
        result = run(store, "validate")
        assert result.returncode == 1
        assert "PREFER requires OVER" in result.stderr


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "proj"
    repo.mkdir()
    for args in (["init", "-q"], ["config", "user.name", "t"], ["config", "user.email", "t@t"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], check=True)
    return repo


def stage(repo: Path, *paths: str) -> None:
    subprocess.run(["git", "-C", str(repo), "add", *paths], check=True)


class TestFingerprint:
    def test_prints_twelve_hex_chars(self, store: Path) -> None:
        result = run(store, "fingerprint")
        assert result.returncode == 0, result.stderr
        assert len(result.stdout.strip()) == 12
        int(result.stdout.strip(), 16)

    def test_stable_across_calls(self, store: Path) -> None:
        assert run(store, "fingerprint").stdout == run(store, "fingerprint").stdout

    def test_changes_when_policy_content_changes(self, store: Path) -> None:
        before = run(store, "fingerprint").stdout
        (store / "semantics.md").write_text("changed\n", encoding="utf-8")
        assert run(store, "fingerprint").stdout != before

    def test_missing_store_fails(self, tmp_path: Path) -> None:
        result = run(tmp_path / "absent", "fingerprint")
        assert result.returncode == 2
        assert "not installed" in result.stderr


class TestCheckDone:
    def test_outside_repository_fails(self, tmp_path: Path, store: Path) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()
        result = run(store, "check-done", cwd=plain)
        assert result.returncode == 2
        assert "repository" in result.stderr

    def test_records_staged_python_files_under_the_fingerprint(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
        (repo / "b.py").write_text("y = 2\n", encoding="utf-8")
        (repo / "c.md").write_text("m\n", encoding="utf-8")
        stage(repo, "a.py", "b.py", "c.md")
        result = run(store, "check-done", cwd=repo)
        assert result.returncode == 0, result.stderr
        lines = (repo / ".git" / "rules-check").read_text().splitlines()
        assert lines[0] == run(store, "fingerprint").stdout.strip()
        assert lines[1:] == ["a.py", "b.py"]

    def test_prints_one_confirmation_line(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
        stage(repo, "a.py")
        result = run(store, "check-done", cwd=repo)
        assert result.returncode == 0
        assert len(result.stdout.strip().splitlines()) == 1
        assert "2" not in result.stdout.split()[0]  # count matches staged set
        assert run(store, "fingerprint").stdout.strip() in result.stdout

    def test_rewrites_wholesale_from_the_current_stage(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
        (repo / "b.py").write_text("y = 2\n", encoding="utf-8")
        stage(repo, "a.py")
        run(store, "check-done", cwd=repo)
        subprocess.run(["git", "-C", str(repo), "restore", "--staged", "a.py"], check=True)
        stage(repo, "b.py")
        run(store, "check-done", cwd=repo)
        lines = (repo / ".git" / "rules-check").read_text().splitlines()
        assert lines[1:] == ["b.py"]

    def test_staged_deletions_are_not_recorded(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        (repo / "gone.py").write_text("x = 1\n", encoding="utf-8")
        stage(repo, "gone.py")
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "add gone"], check=True)
        (repo / "gone.py").unlink()
        stage(repo, "gone.py")
        result = run(store, "check-done", cwd=repo)
        assert result.returncode == 0
        lines = (repo / ".git" / "rules-check").read_text().splitlines()
        assert "gone.py" not in lines


class TestHookInstall:
    def test_outside_repository_fails(self, tmp_path: Path, store: Path) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()
        result = run(store, "hook", "install", cwd=plain)
        assert result.returncode == 2
        assert "repository" in result.stderr

    def test_unknown_argument_fails(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        result = run(store, "hook", "remove", cwd=repo)
        assert result.returncode == 2

    def test_fresh_repository_gets_a_symlink(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        result = run(store, "hook", "install", cwd=repo)
        assert result.returncode == 0, result.stderr
        hook = repo / ".git" / "hooks" / "pre-commit"
        assert hook.is_symlink()
        assert hook.resolve() == (store / "hooks" / "pre-commit").resolve()
        assert hook.stat().st_mode & 0o111

    def test_existing_hook_is_chained_with_markers(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        existing = repo / ".git" / "hooks" / "pre-commit"
        existing.parent.mkdir(parents=True, exist_ok=True)
        existing.write_text("#!/bin/sh\necho keep\n", encoding="utf-8")
        existing.chmod(0o755)
        result = run(store, "hook", "install", cwd=repo)
        assert result.returncode == 0, result.stderr
        text = existing.read_text(encoding="utf-8")
        assert "echo keep" in text
        assert ">>> rules checkpoint >>>" in text
        assert "<<< rules checkpoint <<<" in text
        assert str(store / "hooks" / "pre-commit") in text
        run(store, "hook", "install", cwd=repo)
        assert existing.read_text(encoding="utf-8").count(">>> rules checkpoint >>>") == 1

    def test_chain_runs_before_exec_in_the_existing_hook(self, tmp_path: Path, store: Path) -> None:
        """exec replaces the process: a chain appended after it would never run."""
        repo = make_repo(tmp_path)
        existing = repo / ".git" / "hooks" / "pre-commit"
        existing.parent.mkdir(parents=True, exist_ok=True)
        existing.write_text("#!/bin/sh\necho keep\nexec other-hook\n", encoding="utf-8")
        existing.chmod(0o755)
        result = run(store, "hook", "install", cwd=repo)
        assert result.returncode == 0, result.stderr
        text = existing.read_text(encoding="utf-8")
        assert text.index(">>> rules checkpoint >>>") < text.index("exec other-hook")
        assert text.index("echo keep") > text.index("<<< rules checkpoint <<<")
        assert text.startswith("#!/bin/sh\n")

    def test_precommit_framework_config_gains_a_local_entry(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        config = repo / ".pre-commit-config.yaml"
        config.write_text(
            "repos:\n"
            "  - repo: https://github.com/pre-commit/pre-commit-hooks\n"
            "    rev: v4.0.0\n"
            "    hooks:\n"
            "      - id: trailing-whitespace\n",
            encoding="utf-8",
        )
        result = run(store, "hook", "install", cwd=repo)
        assert result.returncode == 0, result.stderr
        text = config.read_text(encoding="utf-8")
        assert "- repo: local" in text
        assert "id: rules-check" in text
        assert f"entry: {store / 'hooks' / 'pre-commit'}" in text
        assert "pass_filenames: false" in text
        assert "types: [python]" in text
        assert "pre-commit install" in result.stdout
        run(store, "hook", "install", cwd=repo)
        assert config.read_text(encoding="utf-8").count("id: rules-check") == 1

    def test_core_hooks_path_is_respected(self, tmp_path: Path, store: Path) -> None:
        repo = make_repo(tmp_path)
        subprocess.run(["git", "-C", str(repo), "config", "core.hooksPath", ".githooks"], check=True)
        (repo / ".githooks").mkdir()
        result = run(store, "hook", "install", cwd=repo)
        assert result.returncode == 0, result.stderr
        hook = repo / ".githooks" / "pre-commit"
        assert hook.is_symlink()
        assert hook.resolve() == (store / "hooks" / "pre-commit").resolve()
