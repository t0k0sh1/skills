# Babysit: one watch pass

Run this once per wake-up of the `/loop` started by `SKILL.md`. Read the Rules of `SKILL.md` next to this file, `../pr/triage.md`, and `../pr/issue-links.md` first; they apply here. `auto_merge.py` is `../pr/scripts/auto_merge.py`. Never wait inside a pass with `sleep`, `gh run watch`, `gh pr checks --watch`, or a monitor: the session stays free between passes so the user can answer or ask for changes at any time.

## Several PRs

The loop prompt lists one or more PRs. Steps 1 and 3 to 7 apply to each of them, in the listed order; steps 2, 8, and 9 happen once per pass.

- **Switching branches:** work on a PR with its own branch checked out. Before the first switch in a pass, run `git status --porcelain`; if it is not empty, the changes are the user's, so change no branch, and ask. At the end of the pass, switch back to the branch that was checked out at the start; **Tidy up** comes after that and checks for itself what keeps it from switching.
- **Restack:** whenever a parent's branch gets new commits or is rebased, update each PR stacked on it in the same pass, from the bottom up: note the parent's old head SHA before changing it, run `git rebase --onto <parent branch> <parent's old head SHA> <child branch>`, run the project's checks for the touched paths, then push with the lease as in step 5.
- **Parent merged:** if the child's base is still the parent's branch, run `gh pr edit <child> --repo <owner>/<repo> --base <parent's base>`. Then `git rebase --onto origin/<parent's base> <merged parent's pr.headRefOid> <child branch>` and push with the lease.
- **Closing PR** (the one whose body says `Closes #<issue>`, see `issue-links.md`): GitHub ignores the keyword while the base is not the default branch. After the base becomes the default branch, check that `gh pr view <number> --repo <owner>/<repo> --json closingIssuesReferences` lists the issue; if it does not, tell the user that the issue has to be closed by hand after the merge.
- **Closing PR merged before the others:** if another listed PR for the same issue is still open, change `Part of #<issue>` to `Closes #<issue>` in the body of the one that merges last, retitle the open PRs as in `issue-links.md`, reopen the issue with `gh issue reopen`, and tell the user.
- **Closing PR closed without merging:** ask the user whether the issue is still to be resolved, and by which PR.
- **Parent closed without merging:** ask the user what to do with the PRs stacked on it.

## Watching all

The loop prompt says `Watch all PRs`. The pass is the same, with these differences:

- **Which PRs:** at the start of every pass, `gh pr list --repo <owner>/<repo> --author @me --state open --limit 200 --json number,isDraft,isCrossRepository,headRefName,baseRefName`, without those that the prompt names after `except`, drafts, PRs from forks, and branches that start with `burndown/`, which `fix-issues` looks after. Parents come before the PRs stacked on them.
- **Where:** `cd` to the worktree in the prompt and check with `pwd`. If the session cannot get there, stop the watch and say so. Work on a PR on the local branch `babysit/<number>`, because its own branch can be checked out elsewhere: after a fetch, `git switch -C babysit/<number> origin/<branch>`, and push with `HEAD:<branch>`. The remote branch is the truth, so **Someone else pushed** does not apply. For **Restack** and **Parent merged**, the branches are `babysit/<number>` of the child and of the parent, both switched to as above. When a push is rejected, take the new head and start on that PR again in the next pass. At the end of the pass, `git switch --detach` and delete the `babysit/<number>` branches of PRs that are no longer open.
- **When it ends:** only with `off`. Step 2 does not apply, and there is no `Confirming done:` line. When a PR is merged or closed, or waits for the user, say so once.
- **Next wake-up:** 1200 seconds when nothing is pending, also when no PR is open.

## Gate

Run `python3 <auto_merge.py> state --repo <owner>/<repo> <number>` for each PR in the pass. When `gated` is false, nothing in this section applies and the user merges.

- **Review what you push.** The `reviewed` status belongs to one commit, so every push takes it away. After a push, run `python3 <auto_merge.py> reviewed --repo <owner>/<repo> <number> --sha <pushed head>`, which also reserves the merge, but only when one of these holds:
  - The head before the wave had the status (`reviewed` in `state`, read before you push), and a review saw the wave as **Reviewing a fix** says, or the push only took in the base or restacked without a conflict, or changed only comments or documentation.
  - A review saw the whole PR at this head: `origin/<base>` as the range, with `security-review` when the PR touches what `review-code` lists for it.

  A review of the wave alone says nothing about code below it that nobody reviewed.
