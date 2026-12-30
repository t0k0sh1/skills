# Split

Open the agreed parts as one PR each, after **Open** in `SKILL.md` has reviewed the whole change (its steps 2 to 7).

If the current branch already has an open PR, ask the user which part that PR keeps before going on.

1. Create a local branch `<change>-whole` from HEAD, commit the uncommitted changes that belong to this change on it, and rebase it onto `origin/<base>`. Never push it. If uncommitted changes remain, ask the user what to do with them.
2. For each part, in the agreed order, create its branch: from `origin/<base>` when it stands alone, from the parent part's branch when it builds on one. Bring over its files with `git restore --source=<change>-whole --staged --worktree -- <paths>`; when a file is shared between parts, take only this part's hunks. Commit, and run the project's checks for the touched paths when the repository documents them. If a part fails on its own, or the split no longer fits the change after the review fixes, ask the user.
3. Check that nothing was lost: on a detached HEAD at `origin/<base>`, merge every part's branch, and confirm that `git diff <change>-whole` is empty. Do not push until it is.
4. For each part, parents first, switch to its branch, push it, and create its PR as in steps 8 to 11 of **Open** in `SKILL.md`, so that the checks quoted in its body ran on that part alone. A stacked PR's `--base` is its parent's branch, and its body links the parent PR. Once all of them exist, check every title and body against `issue-links.md`: each issue that the split resolves has exactly one closing PR.
5. Switch to the first part's branch and delete `<change>-whole` with `git branch -D`.
