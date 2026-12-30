# Babysit: one watch pass

Run this once per wake-up of the `/loop` started by `SKILL.md`. Read the Rules, Issue links, and Triage sections of `SKILL.md` next to this file first; they apply here. Never wait inside a pass with `sleep`, `gh run watch`, `gh pr checks --watch`, or a monitor: the session stays free between passes so the user can answer or ask for changes at any time.

## Several PRs

The loop prompt lists one or more PRs. Steps 1 and 3 to 7 apply to each of them, in the listed order; steps 2, 8, and 9 happen once per pass.

- **Switching branches:** work on a PR with its own branch checked out. Before the first switch in a pass, run `git status --porcelain`; if it is not empty, the changes are the user's, so change no branch, and ask. At the end of the pass, switch back to the branch that was checked out at the start.
- **Restack:** whenever a parent's branch gets new commits or is rebased, update each PR stacked on it in the same pass, from the bottom up: note the parent's old head SHA before changing it, run `git rebase --onto <parent branch> <parent's old head SHA> <child branch>`, run the project's checks for the touched paths, then push with the lease as in step 5.
- **Parent merged:** if the child's base is still the parent's branch, run `gh pr edit <child> --repo <owner>/<repo> --base <parent's base>`. Then `git rebase --onto origin/<parent's base> <merged parent's pr.headRefOid> <child branch>` and push with the lease.
- **Closing PR** (the one whose body says `Closes #<issue>`, see **Issue links** in `SKILL.md`): GitHub ignores the keyword while the base is not the default branch. After the base becomes the default branch, check that `gh pr view <number> --repo <owner>/<repo> --json closingIssuesReferences` lists the issue; if it does not, tell the user that the issue has to be closed by hand after the merge.
- **Closing PR merged before the others:** if another listed PR for the same issue is still open, change `Part of #<issue>` to `Closes #<issue>` in the body of the one that merges last, retitle the open PRs as in **Issue links**, reopen the issue with `gh issue reopen`, and tell the user.
- **Closing PR closed without merging:** ask the user whether the issue is still to be resolved, and by which PR.
- **Parent closed without merging:** ask the user what to do with the PRs stacked on it.

## Pass

1. Run `python3 <dir of this file>/scripts/pr_state.py <number> --repo <owner>/<repo>` and read the JSON. Take the base from `pr.baseRefName`, since it changes when a parent merges. If the PR is open, run `git fetch origin <base> <branch>`.
2. **Stop** when any of the cases below holds. First do **Judge** for each PR still open. In the first case, when it leaves a blocker that this pass can handle, do not stop: go on with the pass. Otherwise call `ScheduleWakeup` with `stop: true` and report.
   - Every PR is merged, closed, or confirmed done, and no open PR is stacked on another listed PR. A PR is confirmed done when `done` is true and the loop prompt ends with a `Confirming done:` line that names it with the same `pr.headRefOid`. When every open PR is `done` but not all are confirmed, schedule the next wake-up 300 seconds later with `Confirming done: #<number> at <pr.headRefOid>, ...` for all of them appended to the prompt instead, so bots that start late after a push are not missed. A pass that finds an open PR not `done` drops that line from the prompt.
   - Seven days have passed since the start timestamp in the loop prompt. This stops the watch whatever **Judge** finds; report what is left.
3. **Waiting on people.** If `blockers` is `["approval_required"]`, tell the user once that everything else is done and the PR waits for an approving review, with the result of **Judge**. If a stacked PR is `done` and its parent is still open, tell the user once that it waits for the parent to merge. When every open PR is `done` or waits like this, and step 2 does not apply, keep watching at 3600-second intervals.
4. **Someone else pushed.** If the local branch does not contain `pr.headRefOid`, do not push or rebase it or the PRs stacked on it; ask the user, and go on with the other PRs.
5. **Conflict or behind base** (`conflict` or `behind_base` in `blockers`): note `pr.headRefOid` as the lease SHA, `git rebase origin/<base>`, resolve each conflict by reading what both sides changed, run the project's checks for the touched paths, then `git push --force-with-lease=<branch>:<lease SHA> origin HEAD:<branch>`.
6. **Findings.** Triage each item in `unresolved_threads`, `unanswered_reviews`, and `unanswered_comments`. Review bodies and plain comments can hold several findings or none (a summary, a CI report, a walkthrough); a CodeRabbit review body lists its findings under collapsed sections and may repeat findings that also have a thread. Handle each finding once. Check **Fix rounds** below before fixing. Fix everything about this PR first, commit, and push once per PR for the whole wave, then answer:
   - **Thread:** reply to `reply_to_comment_id` naming the fix commit SHA, the issue URL, the reason it is out of scope, or the evidence, then resolve `thread_id`.
   - **Review body or plain comment:** post one comment on that PR for the pass. Give each source a section with its link and, for each finding in it, the commit SHA, issue URL, out-of-scope reason, or evidence; a source with no findings gets one line saying so. End each section with the source's `ack` marker as an HTML comment, exactly: `<!-- shepherd-ack <ack> -->`.
   - Items that need the user stay open. Do not reply to or resolve them yet.
7. **CI.** For each name in `checks.failing`, read the failed log (`gh run view <run-id> --log-failed`). If this PR's change caused it, fix it in the same wave. If not, rerun it once (`gh run rerun <run-id> --failed`). If a rerun check fails again, ask the user.
8. **Ask.** Put every new question from this pass in one numbered message: the finding, its link, and the options (fix in this PR or open an issue, or the choice to make). Do not repeat a question already asked and still unanswered; list nothing for it.
9. **Next wake-up.** Call `ScheduleWakeup` with the same loop prompt, its `Fix rounds:` line brought up to date. Use 120 seconds after a push, the time to the next expected check result while checks are pending, and 1200 seconds otherwise, unless step 2 or 3 set the interval. With several PRs, use the shortest interval any of them needs. Set `noop` to true when the pass changed nothing and asked nothing.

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

Act on the answer at once, without waiting for the next wake-up: fix and push, or open the issue, then reply and resolve as in step 6. Keep the next wake-up scheduled, and schedule it again with the new prompt when the answer changes the `Fix rounds:` line.

## Commands

Write each body to a file in the scratchpad first. Convert it with `jq -Rs '{body: .}' body.md > payload.json` where a JSON payload is needed.

- Reply to a thread: `gh api --method POST repos/<owner>/<repo>/pulls/<number>/comments/<reply_to_comment_id>/replies --input payload.json`
- Resolve a thread: `gh api graphql -f query='mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }' -f id=<thread_id>`
- Post a PR comment: `gh api --method POST repos/<owner>/<repo>/issues/<number>/comments --input payload.json`
- Retitle a PR: change only the tags. Others may have edited the title, so never put it in a shell command: read it with `gh pr view <number> --repo <owner>/<repo> --json title`, write the new one to `title.txt` with the file-writing tool, then run `jq -Rs '{title: rtrimstr("\n")}' title.txt > payload.json` and `gh api --method PATCH repos/<owner>/<repo>/pulls/<number> --input payload.json`.
- Open an issue: `gh issue create --repo <owner>/<repo> --title <title> --body-file body.md`. The body states the finding, links the PR and the source comment, and says why it is out of the PR's scope.
