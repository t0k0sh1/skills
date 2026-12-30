# Issue links

These apply to every PR that `pr` or `babysit` creates or keeps up to date for an issue.

- When the PRs together resolve the whole issue, exactly one body says `Closes #<issue>`: the PR to be merged last. That is the only PR when there is one; in a split, the last in the agreed order, which is never a PR that another part for the same issue is stacked on. The other bodies say `Part of #<issue>`. Several issues each get their own closing PR, with the keyword repeated: `Closes #1, closes #2`.
- In a split, the closing PR's body also lists the PRs to merge before it, because GitHub closes the issue as soon as that PR merges.
- When part of the issue stays undone, every body says `Part of #<issue>`, and the report to the user names what is left. Read the issue to decide this. Work that the issue's other PRs have merged counts as done; when another of its PRs is still open, ask the user which one merges last.
- Every title starts with a tag for each issue the PR is for, so that the PR list alone shows which merge finishes which issue. A PR for no issue gets no tag.
  - `[#12] <title>`: merging this PR closes the issue.
  - `[#12 1/3] <title>`: one of several PRs that together resolve the issue, numbered in merge order within that issue. The last one, `3/3`, is the closing PR. This covers a split, and also a PR opened while another PR for the same issue is still open: number both, and retitle the one that already exists.
  - `[#12 partial] <title>`, or `[#12 1/2 partial] <title>` when there are several: work on the issue is left after all of these PRs merge.
  - Several issues: one tag each, as in `[#12] [#15 1/2] <title>`.
  - When the repository enforces a title format, such as Conventional Commits, put the tags where that format allows them: `fix: [#12] <title>`.
- When the merge order, the number of parts, or which PR closes the issue changes later, retitle the open PRs as described under **Commands** in `../babysit/watch.md`, along with their bodies. If the PR with the last number has already merged, number the open ones again among themselves, and use `[#12]` when only one is left. Merging in the planned order changes no number.
