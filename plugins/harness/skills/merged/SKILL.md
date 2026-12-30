---
name: merged
description: Tell Claude that you merged the PR. It returns to the default branch, updates it, and deletes the merged branches, local and on origin, without asking. `local` pulls the current branch and deletes only merged local branches.
argument-hint: "[local]"
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/scripts/tidy.py" --everywhere), Bash("${CLAUDE_SKILL_DIR}/scripts/tidy.py" --local)
---

# Merged

Invoking this skill is the approval for all of it: run it straight through, without a confirmation or a plan. Without an argument, do **Everywhere**; with `local`, do **Local**. For any other argument, say that only `local` is known, and stop.

If the script exits with an error, report the error and stop. If it is cut off before the JSON, list the `deleting ...` lines it printed with their SHAs: those branches may be gone. A branch the script kept stays.

## Everywhere

The user has merged their PR and wants the repository tidied.

1. From the user's repository, run exactly `"${CLAUDE_SKILL_DIR}/scripts/tidy.py" --everywhere`. It fetches, switches to the default branch, fast-forwards it, and deletes each branch whose work is known to be merged. It refuses to run in a linked worktree: do not work around that by changing directory or running git commands yourself; tell the user to run this skill from the main checkout.
2. Report in the user's language, in a few lines:
   - The branch now checked out and its head commit.
   - The branches deleted, local and remote, each with its short SHA so that it can be restored.
   - Every entry in `problems`. When `started_on` is among `kept`, say so first with the reason: the user believes that branch is merged. "has an open PR" means that the merge has not happened on GitHub.
   - The other `kept` branches with their reasons, grouped by reason when there are many.
   - `uncommitted` files, when there are any: they are now on the default branch.

Forcing a deletion, discarding or stashing changes, and removing a worktree each need the user's word.

## Local

The user wants the current branch pulled and the merged local branches gone. Never delete or push anything on a remote.

1. From the user's repository, run exactly `"${CLAUDE_SKILL_DIR}/scripts/tidy.py" --local`. It pulls the current branch, fast-forward only, then deletes each local branch whose work is known to be merged. A pull that fails does not stop the deletions.
2. Report in the user's language, in a few lines:
   - What was `pulled` into the current branch (`now_on`).
   - The branches deleted, each with its short SHA so that it can be restored with `git branch <name> <sha>`.
   - Every entry in `problems`.
   - The `kept` branches with their reasons, grouped by reason when there are many. For one that is merged but checked out in a worktree, say that it can go once that worktree is removed or switched to another branch.

Forcing a deletion and removing a worktree each need the user's word, and so does merging or rebasing a branch that could not be fast-forwarded.