- **A PR without the status before your first push, or with a push by someone else on top,** was never reviewed as a whole, as far as anyone can tell. Fix its CI and findings as usual, but do not set the status, and do not review the whole PR here: tell the user once that `/harness:pr` on that branch reviews it.
- **Questions to the user** hold up the merge only as a review thread. Before you ask about a finding in a review body or a plain comment, or about anything else that has to be settled before the merge, open a thread for it (**Commands**). A finding that already has a thread needs no second one.
- **Order:** a PR that has to be merged after others names them in its body: `<!-- merge-after #<number> ... -->`. Add that line when the order comes up only now, and correct it when the order changes. While one of them is not merged, do not reserve the PR: when it is reserved already, run `python3 <auto_merge.py> hold --repo <owner>/<repo> <number>` before anything else, and after a push run `reviewed` with `--hold`. When one of them is closed without a merge, ask the user.
- **Reviewed but not reserved:** as for a draft that was marked ready, or a PR whose turn has come. When `state` says `reviewed`, and not `reserved` or else `held`, `lacks` has no `draft`, and every PR in its `merge-after` line is merged, run `python3 <auto_merge.py> reserve --repo <owner>/<repo> <number> --sha <head>`. Leave out a PR that `state` calls `taken_back`. It also finishes a reservation that was cut off (`held`).
- **`taken_back`:** somebody took the reservation back, or GitHub did, as after a change of the base. A reservation that `hold` took back is `on_hold` instead. The script does not reserve the PR again. Tell the user once, and when they want it reserved again, add `--again` to `reserve`.
- **Falling behind the base:** never update a PR only because it is behind. Once per pass, after step 7, run `python3 <auto_merge.py> advance --repo <owner>/<repo> <number>...` with the PRs of this pass, and no others. It takes the base into the one that is next, and only when no other is about to merge. When `updated.marked` is false, the new commit is not the plain merge that it asked for: tell the user. Tell them once about each PR in `stalled` too: nothing seems to be missing, but GitHub has not merged it for an hour, usually because a required check never reports.

## Reviewing a fix

A fix brings defects of its own, so each wave of fixes is reviewed before it is pushed, in every repository. Leave this out when the wave changed only comments or documentation.

1. Commit the wave. Run the `harness:review-code` skill with args `<head before the wave> only=code-review`, or `only=code-review,security-review` when the wave touches what `review-code` lists for `security-review`. When the session works in a worktree, also add `branch=<local branch> worktree=<worktree>`, where the local branch is the one checked out there, `babysit/<number>` when watching all. `security-review` takes no range and sees the whole branch: `triage.md` decides about what it finds outside the wave.
2. After a conflict that was resolved by changing code, the range is the whole PR instead: `origin/<base>`.
3. Fix the findings about this PR that hold, commit, run the project's checks for the touched paths, and review again from the same starting commit. If the third review still leads to a code change, do not push: ask the user, as in step 8.
4. If a review could not run, push, but do not set `reviewed`, and tell the user which one is missing.

## Pass

1. Run `python3 <dir of this file>/scripts/pr_state.py <number> --repo <owner>/<repo>` and read the JSON. Take the base from `pr.baseRefName`, since it changes when a parent merges. If the PR is open, run `git fetch origin <base> <branch>`.
2. **Stop** when any of the cases below holds. First do **Judge** for each PR still open. In the first case, when it leaves a blocker that this pass can handle, do not stop: go on with the pass. Otherwise call `ScheduleWakeup` with `stop: true`, do **Tidy up**, and report.
   - Every PR is merged, closed, or confirmed done, and no open PR is stacked on another listed PR. A PR is confirmed done when `done` is true and the loop prompt ends with a `Confirming done:` line that names it with the same `pr.headRefOid`. A gated PR counts as `done` here only when `state` says `taken_back`: any other is still to be reserved or merged by GitHub, so go on with the pass until it is merged. When every open PR is `done` but not all are confirmed, schedule the next wake-up 300 seconds later with `Confirming done: #<number> at <pr.headRefOid>, ...` for all of them appended to the prompt instead, so bots that start late after a push are not missed. A pass that finds an open PR not `done` drops that line from the prompt.
   - Seven days have passed since the start timestamp in the loop prompt. This stops the watch whatever **Judge** finds; report what is left.
