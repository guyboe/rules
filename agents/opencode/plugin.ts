/**
 * OpenCode plugin: Rules policy integration.
 *
 * - Runs `rules wake` once per process and injects a short status note into
 *   every model dispatch (session context hook).
 * - Gates `shell` tool calls whose command is a `git commit`: the commit is
 *   blocked until the agent posts a policy-check report covering every
 *   changed Python file, one line per file, skips forbidden.
 *
 * Helpers `listPyFiles`, `fingerprint`, and `parseReport` are exported for
 * tests; importing this module has no side effects.
 */

import { createHash } from "node:crypto"
import { appendFileSync, readFileSync, realpathSync } from "node:fs"
import { dirname, join } from "node:path"

const DEBUG = "/tmp/opencode/rules-plugin-debug.log"
const debug = (...parts: unknown[]) => {
  try {
    appendFileSync(DEBUG, parts.map(p => (typeof p === "string" ? p : JSON.stringify(p))).join(" ") + "\n")
  } catch {}
}

/** Wake, cached. Exported for tests; the plugin setup calls it lazily. */
export async function wakeOnce(): Promise<void> {
  if (state.wakeRun && Date.now() - state.wakeRun.at <= WAKE_TTL_MS) return
  await runWake(pluginRoot())
}

/** True when the wake note is due for injection (first dispatch or TTL expired). */
export function noteDue(): boolean {
  return !state.wakeRun || Date.now() - state.wakeRun.at > WAKE_TTL_MS
}

/** Git runner injected by the plugin and by tests: async `git -C root ...` returning stdout. */
export type Git = (root: string, ...args: string[]) => Promise<string>

const PY = ".py"
const REPORT_HEADER_PREFIX = "rules-check-report "
const FINGERPRINT_LENGTH = 12
const WAKE_TTL_MS = 10 * 60 * 1000

export function pluginRoot(): string {
  try {
    return dirname(dirname(realpathSync(import.meta.path)))
  } catch {
    return process.cwd()
  }
}

export function rulesBin(): string {
  // The CLI is a uv tool: a real launcher on PATH, never a store-relative
  // path. The store is data; the launcher comes from `uv tool install`.
  return "rules"
}

export function isCommitCommand(command: string): boolean {
  // Drop quoted segments first: a command that only MENTIONS `git commit`
  // inside a string (an echo, a prompt passed to another tool) must not gate,
  // while `git commit -m "message"` keeps matching after its quoted message.
  const unquoted = command.replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g, " ")
  const tokens = unquoted.split(/(?:\s|&&|;|\||\(|\))+/).filter(Boolean)
  return tokens.some((t, i) => t === "git" && tokens[i + 1] === "commit")
}

/** Files whose change a commit would carry: modified and added `.py` paths, deletions excluded. */
export async function listPyFiles(git: Git, root: string): Promise<string[]> {
  const status = await git(root, "diff", "--name-status", "HEAD").catch(() => "")
  const untracked = await git(root, "ls-files", "--others", "--exclude-standard").catch(() => "")
  const names = [...status.split("\n"), ...untracked.split("\n")]
  const out = new Set<string>()
  for (const raw of names) {
    if (!raw.trim()) continue
    const line = raw.trim()
    const status = line.slice(0, 1)
    const path = status === "" ? line : line.slice(1).trim()
    if (status === "D" || !path.endsWith(PY)) continue
    out.add(path)
  }
  return [...out].sort()
}

/** First 12 hex chars of the sha256 over sorted `path\0sha256(content)\0` records. */
export async function fingerprint(
  files: string[],
  digest: (path: string) => Promise<string>,
): Promise<string> {
  const h = createHash("sha256")
  for (const path of [...files].sort()) {
    h.update(path)
    h.update("\0")
    h.update(await digest(path))
    h.update("\0")
  }
  return h.digest("hex").slice(0, FINGERPRINT_LENGTH)
}

export interface ReportResult {
  ok: boolean
  missing: string[]
  invalid: string[]
}

const LINE_RE = /^(\S[^:]*): (OK|[A-Z]{2}\d{4}(?:, [A-Z]{2}\d{4})*(?: — .*)?)$/

