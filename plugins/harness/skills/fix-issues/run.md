# Fix issues: one pass

Run this once per wake-up, and whenever a worker finishes. Read the approval and Rules sections of `SKILL.md` next to this file first; they apply here. Never wait inside a pass with `sleep` or a watch command. `burndown.py` is `scripts/burndown.py` next to this file.

## Run file

The run file is the memory of the run, because the conversation may be summarized and the session may end at any point. Read it at the start of the pass and write every change to it at once. When it disagrees with GitHub, GitHub is right.

- `State` (`running`, `draining`, or `stopped` with the reason), `Owner`, `Mode` (`normal` or `fast`), number of workers, merge method, `Gated` (`yes` or `no`), start time, time of the last pass, scope
- `Queue`: issue numbers in order
- `Workers`: for each running worker its worktree, task with the issue or PR, agent ID, and start time; and a review in the session, with its worktree, the PR, and its start time; or none
- `Open PRs`: number, issue, branch, head SHA that the run pushed, agent ID of its worker, critical areas, rounds, open findings of a review in the session, what it waits for and since when
- `Merged`: PR, issue, merge commit, critical areas, and its state: `pending`, `green`, `red`, or `reverted`
- `Skipped`: issue, reason, link to the comment
- `Filed`: issues that the run opened, with the link to the question where one was asked
- `Private`: possible vulnerabilities found on the way
- `Failures in a row`

Only the session writes this file. Workers read `Owner` from it.

A worktree is **free** when no entry in `Workers` names it. A PR or issue is **taken** when one does.

**Draining.** While `State` is `draining`, the run starts no issue from the queue and does not look for new ones. An issue that a step puts back in the queue stays there for the next run. Everything else goes on as usual: running workers finish, open PRs are fixed, rebased, and merged, and a merge that turns the default branch red is reverted. The other cases under **End** still end it, with work unfinished.

**Owner.** Before each pass, before starting a worker, and before a merge, compare `Owner` with the token in the loop prompt. If they differ, another session has taken the run over: call `ScheduleWakeup` with `stop: true`, go back to the main checkout with `cd`, change nothing, and say so.

**Gated.** `Gated` is `yes` when GitHub merges by its own rules: the default branch requires the `reviewed` status, resolved conversations, and usually a branch that is up to date. `auto_merge.py` is `../pr/scripts/auto_merge.py`. Then, in addition to the rest of this file:

- Wherever a `burndown-reviewed` marker is written for a head, by a worker or in the session, the status goes on that commit too, right after the push and the body: `python3 <auto_merge.py> reviewed --repo <owner>/<repo> <number> --sha <head> --no-reserve`. Never without the marker's conditions. A session can end between the two: whenever `burndown.py pr` shows a marker for the present head but `pr.reviewed_status` false, set the status before you act on the gate.
- Before a worker task starts on a PR that this run has reserved, run `python3 <auto_merge.py> hold --repo <owner>/<repo> <number>`: otherwise GitHub merges the new head as soon as its status is set, before **Merge** has checked it.
- A PR that has only `behind_base` in `fix` is not a worker task, because each merge puts all the others behind again. When step 3 of **Pass** finds nothing to merge and step 2 holds up nothing, run `python3 <auto_merge.py> advance --repo <owner>/<repo> --unreserved <number>...` once, with the `Open PRs` that are not taken, do not wait for a person, have an issue in scope or are reverts, and have nothing in `fix` but `behind_base` and nothing in `wait` but `checks_pending`, `settling`, `mergeable_unknown`, or `blocked_by_branch_rule`. It takes the default branch into the one PR that is next; record the new head SHAs from `updated` and `finished`. When `updated.marked` is false, that PR waits for a person, and so does one in `stalled`.
- A head SHA that differs from the recorded one can be an update that a session did not live to record. Before step 3 of **Pass** takes it for somebody else's push: when `foreign_commits` is empty and `pr.reviewed_status` is false, run `advance --unreserved` for that number alone. When the status was there already, or `finished` or `updated` lists the PR with `marked` true, record the new SHA and go on with the PR.
- A revert is reviewed like any other change before it gets the marker and the status: see **Revert** in `worker.md`.

## Pass

