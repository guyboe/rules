# OpenCode rules plugin + curl installer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An OpenCode plugin that runs `rules wake` for every session and blocks every OpenCode-driven `git commit` until the agent posts a policy-check report covering all changed `.py` files; plus a `curl | bash` installer for the whole store.

**Architecture:** One store file `agents/opencode/plugin.ts` (V1 hook shape), symlinked into `~/.config/opencode/plugins/`. Git plumbing (file listing, fingerprinting) lives in pure helper functions the plugin imports and tests drive directly with Bun. `install.sh` at the store root provisions machines idempotently.

**Tech Stack:** TypeScript (Bun runtime, `$` shell API), Python stdlib (`bin/rules` untouched), POSIX bash installer, pytest (existing suite), `bun test`.

**Spec:** `docs/superpowers/specs/2026-11-23-opencode-rules-plugin-design.md`

## Global Constraints

- `.py` selection = modified+added from `git diff --name-status HEAD` minus deletions, plus untracked (`git ls-files --others --exclude-standard`), JS-side suffix filter; empty list passes the gate.
- Fingerprint = sha256 over sorted paths with `path\0sha256(content)\0`; verified fingerprints pass silently for the session.
- Report line per file, ALL files: `<path>: OK` or `<path>: ID[, ID] — reason`; header `rules-check-report <first 12 hex of fingerprint>`.
- Missing/extra coverage → block again naming the gaps; never invent coverage.
- Wake note: short status only, no full policy text injection.
- Plugin self-locates `bin/rules` via `realpath(import.meta.path)`; fallback `rules` on PATH; missing binary → explicit failure note, never silent.
- Stdlib-only rule holds for `bin/rules`; plugin has zero npm deps.

---

### Task 1: Probe the installed OpenCode plugin surface

**Files:** none (verification only)

**Interfaces:**
- Produces: confirmed global plugin directory name, hook names that fire (`session.created`, `experimental.chat.system.transform`, `tool.execute.before`), and whether `console.log` from a plugin reaches the user.

- [ ] **Step 1: Write a probe plugin and load it headlessly**

Write `/tmp/opencode/probe-plugin.ts` logging hook firings, add it to a temp `OPENCODE_CONFIG`, run `opencode run --port 0 "say hi"` (or the installed equivalent), inspect logs.

- [ ] **Step 2: Record findings**

Expect: plugin dir `~/.config/opencode/plugins/`, V1 shape `export default async (ctx) => ({ hooks })`. If V1 shape is rejected, fall back to V2 `Plugin.define` in Task 3 and update the spec line.

### Task 2: Git plumbing helpers (pure functions)

**Files:**
- Create: `tests/helpers/git_state.ts` (test-local helper, not shipped)
- Test: `tests/rules_plugin.test.ts`

**Interfaces:**
- Produces: `listPyFiles($, root): Promise<string[]>` (sorted, repo-relative), `fingerprint(files: string[], digest: (p: string) => Promise<string>): Promise<string>` (first 12 hex both), `parseReport(text, files, hash): { ok: boolean; missing: string[]; invalid: string[] }`.

- [ ] **Step 1: Write failing tests** — temp repo, create/modify/delete/track files, assert `listPyFiles` = modified+added+untracked `.py`, deletions and non-py excluded, sorted; fingerprint stable, changes on content change, ignores order; parser accepts full coverage, rejects missing file, wrong hash, garbage line.
- [ ] **Step 2: Run `bun test tests/rules_plugin.test.ts` → FAIL (module missing).**
- [ ] **Step 3: Implement helpers in `agents/opencode/plugin.ts`** and export them (side-effect-free module — no hook registration at import).
- [ ] **Step 4: `bun test tests/rules_plugin.test.ts` → PASS. Commit.**

### Task 3: Plugin wiring

**Files:**
- Modify: `agents/opencode/plugin.ts`
- Test: manual smoke (headless `opencode run`)

