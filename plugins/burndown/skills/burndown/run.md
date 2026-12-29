# Burndown: one pass

Run this once per wake-up, and whenever the worker finishes. Read the approval and Rules sections of `SKILL.md` next to this file first; they apply here. Never wait inside a pass with `sleep` or a watch command. `burndown.py` is `scripts/burndown.py` next to this file.

## Run file

The run file is the memory of the run, because the conversation may be summarized and the session may end at any point. Read it at the start of the pass and write every change to it at once. When it disagrees with GitHub, GitHub is right.

- `State` (`running`, `draining`, or `stopped`), `Owner`, merge method, start time, time of the last pass, scope
- `Queue`: issue numbers in order
- `Worker`: the task, its agent ID, and its start time; or a review in the session, with the PR and its start time; or none
- `Open PRs`: number, issue, branch, head SHA that the run pushed, agent ID of its worker, critical areas, rounds, what it waits for and since when
- `Merged`: PR, issue, merge commit, critical areas, and its state: `pending`, `green`, `red`, or `reverted`
- `Skipped`: issue, reason, link to the comment
- `Filed`: issues that the run opened, with the link to the question where one was asked
- `Private`: possible vulnerabilities found on the way
- `Failures in a row`

**Draining.** While `State` is `draining`, the run starts no issue from the queue and does not look for new ones. An issue that a step puts back in the queue stays there for the next run. Everything else goes on as usual: the running worker finishes, open PRs are fixed, rebased, and merged, and a merge that turns the default branch red is reverted. The other cases under **End** still end it, with work unfinished.

**Owner.** Before each pass, before starting a worker, and before a merge, compare `Owner` with the token in the loop prompt. If they differ, another session has taken the run over: call `ScheduleWakeup` with `stop: true`, go back to the main checkout with `cd`, change nothing, and say so.

## Pass

1. **Look.** Run `burndown.py pr` for each of the `Open PRs`. Record those that turn out to be merged with their `mergeCommit`, because a session can end right after a merge.
2. **Default branch.** For each entry in `Merged` that is not `green` or `reverted`, run `burndown.py commit --repo <owner>/<repo> <merge commit>` and act on `ci`. It leaves out workflows that a schedule started, because they run on whatever commit is the newest: they neither hold up merges nor cause a revert. Their results are for the report only (**End**). While an entry is neither, merge nothing but a revert.
   - `green`: record it.
   - `no_checks`: `pending` for 15 minutes after the merge, then `green`; say so in the report.
   - `pending`: wait. After two hours, stop the run (**End**) and name the check, which may need an approval.
   - `cancelled` or `red`: when the default branch has a newer commit, judge that one, which contains the merge. If it is `green`, the entry is `green`, because somebody repaired it. If its CI has not finished, wait.
   - Still `cancelled` or `red`: rerun the failed jobs once. If it stays `red` and the log shows that this run did not cause it, or it stays `cancelled`, stop the run (**End**).
   - Otherwise revert the merge. Look for a PR from the branch `burndown/revert-<PR number>` in any state first (`gh pr list --head <branch> --state all`), because an earlier session may have made it. If there is none, that revert is the next worker task. It goes through the same gate as every PR.
   - Once the revert's own merge commit is `green`, set the reverted entry to `reverted`. Then reopen the issue, comment with the failure, and queue the issue again; after its second revert, ask on the issue instead (**Ask** in `worker.md`).
   - If the revert itself waits for a person or turns the branch red, stop the run and lead the report with it.
