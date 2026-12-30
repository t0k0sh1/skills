---
name: pr
description: Review the current work, fix what the review finds, and open a GitHub pull request with a body that shows the change, the evidence that it works, and the risk of merging it. Where the repository is set up for it, also reserve the merge, so that GitHub merges once its rules are met. Use when the user asks to create or open a PR or to write a PR body, or when another skill needs a PR body. Do not start it unasked after other work.
argument-hint: "[base] | body <base-ref> [<head-ref>]"
---

# PR

Two modes:

- **`body <base-ref> [<head-ref>]`**, or a request for a body only: do only **Body**, for `<base-ref>...<head-ref>` (`HEAD` without one, the default branch on `origin` without a base). Write it to a file in a temporary directory outside the repository and give its path, along with the path of each image it refers to. The range holds commits only: when `git status --porcelain` is not empty, say that the uncommitted changes are not in the body, and when the range is empty, say so and write no body. Commit, push, and create nothing. When another skill asked for the body, go straight on with that skill's next step.
- **Anything else:** do **Open**.

The title, the body, and commit messages are in English. The repository's own rules for branch names, commits, and PRs come first.

## Open

The user's request for a PR covers the branch, the commits, the review and its fixes, the push, the PR, and, in a repository that is set up for it, reserving the merge (step 11). It does not cover a force-push, a merge by you, or a second PR for the same branch.

`triage.md`, `issue-links.md`, `split.md`, and `scripts/auto_merge.py` are next to this file.

1. Read `issue-links.md` when the work is for an issue. If a split into several PRs was proposed or agreed in this conversation, do steps 2 and 4 to 7 once for the whole change, then `split.md`, then step 12. Of step 3, only fetch the branch and merge what HEAD lacks, when the branch already has a PR: `split.md` says what happens to that PR, and nothing is pushed to it before.
2. Take the base from the argument, or else the default branch (`gh repo view --json defaultBranchRef`). Run `git fetch origin <base>`. If the current branch is the default branch or `<base>`, or HEAD is detached, create a branch named after the change.
3. If the branch already has an open PR (`gh pr list --head <branch> --state open --json number,url,baseRefName,headRefOid`), run `git fetch origin <branch>` and merge `origin/<branch>` when it has commits that HEAD lacks, because a `babysit` session may have pushed there. Then:
   - With commits or changes to add, give its URL, ask whether to push to it and bring its body up to date, and wait for the answer. After a yes, do steps 4 to 9 with that PR's base. For the body, start from the present one (`gh pr view <number> --json body`), change only what the new commits made untrue or left out, and keep issue links, notes for reviewers, and HTML comments. Then run `gh pr edit <number> --body-file <file>` in place of step 10, and go on with step 11.
   - With nothing to add, run `python3 <scripts>/auto_merge.py state --repo <owner>/<repo> <number>`. When it says `gated` and `reviewed` is false, do steps 6 to 9 for it, with the present body as the start and `gh pr edit` as above, and then step 11. When `reviewed` is true, and `reserved` is false or `held` is true, do step 11 only. Otherwise say that the PR is up to date, and stop.