1. **Look.** Run `burndown.py pr` for each of the `Open PRs`. Record those that turn out to be merged with their `mergeCommit`, because a session can end right after a merge.
2. **Default branch.** For each entry in `Merged` that is not `green` or `reverted`, run `burndown.py commit --repo <owner>/<repo> <merge commit>` and act on `ci`. It leaves out workflows that a schedule started, because they run on whatever commit is the newest: they neither hold up merges nor cause a revert. Their results are for the report only (**End**). What an entry that is neither holds up depends on `Mode`:

   - `normal`: merge nothing but a revert while there is one.
   - `fast`: `pending`, and `cancelled` while a newer commit's CI is running, hold up nothing. From the moment one is `red`, or still `cancelled` with no newer commit, merge nothing but a revert until none is.

   In both modes, start no issue from the queue while an entry is `red`, because its branch would begin with the failure.

   What to do for each `ci`:
   - `green`: record it.
   - `no_checks`: `pending` for 15 minutes after the merge, then `green`; say so in the report.
   - `pending`: wait. After two hours, stop the run (**End**) and name the check, which may need an approval.
   - `cancelled` or `red`: when the default branch has a newer commit, judge that one, which contains the merge. If it is `green`, the entry is `green`, because somebody repaired it. If its CI has not finished, wait.
   - Still `cancelled` or `red`: rerun the failed jobs once. If it stays `red` and the log shows that this run did not cause it, or it stays `cancelled`, stop the run (**End**).
   - Otherwise find the merge at fault. The suspects are the merges of this run after the newest commit that was `green`, up to the first one that is `red`; those whose CI was cancelled in between are among them. With one suspect, or when the log shows which one it is, that is the merge. With more, the next worker task is to find it (**Find the merge at fault** in `worker.md`).
   - Revert that merge, or all the suspects in one PR when it could not be told apart; the branch then carries the number of the newest one, and each of them is reverted by it. Look for a PR from the branch `burndown/revert-<PR number>` in any state first (`gh pr list --head <branch> --state all`), because an earlier session may have made it. If there is none, that revert is the next worker task. It goes through the same gate as every PR.
   - Once the revert's own merge commit is `green`, set each reverted entry to `reverted`, and the entries whose `red` it explains to `green`. Then, for each reverted merge, reopen the issue, comment with the failure, and queue the issue again; after its second revert, ask on the issue instead (**Ask** in `worker.md`).
   - If the revert itself waits for a person or turns the branch red, stop the run and lead the report with it.
3. **Open PRs.** Leave out those that are taken. Act on the `gate` of each other one:
   - `ready`: **Merge**. In `normal` mode at most one per pass. In `fast` mode all of them, one after the other, each with every step of **Merge**, because a merge changes what the next one is judged against.
   - `fix`: a worker task. While an entry in `Merged` is `red`, leave a PR whose only entry in `fix` is `checks_failing` alone when the same checks fail on the default branch.
   - `wait`: leave it. It **waits for a person** when `wait` holds `draft` (but not for a draft of our own that is `unreviewed` and says `Reviews pending`), `approval_required`, or `changes_requested`, when `no_checks` or `blocked_by_branch_rule` has lasted 15 minutes, or when anything else but `unreviewed` has lasted two hours.
   - `closed`: unless this run closed it, somebody decided against it. Move the issue to `Skipped`, and comment on it that a reply there takes it up again, ending with `<!-- burndown-closed -->`, so that no later run repeats the change.
   - `not_ours`: take it off the list and never touch it.

   When `foreign_commits` is not empty, or the head SHA differs from the recorded one, somebody else pushed: the PR waits for a person, whatever its gate says. For a PR of an earlier session without a recorded SHA, record the current one if `foreign_commits` is empty. `unreviewed` in `wait` means that no review is recorded for the present head, which includes a PR whose body has neither a `burndown-reviewed` marker nor `Reviews pending`. It is a task for step 5, not a reason to wait for a person.