3. **Open PRs.** Act on the `gate` of each:
   - `ready`: **Merge**. At most one per pass.
   - `fix`: a worker task.
   - `wait`: leave it. It **waits for a person** when `wait` holds `draft`, `approval_required`, or `changes_requested`, when `no_checks` or `blocked_by_branch_rule` has lasted 15 minutes, or when anything else has lasted two hours.
   - `closed`: unless this run closed it, somebody decided against it. Move the issue to `Skipped`, and comment on it that a reply there takes it up again, ending with `<!-- burndown-closed -->`, so that no later run repeats the change.
   - `not_ours`: take it off the list and never touch it.

   When `foreign_commits` is not empty, or the head SHA differs from the recorded one, somebody else pushed: the PR waits for a person, whatever its gate says. For a PR of an earlier session without a recorded SHA, record the current one if `foreign_commits` is empty. `unreviewed` in `wait` means that no review is recorded for the present head, also on a PR of an earlier version that kept no record. When no worker is running and nothing else makes the PR wait for a person, review it as **Reviewing in the session** says. By itself it never makes a PR wait for a person, however long it lasts; a review that cannot run does, and `Open PRs` records that, so that no later pass tries again.
4. **New issues.** When the scope is every open issue, the run is not draining, and no worker is running, run `burndown.py queue --repo <owner>/<repo> --added-since <start time>`. Put `ready` ones that are in none of the lists in the queue, in the order that step 6 of **Start** in `SKILL.md` gives. It leaves out the issues that this run filed itself: they wait for the next run, so that a run which keeps finding defects still ends.
5. **Worker.** There is one worktree, so at most one worker runs at a time. Stop one that has run for four hours with `TaskStop`, and treat it as `failed`. If none is running, start the first task that applies:
   - a revert;
   - an open PR that does not wait for a person and has the gate `fix`, or is `ready` but needs a rebase (**Merge**, step 2). Continue the worker that made it with `SendMessage`, or start a new one. A round that only rebased, or only acknowledged comments without a valid finding, does not count. After three other rounds, give up on the PR: close it, keep its branch, and ask on the issue with what was tried. After ten rounds of any kind, it waits for a person;
   - unless the run is draining, the next issue in the queue, if fewer than three PRs are open, those that wait for a person included, and none of its `paths` is a source file that one of them changes. If the first issue collides, take the next one that does not. Run `burndown.py queue` for that issue again first, and pass over it unless it is still `ready` or `answered`.
6. **Next wake-up.** If the run is over, go to **End**. Otherwise call `ScheduleWakeup` with the same loop prompt: 270 seconds when a check is pending or settling, and 1800 seconds otherwise. The end of a worker wakes the session by itself.

## Starting a worker

Run `cd <worktree>` first, as a command of its own, and check with `pwd` that it holds. A worker starts in the directory that this session is in, and the review skills read the diff from there: `security-review` takes no range, so that a worker started in the main checkout gets an empty diff. Then use the Agent tool with `general-purpose`, in the background, without a `model`, so that it runs on the session's model. One fresh agent per issue keeps the issues out of each other's context. The prompt gives: the absolute path of `worker.md` to read first, the repository, the default branch, the worktree, the run file and the `Owner` token, and the task (fix issue N, address the blockers of PR N, or revert PR N with its merge commit and merge method). For a PR, tell it to run `burndown.py pr` itself instead of pasting findings; only the findings of a review in the session, which are not on GitHub, go into the prompt.

When it finishes, check its result before recording it:

- **pr:** the PR exists, and the result has the reproduction failing before the change and passing after it, and says what became of each review. A review that saw no changed files did not run, and neither did one that the worker replaced by reading the diff itself. If something is missing, send the worker back. If a review could not run or did not see the final code, the body says `Reviews pending` and has no `burndown-reviewed` marker for the head: go on with **Reviewing in the session**.
- **skipped:** the question and the label are on the issue.
- **not_a_bug**, **fixed_already**: record it.
- **waiting:** the PR waits for a person.
- **superseded:** another session owns the run. Stop as under **Owner**.
- **failed:** the worker could not work at all (no disk space, no tool, no network). Put the issue back at the end of the queue, or in `Skipped` when it failed before, and add one to `Failures in a row`. Any other result sets it to zero.

Whatever the result, record the issues that the worker opened in `Filed`.

## Reviewing in the session

For a PR of this run that is `unreviewed`, while no worker is running:

