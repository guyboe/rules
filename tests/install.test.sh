#!/usr/bin/env bash
# Sandbox test for install.sh: provisions into temp HOME and temp RULES_DIR,
# asserts every artifact the plan names, then re-runs for idempotency.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
store_src="$(cd "$here/.." && pwd)"

sandbox="$(mktemp -d /tmp/rules-install-test-XXXXXX)"
trap 'rm -rf "$sandbox"' EXIT

home="$sandbox/home"
rules_dir="$sandbox/store"
mkdir -p "$home/.local/bin" "$rules_dir"

# The store under test ships WITHOUT .git (we strip it below): clone the
# pristine source into the sandbox so RULES_DIR becomes a real checkout with
# a usable origin, as it would be in production.
git clone --quiet "$store_src" "$rules_dir"
rm -rf "$rules_dir/.superpowers" "$rules_dir/.worktrees"

# A bare clone serves as the git remote for fresh-clone coverage.
git clone --quiet --bare "$store_src" "$sandbox/remote.git"

export HOME="$home"
export RULES_DIR="$rules_dir"
export RULES_REPO="$sandbox/remote.git"
export PATH="$home/.local/bin:$PATH"

# RED-GREEN runner: when install.sh is absent this file must report that and
# exit 1. When install.sh works, the checks below it run.

fail() { echo "FAIL: $1"; exit 1; }

if [ ! -f "$rules_dir/install.sh" ]; then
  echo "RED confirmed: install.sh missing"
  exit 1
fi

if ! bash "$rules_dir/install.sh" > "$sandbox/run1.log" 2>&1; then
  cat "$sandbox/run1.log"
  fail "install.sh failed"
fi

# rules on PATH: uv's own launcher, self-contained in uv's tools directory.
# It must never link into the store checkout.
[ -e "$home/.local/bin/rules" ] || fail "rules launcher missing on PATH"
case "$(readlink "$home/.local/bin/rules" 2>/dev/null || true)" in
  "$rules_dir"*) fail "rules links into the store checkout" ;;
esac

# git hooks path
hooks="$(git -C "$rules_dir" config core.hooksPath)"
[ "$hooks" = ".githooks" ] || fail "core.hooksPath not set ($hooks)"

# rules checkpoint chained into the store's own validate hook
grep -q ">>> rules checkpoint >>>" "$rules_dir/.githooks/pre-commit" || fail "checkpoint not chained into .githooks/pre-commit"

# opencode command symlinks
cmd_dir="$home/.config/opencode/commands/rules"
[ -L "$cmd_dir/add.md" ] || fail "add.md symlink missing"
[ "$(readlink "$cmd_dir/add.md")" = "$rules_dir/agents/opencode/rules.add.md" ] || fail "add.md target"
[ -L "$cmd_dir/check.md" ] || fail "check.md symlink missing"
[ "$(readlink "$cmd_dir/check.md")" = "$rules_dir/agents/opencode/rules.check.md" ] || fail "check.md target"

# opencode plugin symlink
plugin="$home/.config/opencode/plugins/rules-plugin.ts"
[ -L "$plugin" ] || fail "plugin symlink missing"
[ "$(readlink "$plugin")" = "$rules_dir/agents/opencode/plugin.ts" ] || fail "plugin target"

# instructions line printed
grep -q '"instructions"' "$sandbox/run1.log" || fail "instructions JSON line not printed"

# rules works
"$home/.local/bin/rules" version > /dev/null || fail "rules version failed"

# idempotent rerun
if ! bash "$rules_dir/install.sh" > "$sandbox/run2.log" 2>&1; then
  cat "$sandbox/run2.log"
  fail "idempotent rerun failed"
fi
[ "$(readlink "$plugin")" = "$rules_dir/agents/opencode/plugin.ts" ] || fail "rerun broke plugin symlink"
"$home/.local/bin/rules" version > /dev/null || fail "rerun broke rules"
[ "$(grep -c ">>> rules checkpoint >>>" "$rules_dir/.githooks/pre-commit")" = "1" ] || fail "rerun duplicated the checkpoint chain"

echo "install.sh sandbox test: OK"
