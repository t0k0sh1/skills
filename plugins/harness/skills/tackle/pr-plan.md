# PR plan

How a bug fix or a feature is divided into PRs, and who reviews each. When One Change per PR is not in effect, because the project's own principles leave it out or the project works without PRs, do not split: make the whole change one part, report what does not belong in it, and still say who has to review it and why.

Split by verifiable change, not by issue. Stack a PR on the PR it builds on; branch the rest from trunk. Order the changes so the sequence proves itself: the removal before the reshape, the baseline before the treatment. Each change must pass its checks on its own, so a test that fails without the fix goes into the same PR as the fix, and its failing output from before the fix goes into the PR as evidence. The same fault found elsewhere goes into the same PR when the same check proves it; otherwise it gets its own PR or is reported. A gap that leaves the same symptom, or that this change makes worse, belongs in this PR; propose an issue for any other defect.

Then split by who has to review, so that the user reads only what needs them. Size and programming language do not decide this.

- **User review:** the part involves any of these:
  - Business judgment: whether the specification fits the business, is consistent with other business processes, or complies with laws and regulations.
  - Critical handling: authentication or authorization, payments or anything else that moves or calculates money, personal data, and operations that cannot be undone, such as deleting data.
- **Agent review:** everything else that running code can prove correct: renames, moves, extractions, dead code removal, caller migrations, tests that pin current behavior, and technical correctness such as concurrency. Name the check that proves each part (a test, a type check, a stress run).

When you cannot tell which one a part is, it is user review. Move preparation and follow-up work out of the user-review parts, unless it is only a few lines, makes no sense alone, or is needed to judge the decision. When the two kinds cannot be separated, make it one user-review PR and name the places to look at.

Plan the parts, their order, and their reviewers before editing; one part is a valid plan. Keep preparation and behavior changes out of the same lines so the parts can be separated afterwards. In the report, give for each PR, even a single one, what it contains, which PR it builds on, and its reviewer, with the questions the user has to judge or the check that proves it. With several PRs, propose them as a split.

The areas under **User review** are the defaults. When `.claude/rules/principles.md` or CLAUDE.md of the project adds or removes one, follow it.
