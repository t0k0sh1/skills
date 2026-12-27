---
name: prune-local
description: Pull the current branch, then delete the local branches whose work is merged, without asking. Changes nothing on origin and does not switch branches.
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/skills/i-merge-it/scripts/tidy.py" --local)
---

# Prune local

The user wants the current branch pulled and the merged local branches gone. Invoking this skill is the approval: run it straight through, without a confirmation or a plan. Never delete or push anything on a remote.

1. From the user's repository, run exactly `"${CLAUDE_PLUGIN_ROOT}/skills/i-merge-it/scripts/tidy.py" --local`. It pulls the current branch, fast-forward only, then deletes each local branch whose work is known to be merged. A pull that fails does not stop the deletions. If it exits with an error, report the error and stop. If it is cut off before the JSON, list the `deleting ...` lines it printed with their SHAs: those branches may be gone.
2. Report in the user's language, in a few lines:
   - What was `pulled` into the current branch (`now_on`).
   - The branches deleted, each with its short SHA so that it can be restored with `git branch <name> <sha>`.
   - Every entry in `problems`.
   - The `kept` branches with their reasons, grouped by reason when there are many. For one that is merged but checked out in a worktree, say that it can go once that worktree is removed or switched to another branch.

A branch the script kept stays. Forcing a deletion and removing a worktree each need the user's word, and so does merging or rebasing a branch that could not be fast-forwarded.
