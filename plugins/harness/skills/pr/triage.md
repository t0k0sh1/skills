# Triage

Apply this to every finding, from `review-code` or from the PR. Check each claim against the code before acting on it.

- **Wrong:** the code shows the concern does not hold. Answer with that evidence.
- **About this PR:** the finding concerns this PR's change, even on lines it did not touch. Fix it in this PR without asking. Before you commit, look for the same fault in the rest of this PR's change and fix every instance together, so that reviewers do not report them one at a time. An instance in the change of another PR being watched is fixed on that PR's branch; one in code that none of them changed falls under the next case.
- **Not about this PR:** the finding is valid but concerns code or behavior this PR did not change. Unless the user's or the repository's instructions say otherwise, evidence of real harm decides, such as a CI failure that happened or a defect that was reproduced:
  - With such evidence, ask the user whether to fix it in this PR or open an issue.
  - Without it, record the finding on the PR as out of scope, with the reason, and do not ask or open an issue. A finding from before the PR exists goes in the PR body under `Out of scope`; one from the PR is recorded in the reply that closes it.
  - When it describes a possible vulnerability, ask the user instead of recording it, because the PR may be public.
- **Unclear:** you cannot tell whether it is right, or it involves security, data loss, auth, or billing and the fix is not obvious. Ask the user.

With several PRs, "this PR" is the one among them whose change the finding is about, wherever it was reported. Fix it on that PR's branch, then restack the PRs above it as described in `../babysit/watch.md`.
