import { describe, test, expect, beforeAll, afterAll } from "bun:test"
import { mkdtempSync, rmSync, writeFileSync, mkdirSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"

const repo = mkdtempSync(join(tmpdir(), "rules-plug-"))

const file2 = (r: string, rel: string, content = "x = 1\n") => {
  const p = join(r, rel)
  mkdirSync(join(p, ".."), { recursive: true })
  writeFileSync(p, content)
}

const git = (root: string, ...args: string[]) => {
  const r = Bun.spawnSync(["git", "-C", root, ...args], { stdout: "pipe", stderr: "pipe" })
  if (r.exitCode !== 0) throw new Error(`git ${args.join(" ")}: ${r.stderr.toString()}`)
  return r.stdout.toString()
}

const gitAsync = async (root: string, ...args: string[]) => git(root, ...args)

const mod: any = await import("../agents/opencode/plugin.ts")
const { listPyFiles, fingerprint, parseReport, isCommitCommand } = mod

function file(rel: string, content = "x = 1\n") {
  const p = join(repo, rel)
  mkdirSync(join(p, ".."), { recursive: true })
  writeFileSync(p, content)
}

beforeAll(() => {
  git(repo, "init", "-q")
  git(repo, "config", "user.email", "t@t")
  git(repo, "config", "user.name", "t")
  file("base.py")
  file("docs/readme.md")
  git(repo, "add", "-A")
  git(repo, "commit", "-qm", "base")
})

afterAll(() => rmSync(repo, { recursive: true, force: true }))

describe("listPyFiles", () => {
  test("modified+added via diff, untracked, deletions and non-py excluded, sorted", async () => {
    file("gone.py", "x = 9\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add gone")
    writeFileSync(join(repo, "base.py"), "x = 3\n") // modified tracked, uncommitted
    git(repo, "rm", "-q", "gone.py") // staged deletion
    file("new_pkg/nested.py") // untracked in a new dir
    file("notes.txt") // untracked non-py
    git(repo, "add", "new_pkg")

    const files = await listPyFiles(gitAsync, repo)

    expect(files).toEqual(["base.py", "new_pkg/nested.py"])
  })

  test("empty tree passes with empty list", async () => {
    git(repo, "checkout", "--", ".")
    git(repo, "reset", "-q", "--hard")
    git(repo, "clean", "-qfd")
    const files = await listPyFiles(gitAsync, repo)
    expect(files).toEqual([])
  })
})

describe("isCommitCommand", () => {
  test("matches git commit anywhere in the chain, not status/log", () => {
    expect(isCommitCommand("git commit -m x")).toBe(true)
    expect(isCommitCommand("git add -A && git commit -m d")).toBe(true)
    expect(isCommitCommand("cd /tmp && git commit -m x")).toBe(true)
    expect(isCommitCommand("git commit")).toBe(true)
    expect(isCommitCommand("git status")).toBe(false)
    expect(isCommitCommand("git log --oneline")).toBe(false)
    expect(isCommitCommand("echo commit")).toBe(false)
    expect(isCommitCommand('opencode run "please git commit now"')).toBe(false)
    expect(isCommitCommand("echo 'run git commit daily'")).toBe(false)
    expect(isCommitCommand('git commit -m "fix the bug"')).toBe(true)
  })
})

describe("commitGate", () => {
  const gateRepo = mkdtempSync(join(tmpdir(), "rules-gate-"))

  const gateGit = (...args: string[]) => git(gateRepo, ...args)

  beforeAll(() => {
    gateGit("init", "-q")
    gateGit("config", "user.email", "t@t")
    gateGit("config", "user.name", "t")
    file2(gateRepo, "m.py", "x = 1\n")
    gateGit("add", "-A")
    gateGit("commit", "-qm", "base")
    writeFileSync(join(gateRepo, "m.py"), "x = 2\n")
  })

  afterAll(() => rmSync(gateRepo, { recursive: true, force: true }))

  const ctx = {
    session: { context: async () => [{ content: [{ type: "text", text: "no report here" }] }] },
  }

  test("blocks a commit with changed py files, naming them and the hash", async () => {
    const block = await mod.commitGate(
      ctx,
      { tool: "shell", input: { command: "git add -A && git commit -m x" }, sessionID: "s1" },
      gateRepo,
    )
    expect(block).toContain("COMMIT BLOCKED")
    expect(block).toContain("m.py")
    const hashLine = block.split("\n").find(l => l.startsWith("rules-check-report "))
    expect(hashLine).toBeTruthy()
  })

  test("allows non-commit and non-shell calls", async () => {
    expect(
      await mod.commitGate(ctx, { tool: "shell", input: { command: "ls" }, sessionID: "s1" }, gateRepo),
    ).toBeNull()
    expect(
      await mod.commitGate(ctx, { tool: "bash", input: { command: "git commit -m x" }, sessionID: "s1" }, gateRepo),
    ).toBeNull()
  })

  test("passes when the session carries a fresh full report; content change re-blocks", async () => {
    const probe = await mod.commitGate(
      ctx,
      { tool: "shell", input: { command: "git commit -m x" }, sessionID: "s1" },
      gateRepo,
    )
    const hash = probe!.match(/^rules-check-report ([0-9a-f]{12})$/m)![1]

    const reporter = {
      session: {
        context: async () => [
          {
            content: [
              { type: "text", text: `rules-check-report ${hash}\nm.py: GE0004 — named constant missing` },
            ],
          },
        ],
      },
    }
    expect(
      await mod.commitGate(
        reporter,
        { tool: "shell", input: { command: "git commit -m x" }, sessionID: "s1" },
        gateRepo,
      ),
    ).toBeNull()
    // Verified fingerprint is remembered: same state passes even without a report.
    expect(
      await mod.commitGate(
        ctx,
        { tool: "shell", input: { command: "git commit -m x" }, sessionID: "s1" },
        gateRepo,
      ),
    ).toBeNull()

    // Content change → new fingerprint → block again.
    writeFileSync(join(gateRepo, "m.py"), "x = 3\n")
    const again = await mod.commitGate(
      ctx,
      { tool: "shell", input: { command: "git commit -m x" }, sessionID: "s1" },
      gateRepo,
    )
    expect(again).toContain("COMMIT BLOCKED")
  })
})

describe("fingerprint", () => {
  test("stable across calls, order-independent, content-sensitive", async () => {
    const digest = async (p: string) => `hash(${p})`
    const a = await fingerprint(["a.py", "b.py"], digest)
    const b = await fingerprint(["b.py", "a.py"], digest)
    expect(a).toBe(b)
    const c = await fingerprint(["a.py", "c.py"], digest)
    expect(c).not.toBe(a)
    expect(a).toMatch(/^[0-9a-f]{12}$/)
  })
})

describe("parseReport", () => {
  const hash = "abc123def456"
  test("full coverage with OK and rule lines passes", () => {
    const text = [
      "checked per policy",
      `rules-check-report ${hash}`,
      "src/a.py: OK",
      "src/b.py: TY0002, GE0004 — annotate and name the constant",
    ].join("\n")
    const r = parseReport(text, ["src/a.py", "src/b.py"], hash)
    expect(r.ok).toBe(true)
    expect(r.missing).toEqual([])
    expect(r.invalid).toEqual([])
  })

  test("missing file line fails and names it", () => {
    const text = [`rules-check-report ${hash}`, "src/a.py: OK"].join("\n")
    const r = parseReport(text, ["src/a.py", "src/b.py"], hash)
    expect(r.ok).toBe(false)
    expect(r.missing).toEqual(["src/b.py"])
  })

  test("stale hash header fails", () => {
    const text = ["rules-check-report 000000000000", "src/a.py: OK"].join("\n")
    const r = parseReport(text, ["src/a.py"], hash)
    expect(r.ok).toBe(false)
    expect(r.invalid.length).toBeGreaterThan(0)
  })

  test("garbage line for a listed file fails", () => {
    const text = [`rules-check-report ${hash}`, "src/a.py was reviewed"].join("\n")
    const r = parseReport(text, ["src/a.py"], hash)
    expect(r.ok).toBe(false)
    expect(r.missing).toEqual(["src/a.py"])
  })
})