4. Commit the uncommitted changes that belong to this work, new files included. Leave the others alone and name them in the report. If you cannot tell which belong, ask.
5. If `git log origin/<base>..HEAD` is empty, say that there is nothing to open a PR for, and stop. If it holds commits that are not part of this work, ask before going on.
6. **Review.** Run the `harness:review-code` skill with args `origin/<base>`, or, for an open PR whose head has the `reviewed` status, with that head's SHA, so that only the new commits are read. `state` of `auto_merge.py` (step 11) says whether it has. Leave the review out when it already ran on exactly this code in this conversation, its findings settled. Triage every finding as `triage.md` says, fix the ones about this PR, and commit. If any need the user, ask them all in one numbered message and wait for the answer. When a fix changed code, review again with `<HEAD before the fixes> only=code-review`, and `,security-review` added when the fix touches what `review-code` lists for it. If the third review still leads to a code change, tell the user what keeps coming up and ask how to go on. If `code-review`, or a `security-review` that the change needs, could not run, say why and ask whether to go on without it; the PR then counts as not reviewed.
7. Run the checks that the repository documents for the touched paths, unless they already ran on exactly the code of HEAD. When step 4 left files out, run them in a temporary worktree of HEAD (`git worktree add --detach <temporary directory> HEAD`) and remove that worktree afterwards, because the files left out can make a check pass. If one fails, report it and ask before opening the PR.
8. Write the body as in **Body**. List the findings that `triage.md` records as out of scope.
9. Push with `git push -u origin HEAD`. If the push is rejected, report why and stop.
10. Run `gh pr create --base <base> --title <title> --body-file <file>`, with the title tagged as in `issue-links.md`, `--draft` when the user asked for a draft, and the images as **Body** says.
11. **Hand over.** The session that looks after the PR does not see this conversation. When the final code was reviewed:
    - Run `python3 <scripts>/auto_merge.py state --repo <owner>/<repo> <number>`. When `gated` is true, and a point is left that a person has to judge before the merge (one the user or the split named for user review, or a change to a business rule, authentication or authorization, money, personal data, or an operation that cannot be undone, which the user has not settled in this conversation), open a review thread for each with its `file:line`, as **Ask in a thread** under **Commands** in `../babysit/watch.md` says. Do this first: only an unresolved thread keeps GitHub from merging.
    - Then run `python3 <scripts>/auto_merge.py reviewed --repo <owner>/<repo> <number> --sha <pushed head>`, with `--hold` when another PR has to be merged before this one and is not merged yet, also when only a `merge-after` line in the present body says so. The body names every such PR in a line `<!-- merge-after #<number> ... -->`, from which the session that looks after the PRs knows when to reserve it. When `state` says `taken_back` and no other PR has to be merged first, ask the user whether to reserve the merge again, and add `--again` after a yes. In a repository that is not set up, it changes nothing.
    - When the code was not reviewed, do not run it.
12. Report the PR's URL, whether GitHub will merge it by itself and what it still waits for, or that the merge is up to the user, what the evidence does not cover, and the files left uncommitted.

## Body

Read the whole diff and its commits first. The body describes the final change, not the way to it.

When the repository has a PR template, keep its headings and put the content below where it fits. Otherwise use this:

```markdown
## Summary

<what was wrong or missing, and what changes, in one to three sentences>

<visual>

## Evidence

<before and after>

## Merge danger

**Door:** <one-way or two-way>. <what it takes to go back>

**Blast radius:** <who or what is affected if this is wrong>
```

- **Issue:** when the work is for an issue, start the body with `Closes #<issue>` if merging resolves all of it, or else `Part of #<issue>`. `issue-links.md` has the rules for several PRs or issues. GitHub ignores `Closes` while the base is not the default branch: say in the report that the issue will not close with this merge.
- **Visual:** when the change alters a structure, a flow, or an order of calls, run the `harness:show-me` skill for it, with the PR body as the place where it will be shown. Leave the visual out when the sentences already say it all, as for a version bump or a typo.
- **Evidence:** show what was run and what came out, before and after the change: the test that failed and now passes, the output, or a screenshot for a visual change. Use only results you have seen, in this session or by running the check now, and only from the code of `<head-ref>`: when something else is checked out or uncommitted, run the check in a temporary worktree of `<head-ref>`. If it cannot run there, say so in the body instead of using a result from other code. Trim the output to the lines that carry the result, and replace secrets, personal data, and internal host names with `<REDACTED>`. Say what was not verified.
- **Images:** a body file does not upload the images it refers to. Keep each one beside the body file, refer to it as `![<alt text>](./<file>)`, and pass it to `gh pr create` or `gh pr edit` with `--attach <file>`. If `gh pr create --help` does not list that flag, leave the images out of the body and give the user their paths to add by hand.
- **Door:** two-way when a revert restores the former state. One-way when it does not: deleted or migrated data, a published interface that others start to use, a message sent. For a one-way door, say what to check before the merge.
