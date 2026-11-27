---
description: Check a project repository or files against the Rules policy before committing.
---

Check the code below against the Rules policy. Read every store file you
need with `rules get`. Never write to the store from this check. A rule
change goes through the user and `/rules/add`.

Target: $ARGUMENTS

If $ARGUMENTS is empty, check the working tree of the repository in the
current working directory. Then continue.

Stage 1 (gather, read-only):
1. Run `rules wake`. Read every policy line.
2. Run `rules get python.glossary`. A policy applies to a construct only
   when every one of its conditions holds under the glossary reading.
3. A rule applies to new or edited code. Existing committed code that a
   rule rewrites wholesale stays as is. When unsure whether the target
   is new code, ask.

Stage 2 (scan, read-only):
4. Run `rules scan <target>` and read its three sections. Treat them as
   your worklist, not as verdicts:
   - `confirmed:` the scanner verdict is the rule verdict. Report each
     finding. Then search the file for the same pattern yourself and add
     every remaining occurrence.
   - `candidate:` a hint, not a verdict. Check the glossary conditions
     of the rule ID before you apply it. Keep the candidates whose
     conditions all hold and drop the rest.
   - `manual:` no detector exists for these IDs. Scan the files for
     each such policy yourself, line by line.
5. Scan the relevant files. When a policy marks one violation of a
   mechanical pattern, search the file for the same pattern and check
   every remaining occurrence before reporting.
6. For every violation record: file, line, the rule ID, and the reason
   the conditions hold. Cite the ID (for example `GE0003`).

Stage 3 (report, read-only, one message):
7. Group the findings by rule ID: file and line, the policy line, and the
   reason. FORBID and USE come first, then PREFER and AVOID. Report one
   line for every policy in the store. Write a finding, or write
   `CLEAN <ID>` and name the files you viewed. Never drop a policy from
   the report without a line.
8. If no policy applies to any file, or no condition holds, say so
   explicitly. Never invent findings.
9. Stop. Make NO edits. Wait for the user to choose which findings to fix.

Stage 4 (fix, only after explicit user selection):
10. Fix only the findings the user selected, one at a time, testing after
    each. Apply every remaining occurrence of the same pattern in the
    file in the same pass.
11. Re-run `rules scan` on the changed files. Report what changed.

Never touch unrelated files. If a policy is ambiguous in the target
context, report it as a question instead of guessing. If the store path
is wrong, say so instead of guessing.
