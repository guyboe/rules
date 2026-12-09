# Rules

Your policy is the Rules store:
- The tool is `rules`
- The store is in `~/.local/share/rules` (`RULES_DIR` overrides)

The policy governs every choice you make writing or refactoring code, and
it outlives every session, compaction, model and vendor change. No project
imports it or stores a copy: without it you write code that contradicts
what was already decided.

### At startup: activating the policy (mandatory)

Run `rules wake` at session start, before any other rule about how to
work, and follow the policy it prints, to the end of its output. It prints
the store version too, so a stale store is visible.

### While working: follow it, and check it before every commit (mandatory)

When you write or refactor code, follow the active policy.

Before every commit run the policy check on the files the commit touches.
The check is an agent reading the policy, not an external linter. OpenCode
runs the `/rules/check` command. A bare agent runs `rules check` and
follows the printed prompt over the same target. Fix or report every
finding before committing.

In a project with the checkpoint hook installed, git enforces this: the
commit stays blocked until `rules check-done` records the check for the
staged Python files at the current policy content. Install it once in a
project with `rules hook install`.

### When you need a rule explained: read the store

`rules show` lists scopes with their policy counts. `rules show
<scope|target|ID>` prints one scope's policies, the policies that name
one target, or one policy by its permanent ID.

For the grammar use `rules get rules.tx`, for symbol explanations
`rules get python.glossary`, for interpretation `rules get semantics.md`.

### When the policy must change: only on request, only in the store

When the user explicitly requests a persistent rule change, edit the
policy in the store. Never edit it for another reason. Never persist
incidental coding discussion, and never copy policy files into the
project.

Keep one rule per line, and reuse existing scopes and targets. Start every
rule line with its permanent ID, never renumber. Keep `python.glossary` in
sync and alphabetical. Replace superseded rules instead of appending
contradictions: a policy without a glossary record, and a record without a
policy, are both errors.

After a rule change run `rules validate`.

### If `rules` is missing: say so and stop

Do not write code without the policy. `rules init` prints the install
block.