**Interfaces:**
- Consumes: Task 2 helpers.
- Produces: default export `(ctx) => ({ event, experimental_chat_system_transform, tool_execute_before })`; wake state module-cached with 10-min TTL.

- [ ] **Step 1: Wake-once + inject note** on `session.created` and first `context` transform; text: wake done + version + "do not run `rules wake` again" or explicit failure note.
- [ ] **Step 2: Commit gate** on `tool.execute.before` for `bash` where `input.command` matches `git commit`: list files → empty passes; else fetch messages (`app.client` from ctx) → parse; uncovered → throw `{ message }` with file list + protocol; covered → mark fingerprint and pass. Messages fetch error → log and ALLOW (first block already taught the protocol once).
- [ ] **Step 3: Smoke test**: `opencode run "run git status"`, then a real `git commit` attempt in a sandbox repo → blocked with the report demand.
- [ ] **Step 4: Commit.**

### Task 4: Symlink + opencode.json instructions line

**Files:**
- Modify: none (filesystem + user config printout only)

- [ ] **Step 1:** `ln -sfn ~/development/rules/agents/opencode/plugin.ts ~/.config/opencode/plugins/rules-plugin.ts`
- [ ] **Step 2:** Keep `opencode.json` `instructions` array as is (embed.md already there).
- [ ] **Step 3:** Commit symlink-relevant README text in Task 6, not here.

### Task 5: install.sh

**Files:**
- Create: `install.sh` (chmod +x), `tests/install.sh` smoke

**Interfaces:**
- Consumes: none. Produces: idempotent machine provisioning honoring `RULES_DIR`, `RULES_REPO`.

- [ ] **Step 1:** Write failing sandbox test (temp `HOME`, temp `RULES_DIR` clone of the repo; run script; assert symlink set, hook path set, commands linked, plugin linked; rerun → no changes, exit 0).
- [ ] **Step 2:** Implement: `set -euo pipefail`; require python3+git (uv warn); clone/pull; symlink `bin/rules`, `.githooks` hooksPath, command mds, plugin; `rules validate` non-fatal; print the `instructions` JSON line for `opencode.json` (never edit user JSON).
- [ ] **Step 3:** `bash -n install.sh` clean; sandbox test passes; idempotent rerun. Commit.

### Task 6: Store integration — README, init, commit

**Files:**
- Modify: `bin/rules` (`cmd_init` prints curl one-liner first), `README.md` (installer section, plugin row, bun test cmd), `SERVED` untouched (plugin not served — it's linked, not read via `rules get`).

- [ ] **Step 1:** Update `cmd_init` output + README sections.
- [ ] **Step 2:** Full gates: `rules validate`, `uv run --no-project --with pytest pytest tests -q`, `bash -n install.sh`, `bun test tests/rules_plugin.test.ts`.
- [ ] **Step 3:** Run the policy pass over all changed `.py` files (`rules check` protocol) and post the report — the plugin's own medicine.
- [ ] **Step 4:** Commit everything including the 2026-11-20 draft spec (kept unimplemented but recorded).

---

## Review Focus

- Untracked directory containing `.py` files — must appear as individual files, not the directory name. Pinned implicitly by `listPyFiles` test (`new_pkg/nested.py`).
- Report after a file was touched post-check — fingerprint changes → gate re-blocks (stale report never passes). Pinned by `commitGate` "content change re-blocks".
- Commit with zero `.py` changes (e.g. only `.md`) — must pass without any report. Pinned by `commitGate` empty-list rule (`listPyFiles` → empty → null); no dedicated test constructs an md-only tree.
- `rules` binary missing from PATH and store symlink — explicit visible failure note, not silence. Pinned by `runWake` failure branch text; no automated test spawns with a broken bin.
- Installer rerun into an existing `RULES_DIR` — idempotent, no duplication, exit 0. Pinned by `tests/install.test.sh` rerun section.
