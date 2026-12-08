"""Rules: the implementation-policy store for AI agents.

  rules wake       print the active policy. Run first, every session.
  rules show [X]   list scopes, or print the policies of a scope or a target.
  rules get FILE   print a store file: python.rules, python.glossary,
                   rules.tx, glossary.tx, semantics.md, rules package files,
                   hooks/pre-commit, agents/opencode/embed.md,
                   agents/opencode/rules.add.md, agents/opencode/rules.check.md.
  rules validate   check python.rules and python.glossary syntax and
                   consistency.
  rules scan       parse Python files with tree-sitter and list the
                   policy patterns they match: confirmed findings,
                   candidates to verify, and the manual-only policies.
  rules version    print the store commit and state.
  rules pull       update the store with git pull --ff-only.
  rules edit       open the store in $EDITOR.
  rules init       print the install block.
  rules prompt     print the paragraph for a project's AGENTS.md.
  rules fingerprint  print the policy-content hash the pre-commit
                   checkpoint binds a recorded check to.
  rules check-done record the policy check for the staged Python files in
                   the repository of the current directory (the pre-commit
                   marker).
  rules hook install  install the pre-commit checkpoint into the repository
                   of the current directory: a pre-commit framework entry,
                   a chain into an existing hook, or a fresh symlink.

The store lives in ~/.local/share/rules ($XDG_DATA_HOME honored), or in
$RULES_DIR if set. The CLI itself is a uv tool: `uv tool install` puts a
real launcher on PATH; `uv run rules` works inside the store checkout.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path

import typer

POLICY = "python.rules"
GLOSSARY = "python.glossary"
EMBED = "agents/opencode/embed.md"
ADD_COMMAND = "agents/opencode/rules.add.md"
CHECK_COMMAND = "agents/opencode/rules.check.md"
HOOK = "hooks/pre-commit"
MARKER = "rules-check"
FINGERPRINT_INPUT = (POLICY, GLOSSARY, "rules.tx", "semantics.md")
FINGERPRINT_LENGTH = 12
LANGUAGE = "v1.1"
SERVED = (
    "python.rules",
    "python.glossary",
    "rules.tx",
    "glossary.tx",
    "semantics.md",
    "rules/cli.py",
    "rules/validate.py",
    "rules/scan.py",
    HOOK,
    "agents/opencode/embed.md",
    "agents/opencode/rules.add.md",
    "agents/opencode/rules.check.md",
)

app = typer.Typer(
    add_completion=False,
    help="The implementation-policy store for AI agents.",
)
hook_app = typer.Typer(add_completion=False, help="The pre-commit checkpoint.")
app.add_typer(hook_app, name="hook")


def store_path() -> Path:
    override = os.environ.get("RULES_DIR")
    if override:
        return Path(override).expanduser()
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home).expanduser() / "rules"


def tool_version() -> str:
    try:
        return package_version("rules")
    except PackageNotFoundError:
        return "source"


def git(store: Path, *args: str, timeout: float = 5) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(store), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def version_line(store: Path) -> str:
    head = git(store, "rev-parse", "--short", "HEAD")
    sha = head.stdout.strip() if head is not None and head.returncode == 0 else "unknown"
    status = git(store, "status", "--porcelain")
    dirty = status is not None and status.returncode == 0 and bool(status.stdout.strip())
    state = "dirty" if dirty else "clean"
    return f"RULES {LANGUAGE} @ {sha} ({state})"


def parse_policy(path: Path) -> list[tuple[str | None, str]]:
    scope: str | None = None
    entries: list[tuple[str | None, str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "—")):
            continue
        if line.startswith("[") and line.endswith("]"):
            scope = line[1:-1]
            continue
        entries.append((scope, line))
    return entries


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise typer.Exit(2)


def pull_store(store: Path, quiet: bool = False) -> int:
    result = git(store, "pull", "--ff-only")
    if result is not None and result.returncode == 0:
        return 0
    if result is None:
        reason = "git is not available"
    else:
        reason = (result.stderr or result.stdout).strip() or "no usable remote"
    if not quiet:
        print(f"pull failed: {reason}", file=sys.stderr)
    return 1


def read_store_file(store: Path, name: str) -> str:
    path = store / name
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


def policy_fingerprint(store: Path) -> str:
    """First 12 hex chars of the sha256 over name and content of each policy file."""
    digest = hashlib.sha256()
    for name in FINGERPRINT_INPUT:
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update((store / name).read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:FINGERPRINT_LENGTH]


def repository_paths() -> tuple[Path, Path] | None:
    """(toplevel, gitdir) of the repository in the current working directory."""
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel", "--git-dir"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    toplevel, gitdir = result.stdout.splitlines()[:2]
    return Path(toplevel).resolve(), Path(gitdir).resolve()


def hooks_directory(toplevel: Path) -> Path:
    """The hooks directory git actually uses, honoring core.hooksPath."""
    result = subprocess.run(
        ["git", "-C", str(toplevel), "rev-parse", "--git-path", "hooks"],
        capture_output=True,
        text=True,
        cwd=str(toplevel),
        check=False,
    )
    relative = result.stdout.strip()
    return (toplevel / relative).resolve() if result.returncode == 0 and relative else toplevel / ".git" / "hooks"


def staged_python_files(toplevel: Path) -> list[str]:
    """Sorted staged .py paths; staged deletions are not a check target."""
    result = subprocess.run(
        ["git", "-C", str(toplevel), "diff", "--cached", "--name-only", "--diff-filter=d"],
        capture_output=True,
        text=True,
        check=False,
    )
    return sorted(line for line in result.stdout.splitlines() if line.endswith(".py"))


CHAIN_BEGIN = "# >>> rules checkpoint >>>"
CHAIN_END = "# <<< rules checkpoint <<<"


def chain_block(store_hook: Path) -> str:
    return (
        f"{CHAIN_BEGIN}\n"
        f"rules_checkpoint={store_hook}\n"
        "# The checkpoint blocks the commit until the agent-run policy check\n"
        "# is recorded: rules check, then rules check-done, then commit again.\n"
        '[ -x "$rules_checkpoint" ] && "$rules_checkpoint"\n'
        "checkpoint_status=$?\n"
        '[ "$checkpoint_status" -ne 0 ] && exit "$checkpoint_status"\n'
        f"{CHAIN_END}\n"
    )


def install_framework_entry(config: Path, store_hook: Path) -> bool:
    """Append a repo:local entry to a pre-commit framework config; False when one exists."""
    text = config.read_text(encoding="utf-8")
    if "id: rules-check" in text:
        return False
    indent = "  "
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("- repo:"):
            indent = " " * (len(line) - len(stripped))
            break
    entry = (
        f"{indent}- repo: local\n"
        f"{indent}  hooks:\n"
        f"{indent}    - id: rules-check\n"
        f"{indent}      name: rules policy checkpoint\n"
        f"{indent}      entry: {store_hook}\n"
        f"{indent}      language: system\n"
        f"{indent}      pass_filenames: false\n"
        f"{indent}      types: [python]"
    )
    config.write_text(text.rstrip("\n") + "\n" + entry + "\n", encoding="utf-8")
    return True


@app.callback(invoke_without_command=True)
def root(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        print(__doc__.rstrip("\n"))
        raise typer.Exit(0)


@app.command()
def wake() -> None:
    store = store_path()
    policy = store / POLICY
    glossary = store / GLOSSARY
    if not policy.is_file() or not glossary.is_file():
        fail(f"rules not installed: {store} needs {POLICY} and {GLOSSARY}; run rules init")
    pull_store(store, quiet=True)
    print(version_line(store))
    print("Grammar: rules get rules.tx. Contract: rules get semantics.md.")
    print()
    text = policy.read_text(encoding="utf-8")
    sys.stdout.write(text if text.endswith("\n") else text + "\n")
    glossary_text = glossary.read_text(encoding="utf-8")
    sys.stdout.write(glossary_text if glossary_text.endswith("\n") else glossary_text + "\n")


@app.command()
def show(topic: str | None = typer.Argument(None)) -> None:
    store = store_path()
    policy = store / POLICY
    if not policy.is_file():
        fail(f"rules not installed: {store} has no {POLICY}; run rules init")
    entries = parse_policy(policy)
    scopes: list[str] = []
    for scope, _line in entries:
        if scope is not None and scope not in scopes:
            scopes.append(scope)
    if topic is None:
        for scope in scopes:
            count = sum(1 for owner, _line in entries if owner == scope)
            print(f"[{scope}] {count} policies")
        return
    wanted = topic.strip("[]")
    if wanted in scopes:
        for owner, line in entries:
            if owner == wanted:
                print(line)
        return
    matches = [line for _owner, line in entries if wanted in line.split()]
    if not matches:
        print(
            f"unknown topic {topic!r}; try a scope: " + ", ".join(f"[{scope}]" for scope in scopes),
            file=sys.stderr,
        )
        raise typer.Exit(2)
    for line in matches:
        print(line)


@app.command()
def get(name: str) -> None:
    path = store_path() / name
    if name not in SERVED or not path.is_file():
        fail(f"unknown file {name!r}; available: {', '.join(SERVED)}")
    text = path.read_text(encoding="utf-8")
    sys.stdout.write(text if text.endswith("\n") else text + "\n")


@app.command()
def validate(
    files: list[str] = typer.Argument(None),
    grammar: str | None = typer.Option(None, "--grammar"),
) -> None:
    store = store_path()
    policy = store / POLICY
    glossary = store / GLOSSARY
    if not policy.is_file() or not glossary.is_file():
        fail(f"rules not installed: {store} lacks {POLICY} and {GLOSSARY}; run rules init")
    from rules import validate as validate_mod

    argv: list[str] = []
    if grammar is not None:
        argv += ["--grammar", grammar]
    argv += list(files or [])
    raise typer.Exit(validate_mod.main(store, argv))


@app.command()
def scan(
    targets: list[str] = typer.Argument(None),
    format: str = typer.Option("text", "--format"),
) -> None:
    """Run the scanner; --format json|yaml prints the same data machine-readable."""
    from rules import scan as scan_mod

    raise typer.Exit(scan_mod.scan_store(store_path(), [Path(target) for target in (targets or [])], format))


@app.command()
def version() -> None:
    print(version_line(store_path()))
    print(f"tool {tool_version()}")


@app.command()
def pull() -> None:
    code = pull_store(store_path())
    if code != 0:
        raise typer.Exit(code)


@app.command()
def edit() -> None:
    store = store_path()
    editor = os.environ.get("EDITOR") or "vi"
    try:
        code = subprocess.call([editor, str(store)], check=False)
    except OSError as exception:
        fail(f"cannot open editor: {exception}")
    if code != 0:
        raise typer.Exit(code)


@app.command()
def init() -> None:
    store = store_path()
    paragraph = read_store_file(store, EMBED)
    if not paragraph:
        fail(f"store is incomplete: {EMBED} is missing")
    origin = git(store, "remote", "get-url", "origin")
    remote = (
        origin.stdout.strip()
        if origin is not None and origin.returncode == 0 and origin.stdout.strip()
        else "https://github.com/guyboe/rules.git"
    )
    owner_repo = remote.removeprefix("git@github.com:").removeprefix("https://github.com/").removesuffix(".git")
    print(
        f"""Install the store on this machine:

  curl -fsSL https://raw.githubusercontent.com/{owner_repo}/main/install.sh | bash

