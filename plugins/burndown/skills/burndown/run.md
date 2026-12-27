# Burndown: one pass

Run this once per wake-up, and whenever the worker finishes. Read the approval and Rules sections of `SKILL.md` next to this file first; they apply here. Never wait inside a pass with `sleep` or a watch command.

The run file is the memory of the run, because the conversation may be summarized. Read it at the start of the pass and update it as soon as something changes. When it disagrees with GitHub, GitHub is right. If its `Owner` is not the token in the loop prompt, another session has taken the run over: call `ScheduleWakeup` with `stop: true`, change nothing, and say so. Check this again before starting a worker and before a merge.

## Run file

- `State` (`running` or `stopped`), `Owner`, merge method, start time, time of the last pass, the issues in scope
- `Queue`: issue numbers in order
- `Worker`: the issue or PR it is on, its agent ID, and its start time; or none
- `Open PRs`: number, issue, branch, agent ID of its worker, critical areas, rounds of fixes, CI reruns, since when it has had no checks
- `Merged`: PR, issue, merge commit, critical areas, CI of the merge commit (`pending`, `green`, or `red`)
- `Skipped`: issue, one-line reason, link to the comment
- `Private`: possible vulnerabilities found on the way
- `Failures in a row`

## Pass

1. **Default branch.** First run `burndown.py pr` for every PR in `Open PRs`, and record those that are merged, with `mergeCommit`. An earlier session may have been cut off right after a merge. Then read the CI result of each merge commit that is not `green` yet, with `gh run list --commit <sha>` or the commit's check runs.
   - **Pending:** merge nothing until it has finished. If no check has appeared 15 minutes after the merge, the default branch has no CI: count it as `green` and say so in the report.
   - **Red:** rerun the failed job once. If it fails again and the log shows that a merged PR of this run caused it, the next worker task is a PR that reverts that merge. It goes through the same gate, and it is the only PR that may be merged while the branch is red. After it is merged and green, reopen the issue, comment with the failure, and queue it again once; the second time, give up on it. If this run did not cause the failure, stop the run (**End**).
2. **Open PRs.** Act on the `gate` of each:
   - `ready`: merge it (**Merge**). At most one merge per pass.
   - `fix`: give it to a worker (step 3).
   - `wait`: leave it. If all that is left is `approval_required`, `changes_requested`, `blocked_by_branch_rule`, or `no_checks`, and that has not changed for 15 minutes, it waits for a person. Such a PR no longer keeps the run going, but it still counts toward the limit of three and in the comparison of files.
   - `closed` by someone else: skip the issue without commenting.
   - `not_ours`: never touch it, and take it off the list.
3. **Worker.** At most one worker runs at a time, because there is one worktree. If none is running, start the first that applies:
   - A revert from step 1.
   - An open PR whose gate is `fix`, or that is `ready` but has source files in `base_overlap` or `base_overlap` null: continue the worker that made it with `SendMessage`, or start a new one if that fails. After three rounds that changed code, or three in a row that changed nothing, give up on it: close the PR, keep its branch, and post what was tried on the issue as a question, in the form that **Ask** in `worker.md` gives, with the label.
   - The next issue in the queue, if fewer than three PRs are open and none of its `paths` is a source file that an open PR changes. If the first one collides, take the next one that does not. Run `burndown.py queue` for that issue again first, and pass over it if it is no longer `ready` or `answered`.
4. **Next wake-up.** Call `ScheduleWakeup` with the same loop prompt: 270 seconds when a check is pending or a PR is settling, otherwise 1800 seconds as a fallback while a worker runs. The end of a worker wakes the session by itself.

## Starting a worker

Use the Agent tool with `general-purpose`, in the background, without a `model`, so that it runs on the session's model. One fresh agent per issue keeps the issues out of each other's context. The prompt gives: the absolute path of `worker.md` to read first, the repository, the default branch, the worktree, the task (fix issue N, address the blockers of PR N, or revert PR N), and what a former worker left behind, if anything. For a PR, tell it to run `burndown.py pr` itself instead of pasting findings.

When it finishes, check its result before recording it:

- **pr:** the report has the reproduction failing before the change and passing after it, and says what became of each review. If one is missing, send the worker back. If the worker could not run a review that the change needs, run that skill yourself before the merge: `code-review` with `high origin/<base>...<branch>`, or `security-review` from the run's worktree while the PR's branch is checked out there and no worker is running. A Codex review that could not run holds up nothing.
- **skipped:** the question and the label are on the issue.
- **fixed_already:** the issue is closed with evidence.
- **failed:** the worker could not work at all (no disk space, no tool, no network). Put the issue back in the queue and add one to `Failures in a row`. Any other result sets it to zero.

## Merge

1. Run `burndown.py pr` again right before merging; it must still say `ready`, because findings and checks can change without a new commit.
2. If `base_overlap` lists source files or is null, do not merge: the default branch may have changed the same files after CI ran. Have a worker rebase it first. Documentation and changelog files do not count.
3. Merge the exact commit that was judged: `gh pr merge <number> --repo <owner>/<repo> --squash --match-head-commit <headRefOid>`, or `--merge` when that is the method in the run file.
4. Confirm with `gh pr view` that it is merged, and that the issue is closed if the body says `Closes`. Record the merge commit with its CI as `pending`.
5. Delete the branch: `git push origin --delete <branch>` if it still exists, and the local one with `git branch -D` once the worktree is not on it.

## End

Stop when the queue is empty, no worker is running, no open PR is left to act on, and the CI of every merge commit is `green`; or after three failures in a row, or when the default branch is red for a reason outside this run. First run `burndown.py queue` once more, and go on if an issue in scope has become `answered`. Issues opened during the run are not added, so that the run ends.

Then call `ScheduleWakeup` with `stop: true`, set `State` to `stopped`, remove the worktree with `git worktree remove` if it is clean, and report.

## Report

Lead with the counts: merged, waiting for answers, left open. Then:

1. **Merged changes in critical areas**, to look at before the next release: PR, what changed, and what to check. These are changes to authentication, authorization, secrets, money, personal data, or code that can lose or delete data.
2. **Questions**, grouped by issue with the link: each question, its options, and the recommendation, short enough to answer from the report. Say that answering on the issue and running `/burndown:burndown` again picks them up.
3. PRs left open and why, issues left out (someone else is on it, untrusted author, not a bug), issues opened on the way, and possible vulnerabilities that were not filed.
4. The other merged PRs, one line each.