/** A report passes when the header names the current hash and every listed file has exactly one recognized line. */
export function parseReport(text: string, files: string[], hash: string): ReportResult {
  const lines = text
    .split("\n")
    .map(l => l.trim())
    .filter(l => l !== "")
  const header = lines.find(l => l.startsWith(REPORT_HEADER_PREFIX))
  if (!header || header.slice(REPORT_HEADER_PREFIX.length).trim() !== hash) {
    return { ok: false, missing: [], invalid: [`report header for ${hash} not found`] }
  }
  const body = lines.filter(l => l !== header)
  const seen = new Set<string>()
  const invalid: string[] = []
  for (const line of body) {
    const m = LINE_RE.exec(line)
    if (!m) continue
    const path = m[1].trim()
    if (files.includes(path) && !seen.has(path)) seen.add(path)
    else invalid.push(line)
  }
  const missing = files.filter(f => !seen.has(f))
  return { ok: missing.length === 0 && invalid.length === 0, missing, invalid }
}

function reportBlock(
  files: string[],
  hash: string,
  protocol: string,
): string {
  const list = files.map(f => `  ${f}`).join("\n")
  return [
    "COMMIT BLOCKED by the Rules policy: the check did not cover every changed Python file.",
    `Changed .py files (${files.length}):`,
    list,
    "Run the policy check over ALL of them now: `rules wake` gives the policy; judge each file against every rule that applies (glossary conditions) and fix the violations.",
    "Then post the report in your next message in EXACTLY this shape, one line per file, all files, no omissions:",
    `rules-check-report ${hash}`,
    `  <path>: OK`,
    `  <path>: ID0001, ID0002 — what and why`,
    `The gate compares the hash ${hash}; a report for an earlier state fails. After the report, commit again.`,
    "Terminal commits bypass this gate: run `rules hook install` once in the project to enforce the same checkpoint there.",
    protocol,
  ].join("\n")
}

const state = {
  wakeRun: null as { at: number; version: string } | null,
  verified: new Set<string>(),
}

async function runWake(_root: string): Promise<string> {
  const bin = rulesBin()
  let proc: ReturnType<typeof Bun.spawn>
  try {
    proc = Bun.spawn([bin, "wake"], { stdout: "pipe", stderr: "pipe" })
  } catch (e) {
    return `Rules store NOT activated: cannot run ${bin} (${e instanceof Error ? e.message : e}). Say so and stop code work until the store is installed (install.sh puts the rules CLI on PATH).`
  }
  const [out, err, code] = await Promise.all([
    new Response(proc.stdout).text(),
    new Response(proc.stderr).text(),
    proc.exited,
  ])
  if (code !== 0) return `Rules store NOT activated: ${bin} wake failed (${err.trim() || code})`
  state.wakeRun = { at: Date.now(), version: out.split("\n")[0]?.trim() ?? "" }
  return `Rules policy active (${state.wakeRun.version}). Wake already ran; do NOT run \`rules wake\` again. Commits are gated: before \`git commit\`, run the policy check over every changed Python file and post the rules-check-report. Details via \`rules show\`, \`rules get\`.`
}

function wakeNote(): string {
  if (!state.wakeRun) {
    return `Rules store NOT activated: \`rules wake\` has not run in this session. Say so and stop code work until it succeeds.`
  }
  if (Date.now() - state.wakeRun.at > WAKE_TTL_MS) {
    return `Rules policy is stale (loaded ${new Date(state.wakeRun.at).toISOString()}); run \`rules wake\` to refresh before committing.`
  }
  return `Rules policy active (${state.wakeRun.version}). Wake already ran; do NOT run \`rules wake\` again. Commits are gated: before \`git commit\`, run the policy check over every changed Python file and post the rules-check-report. Details via \`rules show\`, \`rules get\`.`
}

