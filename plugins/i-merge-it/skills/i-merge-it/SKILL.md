---
name: i-merge-it
description: Tell Claude that you merged the PR. It returns to the default branch, updates it, and deletes the merged branches, local and on origin, without asking.
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/scripts/tidy.py")
---

# I merge it

The user has merged their PR and wants the repository tidied. Invoking this skill is the approval for all of it: run it straight through, without a confirmation or a plan.

1. From the user's repository, run exactly `"${CLAUDE_SKILL_DIR}/scripts/tidy.py"`. It fetches, switches to the default branch, fast-forwards it, and deletes each branch whose work is known to be merged. If it exits with an error, report the error and stop. It refuses to run in a linked worktree: do not work around that by changing directory or running git commands yourself; tell the user to run this skill from the main checkout. If it is cut off before the JSON, list the `deleting ...` lines it printed with their SHAs: those branches may be gone.
2. Report in the user's language, in a few lines:
   - The branch now checked out and its head commit.
   - The branches deleted, local and remote, each with its short SHA so that it can be restored.
   - Every entry in `problems`. When `started_on` is among `kept`, say so first with the reason: the user believes that branch is merged. "has an open PR" means that the merge has not happened on GitHub.
   - The other `kept` branches with their reasons, grouped by reason when there are many.
   - `uncommitted` files, when there are any: they are now on the default branch.

A branch the script kept stays. Forcing a deletion, discarding or stashing changes, and removing a worktree each need the user's word.