Manual equivalent:

  git clone {remote} {store}
  uv tool install {store}
  rules validate
  git -C {store} config core.hooksPath .githooks

Add this paragraph to each project's AGENTS.md:

{paragraph}
Let git enforce the check in a project (run once, in the project):

  rules hook install

Version control of the store itself:

  git -C {store} remote add origin <url>
  git -C {store} push -u origin main

Embed in OpenCode (https://opencode.ai/docs/instructions):

In ~/.config/opencode/opencode.json add:

  "instructions": ["{store}/{EMBED}"]

Install the /rules-add and /rules-check commands:

  mkdir -p ~/.config/opencode/commands/rules
  ln -sfn {store}/{ADD_COMMAND} ~/.config/opencode/commands/rules/add.md
  ln -sfn {store}/{CHECK_COMMAND} ~/.config/opencode/commands/rules/check.md"""
    )


@app.command()
def prompt() -> None:
    store = store_path()
    paragraph = read_store_file(store, EMBED)
    if not paragraph:
        fail(f"store is incomplete: {EMBED} is missing")
    sys.stdout.write(paragraph if paragraph.endswith("\n") else paragraph + "\n")


@app.command()
def check() -> None:
    store = store_path()
    prompt_text = read_store_file(store, CHECK_COMMAND)
    if not prompt_text:
        fail(f"store is incomplete: {CHECK_COMMAND} is missing")
    sys.stdout.write(prompt_text if prompt_text.endswith("\n") else prompt_text + "\n")


@app.command()
def fingerprint() -> None:
    store = store_path()
    missing = [name for name in FINGERPRINT_INPUT if not (store / name).is_file()]
    if missing:
        fail(f"rules not installed: {store} lacks {', '.join(missing)}; run rules init")
    print(policy_fingerprint(store))


@app.command(name="check-done")
def check_done() -> None:
    store = store_path()
    if (paths := repository_paths()) is None:
        fail("check-done must run inside a git repository")
    toplevel, gitdir = paths
    if not (store / POLICY).is_file():
        fail(f"rules not installed: {store} has no {POLICY}; run rules init")
    files = staged_python_files(toplevel)
    fingerprint_value = policy_fingerprint(store)
    (gitdir / MARKER).write_text("\n".join([fingerprint_value, *files]) + "\n", encoding="utf-8")
    print(f"recorded {len(files)} python file(s) at {fingerprint_value}")


@hook_app.command()
def install() -> None:
    store = store_path()
    if (paths := repository_paths()) is None:
        fail("hook install must run inside a git repository")
    toplevel, _gitdir = paths
    if not (store_hook := store / HOOK).is_file():
        fail(f"store is incomplete: {HOOK} is missing; run rules init")
    if (framework_config := toplevel / ".pre-commit-config.yaml").is_file():
        if install_framework_entry(framework_config, store_hook):
            print(f"added the rules-check entry to {framework_config}")
            print("run `pre-commit install` to activate the framework's hooks")
        else:
            print("rules-check entry already present in the framework config")
        return
    hooks_dir = hooks_directory(toplevel)
    hooks_dir.mkdir(parents=True, exist_ok=True)
    if (target := hooks_dir / "pre-commit").is_symlink():
        if target.resolve() == store_hook.resolve():
            print("rules checkpoint already installed (symlink)")
            return
        target.unlink()
        os.symlink(store_hook, target)
        print(f"relinked {target} to the rules checkpoint")
        return
    if target.exists():
        text = target.read_text(encoding="utf-8", errors="replace")
        if CHAIN_BEGIN in text:
            print("rules checkpoint already chained into the existing hook")
            return
        # Chain right after the shebang: an appended chain would never run
        # when the existing hook ends with exec or an early exit.
        lines = text.splitlines(keepends=True)
        body_start = 1 if lines and lines[0].startswith("#!") else 0
        head = "".join(lines[:body_start])
        rest = "".join(lines[body_start:])
        target.write_text(head + "\n" + chain_block(store_hook) + rest, encoding="utf-8")
        print(f"chained the rules checkpoint into {target}")
        return
    os.symlink(store_hook, target)
    print(f"installed the rules checkpoint: {target} -> {store_hook}")


if __name__ == "__main__":
    app()