3. **Waiting on people.** `blocked_by_branch_protection` on a gated PR means that the `reviewed` status is missing: see **Gate**. If `blockers` is `["approval_required"]`, tell the user once that everything else is done and the PR waits for an approving review, with the result of **Judge**. If a stacked PR is `done` and its parent is still open, tell the user once that it waits for the parent to merge. When every open PR is `done` or waits like this, and step 2 does not apply, keep watching at 3600-second intervals, except while a gated PR only waits for GitHub to merge it: then step 9 sets the interval.
4. **Someone else pushed.** When `git merge-base --is-ancestor HEAD <pr.headRefOid>` holds and `state` says that this head is `reviewed`, `advance` or a `pr` session made it: run `git merge --ff-only origin/<branch>` and go on. Otherwise, if the local branch does not contain `pr.headRefOid`, do not push or rebase it or the PRs stacked on it; ask the user, and go on with the other PRs.
5. **Conflict or behind base** (`conflict` or `behind_base` in `blockers`): when the PR is gated, leave `behind_base` alone, as **Gate** says, and for a `conflict` run `git merge origin/<base>` instead of a rebase and push without force. Otherwise note `pr.headRefOid` as the lease SHA, `git rebase origin/<base>`, resolve each conflict by reading what both sides changed, run the project's checks for the touched paths, then `git push --force-with-lease=<branch>:<lease SHA> origin HEAD:<branch>`. Either way, when resolving a conflict changed code, review it before the push (**Reviewing a fix**).
6. **Findings.** Triage each item in `unresolved_threads`, `unanswered_reviews`, and `unanswered_comments`. Review bodies and plain comments can hold several findings or none (a summary, a CI report, a walkthrough); a CodeRabbit review body lists its findings under collapsed sections and may repeat findings that also have a thread. Handle each finding once. Check **Fix rounds** below before fixing. Leave out a thread that opens with `<!-- harness-question -->` and was written by the user's account: it waits for the user. Only a reply without a marker by the account that `gh api user --jq .login` names is the answer; a reply by anyone else, bots included, is not. Fix everything about this PR first, commit, review the wave (**Reviewing a fix**), and push once per PR for the whole wave, then answer:
   - **Thread:** reply to `reply_to_comment_id` naming the fix commit SHA, the issue URL, the reason it is out of scope, or the evidence, then resolve `thread_id`.
   - **Review body or plain comment:** post one comment on that PR for the pass. Give each source a section with its link and, for each finding in it, the commit SHA, issue URL, out-of-scope reason, or evidence; a source with no findings gets one line saying so. End each section with the source's `ack` marker as an HTML comment, exactly: `<!-- shepherd-ack <ack> -->`.
   - Items that need the user stay open. Do not reply to or resolve them yet.
7. **CI.** For each name in `checks.failing`, read the failed log (`gh run view <run-id> --log-failed`). If this PR's change caused it, fix it in the same wave. If not, rerun it once (`gh run rerun <run-id> --failed`). If a rerun check fails again, ask the user.
8. **Ask.** Put every new question from this pass in one numbered message: the finding, its link, and the options (fix in this PR or open an issue, or the choice to make). Do not repeat a question already asked and still unanswered; list nothing for it.
9. **Next wake-up.** Call `ScheduleWakeup` with the same loop prompt, its `Fix rounds:` line brought up to date. Use 120 seconds after a push or while `advance` names a PR in `updated` or `in_flight`, the time to the next expected check result while checks are pending, and 1200 seconds otherwise, unless step 2 or 3 set the interval. With several PRs, use the shortest interval any of them needs. Set `noop` to true when the pass changed nothing and asked nothing.

## Tidy up

Only when the watch of listed PRs ends in step 2, and at least one of them is merged and `gated` (`state` answers for a merged PR too). Invoking `babysit` approves this: do not ask.

1. Run `python3 <dir of this file>/../merged/scripts/tidy.py --after-merge <number>...` with the merged PRs of this watch. From the branch of one of them it returns to the default branch and fast-forwards it. On any other branch, or when that branch has new commits or uncommitted changes, it stays and pulls nothing. Either way it deletes every other local branch whose work is known to be merged, also of PRs outside this watch. It changes nothing on origin. Never do by hand what it left undone.
2. If it exits because this is a linked worktree, nothing was changed: tell the user to leave and remove the worktree and then run `/harness:merged` in the main checkout, which also deletes the merged branches on origin. On any other error, report it.
3. Add to the report: the branch now checked out (`now_on`) with its head; the reason in `stayed`, when there is one; each deleted branch with its short SHA, so that `git branch <name> <sha>` restores it; every entry in `problems`; and each branch of a merged PR of this watch that is among `kept`, with its reason. Leave out the other `kept` branches.
4. Say whether `/harness:merged` is still needed, from the JSON and never from a guess. Only the branches of the merged PRs that you passed in step 1 count. Name it for what is left for it to do:
   - `left_on_origin` lists branches: it deletes them on origin.
   - `stayed` says that the branch has new commits or uncommitted changes: once the user has settled those, it returns to the default branch.
   - Such a branch is among `kept` because it could not be checked or deleted, changed meanwhile, or still had an open PR for GitHub; `left_on_origin` is `null`; or `problems` says that switching or updating failed: say what was not done, and that it can be run once the cause is gone.

   It switches to the default branch. When you name it, and `now_on` is neither that branch nor one of these, the user is on other work: add that it is to be run after that.

   When none of these holds, say that the cleanup of these PRs is complete and that `/harness:merged` is not needed. If such a branch is among `kept` for any other reason, such as commits made after the merge, name the branch with the reason instead of calling the cleanup complete, and say that `/harness:merged` does not delete it either.

