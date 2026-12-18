# Shepherd: one watch pass

Run this once per wake-up of the `/loop` started by `SKILL.md`. Read the Rules and Triage sections of `SKILL.md` next to this file first; they apply here. Never wait inside a pass with `sleep`, `gh run watch`, `gh pr checks --watch`, or a monitor: the session stays free between passes so the user can answer or ask for changes at any time.

## Pass

1. Run `python3 <dir of this file>/scripts/pr_state.py <number> --repo <owner>/<repo>` and read the JSON. Run `git fetch origin <base> <branch>`.
2. **Stop** (call `ScheduleWakeup` with `stop: true`, then report) when any of these holds:
   - `done` is true, and the loop prompt ends with `Confirming done at <sha>.` for the same `pr.headRefOid`. On a `done` without that line, schedule the next wake-up 300 seconds later with `Confirming done at <pr.headRefOid>.` appended to the prompt instead, so bots that start late after a push are not missed. A pass that does not find `done` drops that line from the prompt.
   - The PR is merged or closed.
   - Seven days have passed since the start timestamp in the loop prompt.
3. **Approval only.** If `blockers` is `["approval_required"]`, tell the user once that everything else is done and the PR waits for an approving review, then keep watching at 3600-second intervals.
4. **Someone else pushed.** If the local branch does not contain `pr.headRefOid`, do not push or rebase; ask the user, and schedule the next wake-up.
5. **Conflict or behind base** (`conflict` or `behind_base` in `blockers`): note `pr.headRefOid` as the lease SHA, `git rebase origin/<base>`, resolve each conflict by reading what both sides changed, run the project's checks for the touched paths, then `git push --force-with-lease=<branch>:<lease SHA> origin HEAD:<branch>`.
6. **Findings.** Triage each item in `unresolved_threads`, `unanswered_reviews`, and `unanswered_comments`. Review bodies and plain comments can hold several findings or none (a summary, a CI report, a walkthrough); a CodeRabbit review body lists its findings under collapsed sections and may repeat findings that also have a thread. Handle each finding once. Fix everything about this PR first, commit, and push once for the whole wave, then answer:
   - **Thread:** reply to `reply_to_comment_id` naming the fix commit SHA, the issue URL, or the evidence, then resolve `thread_id`.
   - **Review body or plain comment:** post one PR comment for the pass. Give each source a section with its link and, for each finding in it, the commit SHA, issue URL, or evidence; a source with no findings gets one line saying so. End each section with the source's `ack` marker as an HTML comment, exactly: `<!-- shepherd-ack <ack> -->`.
   - Items that need the user stay open. Do not reply to or resolve them yet.
7. **CI.** For each name in `checks.failing`, read the failed log (`gh run view <run-id> --log-failed`). If this PR's change caused it, fix it in the same wave. If not, rerun it once (`gh run rerun <run-id> --failed`). If a rerun check fails again, ask the user.
8. **Ask.** Put every new question from this pass in one numbered message: the finding, its link, and the options (fix in this PR or open an issue, or the choice to make). Do not repeat a question already asked and still unanswered; list nothing for it.
9. **Next wake-up.** Call `ScheduleWakeup` with the same loop prompt. Use 120 seconds after a push, the time to the next expected check result while checks are pending, and 1200 seconds otherwise. Set `noop` to true when the pass changed nothing and asked nothing.

## When the user answers

Act on the answer at once, without waiting for the next wake-up: fix and push, or open the issue, then reply and resolve as in step 6. Keep the next wake-up scheduled.

## Commands

Write each body to a file in the scratchpad first. Convert it with `jq -Rs '{body: .}' body.md > payload.json` where a JSON payload is needed.

- Reply to a thread: `gh api --method POST repos/<owner>/<repo>/pulls/<number>/comments/<reply_to_comment_id>/replies --input payload.json`
- Resolve a thread: `gh api graphql -f query='mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }' -f id=<thread_id>`
- Post a PR comment: `gh api --method POST repos/<owner>/<repo>/issues/<number>/comments --input payload.json`
- Open an issue: `gh issue create --repo <owner>/<repo> --title <title> --body-file body.md`. The body states the finding, links the PR and the source comment, and says why it is out of the PR's scope.