/** Decide and mutate for one shell tool call: return the block message, or null to allow the commit. */
export async function commitGate(
  ctx: any,
  event: { tool: string; input?: { command?: string }; sessionID: string },
  root: string,
): Promise<string | null> {
  if (event.tool !== "shell") return null
  const command = String(event.input?.command ?? "")
  if (!isCommitCommand(command)) return null

  const git: Git = async (r: string, ...args: string[]) => {
    const proc = Bun.spawn(["git", "-C", r, ...args], { stdout: "pipe", stderr: "pipe" })
    const [out, err, code] = await Promise.all([
      new Response(proc.stdout).text(),
      new Response(proc.stderr).text(),
      proc.exited,
    ])
    if (code !== 0) throw new Error(err.trim() || `git exit ${code}`)
    return out
  }

  const files = await listPyFiles(git, root)
  if (files.length === 0) return null

  const digest = async (p: string) => {
    try {
      return createHash("sha256").update(readFileSync(join(root, p))).digest("hex")
    } catch {
      return "absent"
    }
  }
  const hash = await fingerprint(files, digest)
  if (state.verified.has(hash)) return null

  let report = ""
  let fetchFailed = false
  try {
    const messages = await ctx.session?.context?.({ sessionID: event.sessionID })
    report = JSON.stringify(messages ?? [])
  } catch (e) {
    fetchFailed = true
    console.warn("[rules] messages unavailable:", e)
  }
  if (fetchFailed) {
    // Spec: verification failure = warn, allow. The first block already
    // forced the report protocol into the loop once; blocking forever on an
    // infra bug helps no one.
    debug("messages fetch failed; allowing the commit")
    return null
  }
  const result = parseReport(findReport(report), files, hash)
  if (result.ok) {
    state.verified.add(hash)
    return null
  }

  return reportBlock(
    files,
    hash,
    result.missing.length ? `Missing coverage: ${result.missing.join(", ")}.` : "",
  )
}

// Plain object, not Plugin.define: single-file plugins in ~/.config/opencode/plugins
// cannot resolve the @opencode/plugin package (same shape as the working
// simple-english.js plugin on OpenCode 2.x). Zero npm deps.
export default {
  id: "rules",
  async setup(ctx: any) {
    debug("setup reached, ctx keys:", Object.keys(ctx ?? {}).length)
    // git -C needs a directory string; project metadata is an object.
    const project: string =
      ctx.location?.project?.directory ?? ctx.location?.directory ?? process.cwd()

    const controller = new AbortController()
    void (async () => {
      for await (const event of ctx.event.subscribe({
        types: ["session.created"],
        signal: controller.signal,
      })) {
        debug("session.created", event.type)
        if (noteDue()) await wakeOnce()
      }
    })()

    // Resumed sessions never fire session.created: wake lazily on first dispatch.
    await ctx.session.hook("context", (event: any) => {
      if (noteDue()) void wakeOnce()
      event.system.push({
        type: "text",
        text: wakeNote(),
      })
    })

    await ctx.tool.hook("execute.before", async (event: any) => {
      debug("hook fired", event?.tool, String(event?.input?.command ?? "").slice(0, 80))
      if (noteDue()) await wakeOnce()
      // OpenCode's shell tool is `bash`; accept both names for safety.
      const toolEvent = { ...event, tool: ["bash", "shell"].includes(String(event?.tool)) ? "shell" : event?.tool }
      const block = await commitGate(ctx, toolEvent, project)
      if (block !== null) {
        debug("blocked")
        throw new Error(block)
      }
    })

    return () => controller.abort()
  },
}

/** Pull the last rules-check-report body out of a JSON-serialized message list. */
export function findReport(serialized: string): string {
  try {
    const data = JSON.parse(serialized)
    const texts: string[] = []
    const walk = (v: any) => {
      if (typeof v === "string") texts.push(v)
      else if (Array.isArray(v)) v.forEach(walk)
      else if (v && typeof v === "object") Object.values(v).forEach(walk)
    }
    walk(data)
    const headers = texts
      .flatMap(t => t.split("\n"))
      .map(l => l.trim())
      .filter(l => l.startsWith(REPORT_HEADER_PREFIX))
    if (headers.length === 0) return ""
    const last = headers[headers.length - 1]
    // The block demand itself embeds the current hash, so several texts carry
    // the header; the report is the chronologically LAST one (findLastIndex),
    // not the demand text findIndex would return.
    const idx = texts.findLastIndex(t => t.includes(last))
    return idx >= 0 ? texts[idx] : ""
  } catch {
    return ""
  }
}
