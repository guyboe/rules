# Rules

The implementation-policy store for AI agents.

The policy guides the agent, not the program. No project imports or
executes it, so no project stores a copy. The agent reads it with one
command at the start of a session.

## Store

| File | Purpose |
| --- | --- |
| `python.rules` | The active policy. One rule per line. |
| `python.glossary` | One `name — explanation` line per symbol used by the policy, alphabetical. |
| `rules.tx` | The grammar of the policy language. |
| `glossary.tx` | The grammar of the glossary language. |
| `semantics.md` | How to read a rule, and the editing protocol. |
| `pyproject.toml` | The CLI package: name, entry point (`rules = "rules.cli:app"`), and the pinned dependencies (typer, textX, tree-sitter, PyYAML). |
| `rules/` | The CLI's Python modules. `cli.py` holds the typer commands. `validate.py` checks policy syntax with textX. `scan.py` is the scanner behind `rules scan`. `detectors/` holds one module per mechanical policy, named by its policy ID. |
| `hooks/pre-commit` | The git checkpoint: blocks a commit until the policy check is recorded for the staged Python files. |
| `agents/opencode/embed.md` | The paragraph for the OpenCode `instructions` entry. |
| `agents/opencode/rules.add.md` | The template of the OpenCode `/rules/add` command. |
| `agents/opencode/rules.check.md` | The template of the OpenCode `/rules/check` command: a policy pass over a repository or files, run before every commit. |
| `agents/opencode/plugin.ts` | The OpenCode plugin: runs `rules wake` per session, gates `git commit` on a full rules-check-report over every changed `.py` file. |
| `install.sh` | The `curl | bash` installer: store, CLI (uv tool install), hook, OpenCode commands and plugin. |

## Commands

| Command | Result |
| --- | --- |
| `rules wake` | Pull best effort, print the version, print the policy and glossary |
| `rules show` | List scopes with their policy counts |
| `rules show <scope>` | Print the policies of one scope |
| `rules show <target>` | Print the policies that name one target |
| `rules show <ID>` | Print the policy with that ID, for example `EX0002` |
| `rules get <file>` | Print `python.rules`, `python.glossary`, `rules.tx`, `glossary.tx`, `semantics.md`, the `rules` modules, `agents/opencode/embed.md`, `agents/opencode/rules.add.md` |
| `rules validate` | Check `python.rules` and `python.glossary` syntax and consistency (textX) |
| `rules scan` | Scan Python files for the mechanical policy patterns. `--format json` and `--format yaml` print the same data machine-readable |
| `rules version` | Print the store commit and `clean` or `dirty` |
| `rules pull` | Update the store: `git pull --ff-only` |
| `rules edit` | Open the store in `$EDITOR` |
| `rules prompt` | Print the paragraph for a project's `AGENTS.md` |
| `rules check` | Print the policy-check prompt (the `/rules/check` command body) |
| `rules fingerprint` | Print the policy-content hash the checkpoint binds a recorded check to |
| `rules check-done` | Record the policy check for the staged Python files of the repository in the current directory |
| `rules hook install` | Install the pre-commit checkpoint into the repository in the current directory |
| `rules init` | Print the install block for a new machine or project |

`wake` works offline. A failed pull is silent inside `wake` and reported
by `rules pull`. A missing store is an error, never a silent fallback.

## Install on a machine

Requires git and uv. uv manages Python, so no system python3 is needed.

```bash
curl -fsSL https://raw.githubusercontent.com/guyboe/rules/main/install.sh | bash
```

The script clones or updates the store. `RULES_DIR` overrides the
location, `RULES_REPO` overrides the remote. The default location is
`~/.local/share/rules`. The script installs the CLI with `uv tool
install`, so `~/.local/bin/rules` is a real launcher that does not
depend on the store checkout. The script also installs the commit hook
and chains the policy checkpoint into it. It links the OpenCode
commands (`/rules/add`, `/rules/check`) and the OpenCode plugin. It
prints the `instructions` line for `opencode.json`. It is idempotent.
Manual equivalent:

```bash
git clone <url> ~/.local/share/rules
uv tool install ~/.local/share/rules
rules validate
git -C ~/.local/share/rules config core.hooksPath .githooks
```

The last command installs the commit hook. It runs `rules validate`
before every commit in the store, so a broken policy never lands.

Set `RULES_DIR` to use another store path. `XDG_DATA_HOME` moves the
default.

Install in OpenCode:

```bash
mkdir -p ~/.config/opencode/commands/rules
ln -sfn ~/.local/share/rules/agents/opencode/rules.add.md ~/.config/opencode/commands/rules/add.md
ln -sfn ~/.local/share/rules/agents/opencode/rules.check.md ~/.config/opencode/commands/rules/check.md
```

Then add `"instructions": ["~/.local/share/rules/agents/opencode/embed.md"]`
to `~/.config/opencode/opencode.json`. `rules init` prints both blocks
with the expanded store path.

## Add a project

Add the paragraph that `rules init` prints to the project's `AGENTS.md`.
Do not copy policy files into the project.

Run `rules hook install` once in the project to let git enforce the
check: the commit stays blocked until the check is recorded for the
staged Python files. The installer detects the project's setup: a
pre-commit framework config gains a local hook entry, an existing git
hook is chained, an empty hooks directory gets a symlink.

## Change a rule

1. `rules edit`
2. Change `python.rules`. Keep one physical line per policy. Each policy line
   starts with its permanent ID (the scope's first two letters capitalized plus
   the next free number in the two-letter pool). Never renumber.
   Keep `python.glossary` in sync with the symbols the policies use, in
   alphabetical order, one `name — explanation` line per symbol.
3. `rules validate`
4. Commit the store.

The projects need no change. They see the new policy at the next
`rules wake`.

## Check before a commit

The policy is enforced by an agent pass, not by an external linter. In a
project whose policy is the Rules store, run the check before every commit
(`rules check` prints the same prompt for a bare agent):

- OpenCode: run `/rules/check` with the repository, or a narrower target
  such as a directory or files.
- Bare agent: run `rules check` and follow the printed prompt over the
  same target.

Two layers make the check stick:

- The OpenCode plugin gates every OpenCode-driven `git commit` until the
  agent posts a `rules-check-report` covering all changed `.py` files.
- The pre-commit checkpoint (`rules hook install`) blocks every commit in
  the project, from any agent or terminal, until `rules check-done`
  records the check at the current policy content. The `--no-verify`
  flag of git stays a deliberate bypass.

`rules validate` stays a store-internal check of the policy and glossary
syntax only. It never scans project code.

## Tests

```bash
uv run --no-project --with pytest --with pyyaml pytest tests -q
bun test tests/rules_plugin.test.ts   # plugin helpers; needs bun
bash tests/install.test.sh            # installer; needs git and a temp dir
bash tests/hook.test.sh               # checkpoint hook; needs git and a temp dir
```

Tests marked `manual` run `uv` and need the textX package. The first run
downloads it once.