4. **New issues.** When the scope is every open issue, the run is not draining, and a worktree is free, run `burndown.py queue --repo <owner>/<repo> --added-since <start time>`. Put `ready` ones that are in none of the lists in the queue, in the order that step 6 of **Start** in `SKILL.md` gives. It leaves out the issues that this run filed itself: they wait for the next run, so that a run which keeps finding defects still ends.
5. **Workers.** Each worker has a worktree of its own, so as many run at a time as the run file says. Stop a worker that has run for four hours with `TaskStop`, and treat it as `failed`. Give up on a review after one hour, as **Reviewing in the session** says. While a review runs in the session, start and continue no worker, because that needs the session's directory; those that are running go on. Otherwise start tasks until no worktree is free or nothing applies, each time the first one that applies and is not taken:
   - finding the merge at fault, or a revert;
   - an open PR that does not wait for a person and has the gate `fix`, has open findings of a review in the session, or is `ready` but needs a rebase (**Merge**, step 2). Continue the worker that made it with `SendMessage`, or start a new one. A round that only rebased, or only acknowledged comments without a valid finding, does not count. After three other rounds, give up on the PR: close it, keep its branch, and ask on the issue with what was tried. After ten rounds of any kind, it waits for a person;
   - an open PR that is `unreviewed` and waits for a person for no other reason than `approval_required`: **Reviewing in the session**;
   - unless the run is draining, the next issue in the queue, if the open PRs, those that wait for a person included, and the issues being worked on are together fewer than the **limit**, which is twice the number of workers and at least three. None of its `paths` may be a source file that one of those PRs changes or that is in the `paths` of an issue being worked on, and it must not build on such an issue or look like the same fault. If the first issue collides, take the next one that does not. Run `burndown.py queue` for that issue again first, and pass over it unless it is still `ready` or `answered`.
6. **Next wake-up.** If the run is over, go to **End**. Otherwise call `ScheduleWakeup` with the same loop prompt, and the first delay that applies:
   - 60 seconds when a PR that could be merged now has nothing but `mergeable_unknown` in `wait`, which is usual right after another merge.
   - while a worker or a review in the session is running and no open PR could be merged once checks finish or settle: 900 seconds when an entry in `Merged` is not `green` or `reverted` yet, because a failed job may have to be rerun, and 1800 seconds otherwise. The end of a worker wakes the session by itself.
   - `settles_in` plus 30 seconds, when checks that the next step needs have finished and are only settling. With several, use the longest one that the same step needs.
   - 270 seconds while such a check is pending.
   - 1800 seconds otherwise.

## Starting a worker

Take a free worktree, and create it as step 4 of **Start** in `SKILL.md` says if it is missing. If the task has a branch that is checked out in another free worktree (`git worktree list`), use that one, or detach it there first with `git -C <that worktree> switch --detach`: Git refuses to check out a branch twice.

Run `cd <worktree>` as a command of its own, and check with `pwd` that it holds, before each `Agent` call and also before each `SendMessage` that continues a worker. A worker runs in the directory that this session is in at that moment and stays there when the session moves on; one that is continued runs where the session is then, not where it ran before. The review skills read the diff from there: `security-review` takes no range, so that a worker started elsewhere reviews an empty diff or another worker's change. So start workers one by one, never two in the same message. Record each in `Workers` before the next one, and tell a continued worker which worktree it has now.

Use the Agent tool with `general-purpose`, in the background, without a `model`, so that it runs on the session's model. One fresh agent per issue keeps the issues out of each other's context. The `description`, which the user sees while the worker runs, is `fix-issues: ` and the task with its number: `issue #<N>`, `PR #<N>`, `revert PR #<N>`, with every number when one PR reverts several (`revert PR #<N>, #<M>`), or `find the merge at fault`, which has none. The prompt gives: the absolute path of `worker.md` to read first, the repository, the default branch, the worktree, the run file and the `Owner` token, whether the run is gated, and the task (fix issue N, address the blockers of PR N, find the merge at fault with the suspects and the failed checks, or revert PR N, or several, with their merge commits and merge method). For a PR, tell it to run `burndown.py pr` itself instead of pasting findings; only the findings of a review in the session, which are not on GitHub, go into the prompt.

When it finishes, take it out of `Workers`, and check its result before recording it:

