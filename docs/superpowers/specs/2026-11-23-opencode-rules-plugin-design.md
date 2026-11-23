# OpenCode rules plugin + curl installer — design

## Intent

Two gaps in the OpenCode integration today:

1. `rules wake` depends on the agent remembering to run it each session
   (prose in `agents/opencode/embed.md`). Nothing runs it; the plugin runs it
   for every session and tells the model it already ran.
2. The pre-commit policy check is prose only. No loop-level force. The plugin
   intercepts every OpenCode-driven `git commit`, blocks it until the agent
   runs the policy pass over **all changed Python files**, and mechanically
   verifies the report covers every file — one line per file, skips forbidden.

Plus one installer: `curl … | bash` provisions a machine from the store
(clone/pull, `bin/rules` symlink, hooks, OpenCode commands, the plugin).

## Approaches

- **OpenCode plugin (V1 form, single file), picked.** One TS file in the
  store (`agents/opencode/plugin.ts`), symlinked into the OpenCode global
  plugin directory. Hooks: `event` (`session.created` → `rules wake`),
  `experimental.chat.system.transform` (short status note), and
  `tool.execute.before` (gate `git commit`). Covers every OpenCode agent
  (main, subagents) because hooks fire per tool call. Cost: V1 hook shape
  must be probed against the installed OpenCode version first.
- **V2 plugin package.** Needs `package.json`, `exports`, a build/dist step or
  raw `server.ts` resolution; heavier than the job needs. Rejected.
- **Git pre-commit hook with a check marker** (the 2026-11-20 draft spec).
  Reaches non-OpenCode agents, but this request is explicitly an OpenCode
  plugin, and a marker file in `$GIT_DIR` adds state plus two subcommands.
  Not chosen here; the draft remains unimplemented and uncommitted.

## Decided

- **File layout.** Plugin: `agents/opencode/plugin.ts` in the store; install
  symlink `~/.config/opencode/plugins/rules-plugin.ts` → store file. The
  plugin self-locates `bin/rules` from its own real path (symlink-resolved),
  so no `PATH` dependence; falls back to `rules` on `PATH`.
- **Wake.** On the first `session.created` per process — and lazily on the
  first model dispatch (covers resumed sessions) — run `rules wake`, cache the
  version line with a 10-minute TTL, and inject a short note into every model
  request: wake already ran, do not run it again, commits are gated. The full
  policy text is NOT injected; `rules show`/`rules get` serve details.
  `rules` missing or failing → the note says so (embed.md: say and stop).
- **Commit gate.** On `bash` tool calls matching `git commit`: list changed
  `.py` files in the project root — `git diff --name-status HEAD` (exclude
  deletions) plus untracked via `git ls-files --others --exclude-standard`,
  suffix-filtered `.py` in JS (no git pathspec quirks). Empty list → pass.
  Fingerprint = sha256 over sorted `path\0sha256(content)\0`. A fingerprint
  verified this session passes silently.
- **Report contract.** First block message demands, after the policy pass and
  fixes, a report in session messages:
  `rules-check-report <hash12>` then one line per file, all files:
  `<path>: OK` or `<path>: ID1, ID2 — reason`. On the next commit attempt the
  plugin fetches session messages via the SDK client and enforces: the header
  with the CURRENT fingerprint appears, and every listed file has a line at or
  after it. Coverage exact → pass. Missing files → re-block naming them.
- **Verification failure = warn, allow.** If the messages fetch errors, the
  plugin logs and allows: the first block already forced the instruction into
  the loop once; blocking forever on an infra bug helps no one. Documented.
- **Scope.** Enforcement is OpenCode-driven commits only. Terminal commits
  are out of scope. Plugin runs once per process; single project root
  (the `worktree` captured at load) — multi-root sessions unsupported.
- **Installer.** `install.sh` at store root: `set -euo pipefail`; requires
  `python3` and `git`, warns on missing `uv`; honors `RULES_DIR` (default
  `~/development/rules`) and `RULES_REPO`; clones or `pull --ff-only`
  updates; symlinks `bin/rules` → `~/.local/bin/rules`, commands `add.md`/
  `check.md`, plugin file; sets `core.hooksPath .githooks`; runs
  `rules validate` non-fatally; prints the `opencode.json` lines (instructions
  entry) without editing the user's JSON. Idempotent. README gets the
  one-liner `curl -fsSL https://raw.githubusercontent.com/guyboe/rules/main/install.sh | bash`.
- **`rules init`** gains the curl one-liner as the first install line.
- **README** gains: installer section, plugin row in the store table, and a
  bun test line (`bun test tests/rules_plugin.test.ts`).

## Out of scope

- Editing or parsing Python semantics — the check stays an agent reading the
  policy; the plugin only enforces that the pass happened and reported.
- Non-OpenCode agents (bare agents keep the prose protocol).
- Auto-editing the user's `opencode.json`.

## Tests

- Pure helpers under `bun test tests/rules_plugin.test.ts` with temp git
  repos (Bun `$` injected like the plugin injects it): file listing (modified,
  added, untracked, deleted excluded, non-py excluded), fingerprint stability
  and content-change sensitivity, report parser (all-files coverage, missing
  file, wrong hash header, IDs/OK lines).
- `install.sh`: `bash -n`; sandbox run with `HOME`/`RULES_DIR` overrides into
  a temp clone; rerun idempotent.
- Live smoke: headless `opencode run` loads the plugin (probe log), and a
  scripted commit attempt gets blocked with the file list.

## Left to the builder

- Exact wake/injection/block wording. Probe-first: confirm the global plugin
  directory name and V1 hook shape on the installed OpenCode before wiring.
