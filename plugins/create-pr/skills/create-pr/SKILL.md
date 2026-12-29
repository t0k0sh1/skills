---
name: create-pr
description: Open a GitHub pull request for the current work, with a body that shows the change, the evidence that it works, and the risk of merging it. Use when the user asks to create or open a PR or to write a PR body, or when another skill needs a PR body. Do not start it unasked after other work.
argument-hint: "[base] | body <base-ref> [<head-ref>]"
---

# Create PR

Two modes:

- **`body <base-ref> [<head-ref>]`**, or a request for a body only: do only **Body**, for `<base-ref>...<head-ref>` (`HEAD` without one, the default branch on `origin` without a base). Write it to a file in a temporary directory outside the repository and give its path, along with the path of each image it refers to. The range holds commits only: when `git status --porcelain` is not empty, say that the uncommitted changes are not in the body, and when the range is empty, say so and write no body. Commit, push, and create nothing. When another skill asked for the body, go straight on with that skill's next step.
- **Anything else:** do **Open**.

The title, the body, and commit messages are in English. The repository's own rules for branch names, commits, and PRs come first.

## Open

The user's request for a PR covers the branch, the commit, the push, and the PR. It does not cover a force-push, a merge, or a second PR for the same branch.

1. If a split into several PRs was proposed or agreed in this conversation, open one PR per part: do steps 2 to 9 for each part in the agreed order, with only that part's changes on its branch, then step 10 once. A part that builds on another takes that part's branch as its base, and its body links that PR. For an issue, only the PR to be merged last says `Closes`. When the split says who reviews a part, its body says so too, with the questions that the reviewer has to judge.
2. Take the base from the argument, or else the default branch (`gh repo view --json defaultBranchRef`). Run `git fetch origin <base>`. If the current branch is the default branch or `<base>`, or HEAD is detached, create a branch named after the change.
3. If the branch already has an open PR (`gh pr list --head <branch> --state open --json number,url,baseRefName`), give its URL, ask whether to push to it and bring its body up to date, and wait for the answer. After a yes, do steps 4 to 8 with that PR's base. For the body, start from the present one (`gh pr view <number> --json body`), change only what the new commits made untrue or left out, and keep issue links, notes for reviewers, and HTML comments. Then run `gh pr edit <number> --body-file <file>` in place of step 9, and report as in step 10.
4. Commit the uncommitted changes that belong to this work, new files included. Leave the others alone and name them in the report. If you cannot tell which belong, ask.
5. If `git log origin/<base>..HEAD` is empty, say that there is nothing to open a PR for, and stop. If it holds commits that are not part of this work, ask before going on.
6. Run the checks that the repository documents for the touched paths, unless they already ran on exactly the code of HEAD. When step 4 left files out, run them in a temporary worktree of HEAD (`git worktree add --detach <temporary directory> HEAD`) and remove that worktree afterwards, because the files left out can make a check pass. If one fails, report it and ask before opening the PR.
7. Write the body as in **Body**.
8. Push with `git push -u origin HEAD`. If the push is rejected, report why and stop.
9. Run `gh pr create --base <base> --title <title> --body-file <file>`, with `--draft` when the user asked for a draft and the images as **Body** says.
10. Report the PR's URL, what the evidence does not cover, and the files left uncommitted.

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

- **Issue:** when the work is for an issue, start the body with `Closes #<issue>` if merging resolves all of it, or else `Part of #<issue>`. When the calling skill has its own rules for issue links, leave the link to it. GitHub ignores `Closes` while the base is not the default branch: say in the report that the issue will not close with this merge.
- **Visual:** when the change alters a structure, a flow, or an order of calls, run the `show-me:show-me` skill for it, with the PR body as the place where it will be shown. If that skill is not available, draw the smallest text sketch that shows the change. Leave the visual out when the sentences already say it all, as for a version bump or a typo.
- **Evidence:** show what was run and what came out, before and after the change: the test that failed and now passes, the output, or a screenshot for a visual change. Use only results you have seen, in this session or by running the check now, and only from the code of `<head-ref>`: when something else is checked out or uncommitted, run the check in a temporary worktree of `<head-ref>`. If it cannot run there, say so in the body instead of using a result from other code. Trim the output to the lines that carry the result, and replace secrets, personal data, and internal host names with `<REDACTED>`. Say what was not verified.
- **Images:** a body file does not upload the images it refers to. Keep each one beside the body file, refer to it as `![<alt text>](./<file>)`, and pass it to `gh pr create` or `gh pr edit` with `--attach <file>`. If `gh pr create --help` does not list that flag, leave the images out of the body and give the user their paths to add by hand.
- **Door:** two-way when a revert restores the former state. One-way when it does not: deleted or migrated data, a published interface that others start to use, a message sent. For a one-way door, say what to check before the merge.