- **pr:** the PR exists, and the result has the reproduction failing before the change and passing after it, and says what became of each review. A review that saw no changed files did not run, and neither did one that the worker replaced by reading the diff itself. If something is missing, send the worker back. If a review other than `second-opinion`, which holds up nothing, could not run or did not see the final code, the body says `Reviews pending` and has no `burndown-reviewed` marker for the head: step 5 of **Pass** takes it up.
- **skipped:** the question and the label are on the issue.
- **not_a_bug**, **fixed_already**: record it.
- **waiting:** the PR waits for a person.
- **found:** the merge at fault, or none that could be told apart. The revert is the next task.
- **superseded:** another session owns the run. Stop as under **Owner**.
- **failed:** the worker could not work at all (no disk space, no tool, no network). Put the issue back at the end of the queue, or in `Skipped` when it failed before, and add one to `Failures in a row`. Any other result sets it to zero.

Whatever the result, record the issues that the worker opened in `Filed`.

## Reviewing in the session

This is for a PR of this run that is `unreviewed`. Step 5 of **Pass** starts it.

1. Take a free worktree and go there as **Starting a worker** says, and record the review in `Workers`. The session stays in that worktree until the review ends.
2. Clear the worktree as in step 2 of **Issue** in `worker.md`, and if the local branch has commits that `origin` does not have, keep them on a `burndown/leftover-<name of the worktree>-<UTC time>` branch. Run `git fetch origin` and `git switch -C <branch> origin/<branch>`, because a local branch can be older than the PR, and check that `git rev-parse HEAD` is the recorded head SHA.
3. Run the `harness:review-code` skill with args `origin/<default branch> branch=<branch> worktree=<worktree> only=<names>`, where the names are those in `Reviews pending`. Without that line, leave out `only=`.
4. When all have returned, compare `Owner` again, and check that `git rev-parse HEAD` in the worktree and the head on GitHub are still the SHA you reviewed. If one is not, the reviews do not count. A review that saw no changed files did not run.
5. Record the findings about the change that hold or are **unclear** under the PR in `Open PRs`; a worker gets them in its prompt and settles the unclear ones. This counts as a round under step 5 of **Pass**, with its limits, and the findings are deleted when the worker has pushed. Without findings, remove `Reviews pending` from the body, end it with `<!-- burndown-reviewed <full head SHA> -->`, set the status when the run is gated (**Gated**), and mark the PR ready if it is a draft.

However this ends, take the review out of `Workers`. If a review other than `second-opinion` cannot run or has not returned after an hour, record in `Open PRs` that the PR waits for a person because of it. That is not a failure of the issue: it does not go back to the queue, and `Failures in a row` stays as it is.

## Merge

1. Run `burndown.py pr` again right before merging, because findings and checks can change without a new commit. It must still say `ready`, with the recorded head SHA, and the PR's issue must be in scope.
2. If `base_overlap` is null or lists source files, do not merge: the default branch changed the same files after CI ran, and the PR needs a rebase first. Documentation and changelog files do not count.
3. When `Gated` is `no`: `gh pr merge <number> --repo <owner>/<repo> --squash --match-head-commit <headRefOid>`, or `--merge` when that is the method in the run file. When it is `yes`: `python3 <auto_merge.py> reserve --repo <owner>/<repo> <number> --sha <headRefOid> --method squash`, or `merge`; GitHub does the merge.
4. When `reserve` says `reserved` false, nothing was merged: record in `Open PRs` that the PR waits for a person, with its `why`, keep its branch, and leave out the rest of these steps. Later passes do not merge it, whatever its gate says. Step 1 of **Pass** still records it when somebody merged it, and when `auto_merge.py state` says `reserved`, somebody reserved it again and it no longer waits for a person. Otherwise read the state with `gh pr view`. When the PR is merged, record it in `Merged` with its merge commit as `pending`. If a reserved PR is still open, record that in `Open PRs`, reserve no other one, and go on with step 6 of **Pass** and a delay of 60 seconds: step 1 of the next pass records the merge, and steps 5 and 6 here follow then.
5. If a worktree of the run has the branch checked out, detach it there (`git -C <worktree> switch --detach`). Delete the branch, on `origin` if it still exists and locally with `git branch -D`.
6. If the PR was partial, run `burndown.py queue` for its issue. When it says `ready`, the questions about the rest were never posted: queue the issue again.

## End

The run is over in one of these cases:

