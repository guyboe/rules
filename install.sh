#!/usr/bin/env bash
# Install the Rules store on this machine and wire it into git and OpenCode.
#
#   curl -fsSL https://raw.githubusercontent.com/guyboe/rules/main/install.sh | bash
#
# Env:
#   RULES_DIR   store location   (default ~/.local/share/rules, XDG_DATA_HOME honored)
#   RULES_REPO  git remote to clone (default https://github.com/guyboe/rules.git)
#
# Idempotent: safe to re-run any time.
set -euo pipefail

RULES_REPO="${RULES_REPO:-https://github.com/guyboe/rules.git}"
RULES_DIR="${RULES_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/rules}"

say() { printf '%s\n' "$*"; }
die() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }

require_bin() {
  command -v "$1" > /dev/null 2>&1 || die "$1 is required but not installed"
}

require_bin git
# The rules CLI is installed as a uv tool (typer and the other dependencies
# are pinned in pyproject.toml); uv manages Python, so no system python3.
require_bin uv

# Store: clone fresh (or update an existing checkout).
if [ -d "$RULES_DIR/.git" ]; then
  say "updating store at $RULES_DIR"
  git -C "$RULES_DIR" pull --ff-only > /dev/null 2>&1 || say "note: store pull skipped (no usable remote or local changes)"
elif [ -d "$RULES_DIR" ] && [ -n "$(ls -A "$RULES_DIR" 2>/dev/null)" ]; then
  tmp_clone="$(mktemp -d)"
  git clone --quiet "$RULES_REPO" "$tmp_clone/repo"
  mv "$tmp_clone"/repo/* "$tmp_clone"/repo/.[!.]* "$RULES_DIR"/ 2>/dev/null || true
  rmdir "$tmp_clone/repo" "$tmp_clone"
  say "installed store into existing $RULES_DIR"
else
  say "cloning store into $RULES_DIR"
  git clone --quiet "$RULES_REPO" "$RULES_DIR"
fi

for needed in pyproject.toml rules/cli.py python.rules python.glossary agents/opencode/plugin.ts hooks/pre-commit; do
  [ -f "$RULES_DIR/$needed" ] || die "store incomplete: $RULES_DIR/$needed missing after clone"
done

# rules on PATH: a uv tool. uv writes a real launcher file into ~/.local/bin;
# nothing links into the store. A leftover symlink from an older installer
# goes away here.
if [ -L "$HOME/.local/bin/rules" ]; then
  rm -f "$HOME/.local/bin/rules"
fi
say "installing the rules CLI from $RULES_DIR"
uv tool install --force "$RULES_DIR" > /dev/null || die "uv tool install failed"

# Commit hook in the store itself.
git -C "$RULES_DIR" config core.hooksPath .githooks

# The store's own commits carry the same policy checkpoint (chained into
# .githooks/pre-commit, alongside the validate hook).
(cd "$RULES_DIR" && "$HOME/.local/bin/rules" hook install) > /dev/null

# OpenCode commands.
cmd_dir="$HOME/.config/opencode/commands/rules"
mkdir -p "$cmd_dir"
ln -sfn "$RULES_DIR/agents/opencode/rules.add.md" "$cmd_dir/add.md"
ln -sfn "$RULES_DIR/agents/opencode/rules.check.md" "$cmd_dir/check.md"

# OpenCode plugin.
plugin_dir="$HOME/.config/opencode/plugins"
mkdir -p "$plugin_dir"
ln -sfn "$RULES_DIR/agents/opencode/plugin.ts" "$plugin_dir/rules-plugin.ts"

# Policy syntax check (non-fatal on failure).
if "$HOME/.local/bin/rules" validate > /dev/null 2>&1; then
  say "rules validate: OK"
else
  say "note: rules validate failed; run it manually"
fi

say ""
say "Installed. Final step (not done automatically): add this line inside the"
say "top-level object of your ~/.config/opencode/opencode.json —"
say ""
say '  "instructions": ["'"$RULES_DIR"'/agents/opencode/embed.md"],'
say ""
say "The /rules/add and /rules/check commands and the rules plugin are picked"
say "up by OpenCode on its next start. Run 'rules wake' to print the policy."
