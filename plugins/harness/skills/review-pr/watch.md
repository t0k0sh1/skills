# PR review: one watch pass

Run this once per wake-up of the `/loop` started by `SKILL.md`. Read the Rules, Review clone, and Rounds sections of `SKILL.md` next to this file first; they apply here. End the pass instead of waiting inside it, so the session stays free for the user.

## Pass

1. **Listen.** If no listener from this watch is running, start one as a background command, before reading the state so that nothing falls in between:
   `gh event listen --resource <url> --timeout 23h --event com.github.pull_request.head.changed.v1,com.github.pull_request.comment.created.v1,com.github.pull_request.review.submitted.v1,com.github.pull_request.state.changed.v1`
   Its exit wakes you for the next pass. It is a preview feature: if it fails with anything but exit code 8 (timeout), do not start it again in this watch; the scheduled wake-ups are enough.
2. **Read.** Run `python3 <dir of this file>/scripts/review.py state <url>`.
3. **Closed by someone else.** Take each thread with `closed_by_other` whose ID is not in the prompt's `Closed by others, checked` list. Update the review clone to `pr.headRefOid` (recreate it if it is gone), judge the finding as in step 5, and add the ID to that list. If the finding still holds, tell the user and leave the thread as it is: a person decided to close it.
4. **Stop** when `done` is true, the PR is merged or closed, or seven days have passed since the start timestamp: do the steps under Finish.
5. **Check** every thread whose `closed` is false and that has `new_replies`, or whose `checked_sha` differs from `pr.headRefOid` when that head is not the prompt's last checked head. (An unclosed thread whose `verdict` is already `fixed` or `withdrawn`, with no new replies and `reopened` false, only failed to resolve: repeat its `answer` with that verdict once the finding is confirmed at the current head. When `reopened` is true, someone undid the resolve: ask the user, and close it again only on their word, with `--user-approved`.) Update the review clone (recreate it if it is gone), read the thread, and judge the finding on the code, and on any document it names, at the new head, by its `Resolved when` condition and nothing else: a further wish about the same code is not a reason to keep it open. `outdated`, a commit message, and a reply saying "done" are not evidence of a fix.

   | What you find | Do |
   | --- | --- |
   | The condition is met | verdict `fixed`: name what fixed it |
   | A reply shows with evidence, checked in the code, that the finding was wrong | verdict `withdrawn`: say why |
   | A fix was tried, or a reply says it is fixed, but the condition is not met, or the fix itself causes a new wrong result | verdict `open`: name the case that still fails |
   | A reply asks a question | verdict `open`: answer it from the code |
   | A reply disagrees without evidence | verdict `open` with the evidence, once; if they still disagree, ask the user |
   | A reply defers it or declines to fix it | ask the user; post nothing |
   | A reply needs no answer ("thanks") | post nothing; note it as `seen` |
   | Nobody touched it or replied | post nothing yet; see step 6 |

   **Two follow-ups at most.** When `may_follow_up` is false, a thread that would get verdict `open` goes to the user instead: ask whether to go on, withdraw it, or talk to the author directly. After "go on", post that one comment with `--user-approved`; after "talk directly", note it as `left`.

   **Replies handled without a comment** are noted, so that no later pass or session takes them up again: `python3 <dir of this file>/scripts/review.py note <url> --thread <thread_id> --through <URL of the last comment you read> --as <kind>`. The kinds are `seen` (nothing to do), `asked` (the user has been asked; until they answer, post only `fixed` or `withdrawn` on it), and `left` (the user accepts a deferral or takes the thread over: it stays unresolved on GitHub and counts as closed here).

   Post each verdict with `python3 <dir of this file>/scripts/review.py answer <url> --thread <thread_id> --sha <checked sha> --verdict <verdict> --body-file <file>`. `fixed` and `withdrawn` also resolve the thread.
6. **Overlooked.** When the head has been the prompt's last checked head for 60 minutes or more, answer `open` once on each thread that is still untouched, has `followups` 0, and has a `checked_sha` other than that head: say that the finding still holds at that commit. The wait gives an author who pushes in several steps time to finish.
7. **Ask** the user every new question from this pass in one numbered message with links. Ask each question once, and note its thread as `asked`. The answer is acted on when it comes, without waiting for a wake-up.
8. **Next wake-up.** Call `ScheduleWakeup` with 3600 seconds and the same loop prompt, with its ending updated: `Last checked head: <sha> since <UTC timestamp>. Closed by others, checked: <thread IDs or none>.` Keep the old timestamp when the SHA is unchanged. Set `noop` to true when the pass posted nothing and asked nothing.

New problems unrelated to a posted finding are not posted: a watch pass judges the posted findings and does not review the new commits. Keep them for the final report.

## Finish

1. Call `ScheduleWakeup` with `stop: true`, and stop the listener. Check every finding that is not yet judged at the final head, so that the report can say whether it holds.
2. Report each finding's outcome with its link: fixed, withdrawn, closed by someone else (and whether it still holds), left to the user, or still open. If `can_resolve` was false for a thread, say that it is confirmed but the user's account cannot resolve it. Say that commits pushed after the review were checked only against the findings, that running the same command again reviews those commits, along with any conflict between the PR and the base changes they bring in, and nothing older, and list any new problems noticed.
3. Delete the temporary directory that holds the clone.