- **Nothing can go on:** no worker is running, no open PR is left that does not wait for a person, every entry in `Merged` is `green` or `reverted`, and no issue in the queue can be started. Before you accept this, run `burndown.py queue` for the scope once more, and go on if it shows an `answered` or `ready` issue that can be started and that this run has not handled since. Do not count issues with `filed_by_burndown` that were created after the start time. When the scope is numbers or a query, do not count any issue created after it.
- **Drained:** the run is draining, no worker is running, no open PR is left that does not wait for a person or, when merges are denied, for its merge, and every entry in `Merged` is `green` or `reverted`. The issues still in the queue are not started.
- **Merges are denied**, no worker is running, and the limit in step 5 of **Pass** is reached.
- **Three failures in a row**, or one of the stops in step 2 of **Pass**. Stop all running workers first. These end the run even when issues could be started.

Run `burndown.py commit` once more for each merge of this run and for the newest commit of the default branch, and note their `scheduled_failures` and `scheduled_pending`. Then call `ScheduleWakeup` with `stop: true`, set `State` to `stopped` with the case above that ended the run, go back to the main checkout with `cd`, remove each worktree of the run that is clean with `git worktree remove`, one named only `burndown` from an earlier version included, report, and go on with **Answers**.

## Report

Lead with a default branch that is still red, if it is, and then the counts: merged, waiting for answers, left open, not started. Then:

1. **Merged changes in critical areas**, to look at before the next release: PR, what changed, and what to check. These are changes to authentication, authorization, secrets, money, personal data, or code that can lose or delete data.
2. **Questions**, grouped by issue with the link, those on issues in `Filed` included: each question, its options, and the recommendation, short enough to answer from the report. Say that the user can answer here, or on the issue and run `/harness:fix-issues` again.
3. PRs left open and what each waits for, reverted PRs, issues left out or not started and why, issues this run filed, which the next run takes up (those with a question once it is answered), scheduled workflows that failed or had not finished, with the note that this run did not judge whether a merge caused a failure, and possible vulnerabilities that were not filed.
4. The other merged PRs, one line each.

## Answers

The run has ended, so asking holds nothing up. Do not ask after `status` or `off`; but when the user answers a question in the chat, at any time, follow steps 2 and 3, and step 4 when no run is going on.

1. When the report has questions, ask them with `AskUserQuestion` right after the report, all questions of one issue in the same call. Each question must be understood without the report: the issue, what happens today, and for each option what it means for users of the software, with the recommended one first. Keep the letters of the issue comment in the options. When an issue has more questions, or a question more options, than the tool takes, or the tool is not available, leave that issue to the report. When the user dismisses the questions, ask no more, but go on with the answers you already have.
2. Post the answers to an issue as soon as all its open questions are answered, before you ask about the next one, in English, from a file with `gh issue comment <number> --body-file <file>`: the number, the letter, and what the option says, and whatever the user added. Write only what the user decided, no reasons of your own. It is the user's answer, so it carries **no** `<!-- burndown` marker; with one, no run would take it up. Before you post, read the issue's comments again: if a trusted person has answered there since, do not post, and tell the user what is there and what they said here. While only some questions of an issue are answered, post nothing, because a run would take the rest as answered too: say that nothing is saved yet, and ask for the open ones. If posting fails, say so and give the text.
3. Remove the `burndown:needs-answer` label from that issue, and check with `burndown.py queue --repo <owner>/<repo> <number>...` that it is `answered`. `our_pr` or `in_progress` is no failure: the answer is taken up once the PR or branch that `our_prs` or `claimed_by` names is merged or closed, so tell the user that. Give the user the links.
4. A new run would have the scope in the run file, plus the numbers of the answered issues and of those in `Filed` that need no answer, where that scope does not hold them, so that open PRs and issues not started stay in it. Name the command that starts it, with `fast` and `workers=<n>` where this run had them. When `State` says that the run ended because nothing could go on or it was drained, and fewer PRs of ours are open than the limit in step 5 of **Pass**, also ask with `AskUserQuestion` whether to start it now, and say which issues it would take up. Otherwise say what has to be solved, merged, or closed first. A yes starts it as **Start** in `SKILL.md` says, with that scope, `fast`, and `workers=<n>` as the arguments.
