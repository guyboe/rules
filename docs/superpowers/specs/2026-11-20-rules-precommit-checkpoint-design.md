# Rules pre-commit checkpoint — design

## Intent

The policy check ("before every commit, run the policy check on the files a
commit touches") lives only in prose (`agents/opencode/embed.md`). Superpowers
workflows that commit — executing-plans, SDD implementers, ad-hoc commits —
skip it because nothing in the loop forces it. This change makes git itself
ask for the check: a pre-commit hook blocks the commit until the agent-run
check is recorded for the staged files, and prints the exact protocol to run.

The check itself stays an agent reading the policy — the hook is a checkpoint,
not a linter. It cannot verify semantics; it forces the step into the loop and
teaches the protocol at the moment of the commit.

## Approaches

- **Pre-commit hook with a recorded check (picked).** Git refuses the commit
  until a marker proves the check ran over the staged files at the current
  policy content. Works for every commit path (OpenCode, bare agents,
  subagents, humans), survives superpowers plugin updates, teaches at commit
  time. Cost: one new marker file in `$GIT_DIR`, two small subcommands, a bash
  hook.
- **Hook that always fails and demands `--no-verify`.** No state, but the
  escalation path (`--no-verify`) eventually becomes the default habit and
  nothing records that a check happened. Rejected for that reason.
- **OpenCode plugin with `tool.hook("execute.before")` on `git commit`.**
  Soft reminder only, no typed rejection in the API, misses non-OpenCode
  agents, another package to maintain. Rejected.
- **Do nothing beyond fixing the missing `/rules/check` command.** The status
  quo is the bug: flows commit without the check. Rejected.

## Goals

- Any `git commit` in a repo with the hook installed is blocked until the
  policy check is recorded for exactly the staged files at the current policy
  content.
- The block message contains the full recovery protocol: run `rules check`,
  follow the printed prompt over the listed files, resolve findings, run
  `rules check-done`, commit again.
- The recorded check is bound to policy **content** (a fingerprint over the
  policy files), not to the store's git state — dirty-store commits do not
  spuriously invalidate a fresh check.
- Human bypass stays possible: `git commit --no-verify` remains a deliberate,
  visible escape hatch.

## Non-goals

- No semantic verification inside the hook. The hook checks the record, not
  the code.
- No editing of superpowers skills or of OpenCode itself.
- No plan-template changes: the hook teaches the protocol at the first blocked
  commit, which already covers SDD implementers and executing-plans whose
  commit steps run through git.
- No automatic hook installation into arbitrary repos; installation stays an
  explicit, printed step from `rules init`.

## Constraints

- `bin/rules` stays a stdlib-only standalone script (PEP 723 pattern already
  in use; no new dependencies).
- One command per concern: `rules fingerprint` prints the policy content
  hash; `rules check-done` writes the marker; the hook reads it.
- The marker lives in `$GIT_DIR` (git metadata, never committed). It is
  written by the `rules` process, not by agent file tools (superpowers moved
  agent scratch out of `.git/` because harnesses protect that path; a
  subprocess write is not affected).
- The hook is POSIX bash with `set -u`, executable in the store, installed by
  symlink into the target repo's `.git/hooks/pre-commit`.

## Decided

- **Store layout:** new top-level `hooks/pre-commit` (bash, +x), added to
  `SERVED` and to the `rules init` install block
  (`ln -sfn {store}/hooks/pre-commit .git/hooks/pre-commit`, run from the
  repo root).
- **Fingerprint:** sha256 over, in order, `python.rules`, `python.glossary`,
  `rules.tx`, `semantics.md` (name + content separators). Printed by
  `rules fingerprint`. This is what "the check is current" means.
- **Marker format** (`$GIT_DIR/rules-check`): first line the fingerprint,
  following lines the file paths recorded at check time. `rules check-done`
  rewrites it wholesale each run from the currently staged files
  (`git diff --cached --name-only`).
- **Hook logic:** no staged files → pass. `rules` missing → block with the
  policy's own "say so and stop" message. No marker, fingerprint mismatch, or
  staged files not fully covered by the marker list → block, print the file
  list and the protocol. Covered → pass silently.
- **Where installed:** every repo that follows the policy, including the
  store repo itself. A policy-file-only commit legitimately checks to "no
  policy applies / no findings", records it, and passes.
- **embed.md:** the commit bullet gains one sentence naming the commands
  (`rules check`, then `rules check-done`, hook enforces).
- **Side fix (already broken today):** `~/.config/opencode/commands/rules/`
  is missing the `check.md` symlink that embed.md and `rules init` both
  reference; it gets linked during implementation before anything else is
  tested end to end.

## Tests

- `fingerprint`: stable across calls, changes when a policy file changes,
  unchanged when unrelated store files change.
- `check-done`: writes marker from staged files in a temp repo; fails outside
  a repo; marker content matches format.
- Hook (driven via temp git repos): pass when coverage is complete; block
  without marker; block on fingerprint mismatch; block on new unlisted staged
  file; pass on empty staged set; distinct message when `rules` is absent.

## Left to the builder

- Exact fingerprint serialization, hook wording, and subcommand help text.
- Whether `rules check-done` also prints the recorded count for confirmation
  (recommended: yes, one line).
- README wording if the consumer-install section already documents `rules init`.

## Amendment 2026-12-08 (decided with the user)

- **Installation into a project is explicit**: a new `rules hook install`
  subcommand, run once in the project by the user or the agent. The
  non-goal above stands (nothing auto-installs); `rules init` prints the
  command instead of the bare symlink line.
- **Detection order** in `rules hook install`, operating on the repo in the
  current working directory, hooks dir resolved with
  `git rev-parse --git-path hooks` (respects `core.hooksPath`):
  1. `.pre-commit-config.yaml` in the repo root → insert a `repo: local`
     hook (id `rules-check`, `entry: <store>/hooks/pre-commit`,
     `language: system`, `pass_filenames: false`, `types: [python]`), then
     remind about `pre-commit install`.
  2. An existing `<hooks dir>/pre-commit` → chain: append a
     `# >>> rules checkpoint >>>` guarded invocation of the store hook;
     markers make reruns idempotent.
  3. No existing hook → symlink `<store>/hooks/pre-commit` into the hooks
     dir.
- **The OpenCode plugin's block message** gains one line: terminal commits
  bypass the plugin gate; `rules hook install` enforces the same checkpoint
  there.
- The check.md symlink gap named above is fixed by `install.sh` (shipped
  in the OpenCode-plugin work).
- `hooks/pre-commit` is added to `SERVED` so `rules get` can print it.
