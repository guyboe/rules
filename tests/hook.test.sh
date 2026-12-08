#!/usr/bin/env bash
# Behavior tests for hooks/pre-commit, driven in temp git repositories.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
store_src="$(cd "$here/.." && pwd)"
hook="$store_src/hooks/pre-commit"

[ -f "$hook" ] || { echo "RED confirmed: hooks/pre-commit missing"; exit 1; }

sandbox="$(mktemp -d /tmp/rules-hook-test-XXXXXX)"
trap 'rm -rf "$sandbox"' EXIT

# A `rules` shim on PATH that always runs the engine from the store source:
# the hook finds the tool via `command -v rules`, and the test stays
# hermetic against whatever is installed machine-wide.
shim="$sandbox/bin"
mkdir -p "$shim"
printf '#!/usr/bin/env bash\nexec uv run --frozen --project "%s" rules "$@"\n' "$store_src" > "$shim/rules"
chmod +x "$shim/rules"
export PATH="$shim:$PATH"
export RULES_DIR="$store_src"
fail() { echo "FAIL: $1"; exit 1; }

make_repo() {
  local repo="$sandbox/$1"
  mkdir -p "$repo"
  git -C "$repo" init -q
  git -C "$repo" config user.name t
  git -C "$repo" config user.email t@t
  echo base > "$repo/base.txt"
  git -C "$repo" add -A
  git -C "$repo" commit -qm init
  printf '%s\n' "$repo"
}

record() { # record <repo> — write a fresh marker from the staged set
  (cd "$1" && rules check-done) > /dev/null
}

fp() { rules fingerprint; }

# 1. no staged files passes
repo="$(make_repo empty)"
out="$(cd "$repo" && bash "$hook" 2>&1)" && [ -z "$out" ] || fail "empty stage did not pass silently: $out"

# 2. staged non-python files pass
repo="$(make_repo docs)"
echo x > "$repo/notes.md"
git -C "$repo" add notes.md
out="$(cd "$repo" && bash "$hook" 2>&1)" && [ -z "$out" ] || fail "md-only stage did not pass: $out"

# 3. staged python without a marker blocks and names the file and protocol
repo="$(make_repo fresh)"
echo x > "$repo/a.py"
git -C "$repo" add a.py
out="$(cd "$repo" && bash "$hook" 2>&1)" && fail "uncovered commit passed"
grep -q "a.py" <<< "$out" || fail "block does not name a.py"
grep -q "check-done" <<< "$out" || fail "block does not teach the protocol"
grep -q -- "--no-verify" <<< "$out" || fail "block does not name the bypass"

# 4. a marker for stale policy content blocks and names both hashes
repo="$(make_repo stale)"
echo x > "$repo/a.py"
git -C "$repo" add a.py
(cd "$repo" && rules check-done) > /dev/null
marker="$repo/$(git -C "$repo" rev-parse --git-path rules-check)"
sed -i "1s/.*/000000000000/" "$marker"
out="$(cd "$repo" && bash "$hook" 2>&1)" && fail "stale marker passed"
grep -q "000000000000" <<< "$out" || fail "block does not name the stale hash"
grep -q "$(fp)" <<< "$out" || fail "block does not name the current hash"

# 5. a current marker covering the staged files passes
repo="$(make_repo covered)"
echo x > "$repo/a.py"
echo y > "$repo/b.py"
git -C "$repo" add a.py b.py
record "$repo"
out="$(cd "$repo" && bash "$hook" 2>&1)" && [ -z "$out" ] || fail "covered stage did not pass: $out"

# 6. a marker missing one staged file blocks naming only that file
repo="$(make_repo partial)"
echo x > "$repo/a.py"
echo y > "$repo/b.py"
git -C "$repo" add a.py
record "$repo"
git -C "$repo" add b.py
out="$(cd "$repo" && bash "$hook" 2>&1)" && fail "partial coverage passed"
grep -q "b.py" <<< "$out" || fail "block does not name the uncovered b.py"
grep -q "a.py" <<< "$out" && fail "block names the covered a.py"

# 7. staged deletions alone pass
repo="$(make_repo deletions)"
echo x > "$repo/gone.py"
git -C "$repo" add gone.py
git -C "$repo" commit -qm add
git -C "$repo" rm -q gone.py
out="$(cd "$repo" && bash "$hook" 2>&1)" && [ -z "$out" ] || fail "deletion-only stage did not pass: $out"

# 8. missing rules tool blocks with the install line, not silence
repo="$(make_repo norules)"
minimal="$sandbox/minimal-bin"
mkdir -p "$minimal"
for tool in git grep sort comm head; do
  ln -sfn "$(command -v "$tool")" "$minimal/$tool"
done
echo x > "$repo/a.py"
git -C "$repo" add a.py
out="$(cd "$repo" && env RULES_DIR="$sandbox/no-store" PATH="$minimal" /bin/bash "$hook" 2>&1)" \
  && fail "missing rules tool passed"
grep -q "missing" <<< "$out" || fail "missing-tool block does not say what is wrong"
grep -q "install.sh" <<< "$out" || fail "missing-tool block does not teach the install"

echo "hooks/pre-commit behavior tests: OK"