1. Record the review in `Worker`, and start no worker until every review has returned: a worker would switch the worktree to another branch. Clear the worktree as in step 2 of **Issue** in `worker.md`, and if the local branch has commits that `origin` does not have, keep them on a `burndown/leftover-<UTC time>` branch. Then run `git fetch origin` and `git switch -C <branch> origin/<branch>`, and check that `git rev-parse HEAD` is the recorded head SHA. A local branch can be older than the PR.
2. Run the reviews that `Reviews pending` names. Without that line, run `code-review`, and `security-review` when step 1 of **Publish** in `worker.md` asks for it. Use `code-review` with `high origin/<default branch>...<branch>`; `security-review` reads the worktree that the session is in.
3. Set `Worker` to none when the reviews have returned. Give valid findings about the change to a worker, in its prompt. This counts as a round under step 5 of **Pass**, with its limits.
4. When none is open and the head on GitHub is still the one you reviewed, remove `Reviews pending` from the body, end it with `<!-- burndown-reviewed <full head SHA> -->`, and mark the PR ready if it is a draft of an earlier version.

If you cannot run a review either, the PR waits for a person: say so in `Open PRs`.

## Merge

1. Run `burndown.py pr` again right before merging, because findings and checks can change without a new commit. It must still say `ready`, with the recorded head SHA, and the PR's issue must be in scope.
2. If `base_overlap` is null or lists source files, do not merge: the default branch changed the same files after CI ran, and the PR needs a rebase first. Documentation and changelog files do not count.
3. `gh pr merge <number> --repo <owner>/<repo> --squash --match-head-commit <headRefOid>`, or `--merge` when that is the method in the run file.
4. Read the merge commit with `gh pr view` and record it as `pending`.
5. If no worker is running, detach the worktree (`git switch --detach origin/<default branch>` after a fetch) and delete the branch, on `origin` if it still exists and locally with `git branch -D`. Otherwise do it in the first pass without a worker.
6. If the PR was partial, run `burndown.py queue` for its issue. When it says `ready`, the questions about the rest were never posted: queue the issue again.

## End

The run is over in one of these cases:

- **Nothing can go on:** no worker is running, no open PR is left that does not wait for a person, every entry in `Merged` is `green` or `reverted`, and no issue in the queue can be started. Before you accept this, run `burndown.py queue` for the scope once more, and go on if it shows an `answered` or `ready` issue that can be started and that this run has not handled since. Do not count issues with `filed_by_burndown` that were created after the start time. When the scope is numbers or a query, do not count any issue created after it.
- **Drained:** the run is draining, no worker is running, no open PR is left that does not wait for a person or, when merges are denied, for its merge, and every entry in `Merged` is `green` or `reverted`. The issues still in the queue are not started.
- **Merges are denied**, and the limit of three open PRs is reached.
- **Three failures in a row**, or one of the stops in step 2 of **Pass**. Stop a running worker first. These end the run even when issues could be started.

Run `burndown.py commit` once more for each merge of this run and for the newest commit of the default branch, and note their `scheduled_failures` and `scheduled_pending`. Then call `ScheduleWakeup` with `stop: true`, set `State` to `stopped`, go back to the main checkout with `cd`, remove the worktree with `git worktree remove` if it is clean, and report.

## Report

Lead with a default branch that is still red, if it is, and then the counts: merged, waiting for answers, left open, not started. Then:

1. **Merged changes in critical areas**, to look at before the next release: PR, what changed, and what to check. These are changes to authentication, authorization, secrets, money, personal data, or code that can lose or delete data.
2. **Questions**, grouped by issue with the link, those on issues in `Filed` included: each question, its options, and the recommendation, short enough to answer from the report. Say that answering on the issue and running `/burndown:burndown` again picks them up.
3. PRs left open and what each waits for, reverted PRs, issues left out or not started and why, issues this run filed, which the next run takes up (those with a question once it is answered), scheduled workflows that failed or had not finished, with the note that this run did not judge whether a merge caused a failure, and possible vulnerabilities that were not filed.
4. The other merged PRs, one line each.