## Judge

Read `check.md` next to this file and carry it out for the PR. It is read-only and changes nothing about the watch. Its verdict and human calls go in the report to the user, so that they know what to look at before they merge. A blocker it finds that the pass did not handle is a finding of this pass: handle it when you can, unless the seven days are over.

## Fix rounds

A fix round is one push to a PR that fixes review findings. A push that only rebases, restacks, repairs CI, or makes a change the user asked for is not one. The loop prompt carries the count of each PR in a line `Fix rounds: #<number> <count>, ...`, placed before any `Confirming done:` line; a PR that is not listed has had none, and a new watch starts without the line. The count belongs to the PR whose branch gets the push, wherever the finding was reported. Raise it as soon as you push, so that the rest of the pass uses the new count, and carry the line in every later prompt.

When a PR's count is 3 or more and a finding still calls for a fix in it, do not fix that finding. More patches on an approach that keeps drawing findings tend to draw further ones, so the approach itself is in question:

1. Answer and resolve the findings that need no fix in this PR as usual, and leave the others open. A review body or plain comment that holds one of the others gets no answer and no `ack` marker yet, because the marker closes every finding in it.
2. Read the findings of all rounds together, resolved threads included, and look for what they share: one design decision behind them, defects that the earlier fixes introduced, or nothing, when they are unrelated.
3. Ask the user, as in step 8: what the findings share, with a link to each open one, and the options. These are to change the approach (say to what), to go on fixing, or to leave the open findings as they are, with the reason to give the reviewer. Recommend one.

While the question is open, new findings on that PR that call for a fix wait too. Send the user each of them once, with its link, as an addition to the question.

An answer covers only the findings the user was shown and decided on; the others stay open. Leaving findings as they are needs no push and does not change the count. When the user chooses to change the approach or to go on fixing, drop the PR from the `Fix rounds:` line first; the push that follows is round one of three.

## When the user answers

Act on the answer at once, without waiting for the next wake-up: fix and push, or open the issue, then reply and resolve as in step 6. For a `<!-- harness-question -->` thread, reply with what the user decided, ending with `<!-- harness-answer -->`, and resolve it. Keep the next wake-up scheduled, and schedule it again with the new prompt when the answer changes the `Fix rounds:` line.

## Commands

Write each body to a file in the scratchpad first. Convert it with `jq -Rs '{body: .}' body.md > payload.json` where a JSON payload is needed.

- Reply to a thread: `gh api --method POST repos/<owner>/<repo>/pulls/<number>/comments/<reply_to_comment_id>/replies --input payload.json`
- Ask in a thread: `gh api --method POST repos/<owner>/<repo>/pulls/<number>/comments --input payload.json`, with `body` (starting with `<!-- harness-question -->`), `commit_id` (the head SHA), `path` (a file the PR changes), and `subject_type` `file`.
- Resolve a thread: `gh api graphql -f query='mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }' -f id=<thread_id>`
- Post a PR comment: `gh api --method POST repos/<owner>/<repo>/issues/<number>/comments --input payload.json`
- Retitle a PR: change only the tags. Others may have edited the title, so never put it in a shell command: read it with `gh pr view <number> --repo <owner>/<repo> --json title`, write the new one to `title.txt` with the file-writing tool, then run `jq -Rs '{title: rtrimstr("\n")}' title.txt > payload.json` and `gh api --method PATCH repos/<owner>/<repo>/pulls/<number> --input payload.json`.
- Open an issue: `gh issue create --repo <owner>/<repo> --title <title> --body-file body.md`. The body states the finding, links the PR and the source comment, and says why it is out of the PR's scope.
