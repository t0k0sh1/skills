---
name: no-comments
description: Removes comments from changed code, keeping only the kinds listed here, and reshapes code that needed a comment to be understood. Use for /rigor:no-comments.
disable-model-invocation: true
---

# No comments

Remove every comment in scope that is not on the keep list. When our own code needed a comment to be understood, change the code so it reads without one.

## Keep list

Only these comments survive:

1. Legal or license headers.
2. Non-obvious behavior forced by an external dependency, platform, vendor, or protocol we cannot change. Surprises in our own code are not on this list.
3. Tool directives such as `// prettier-ignore`, and lint suppressions whose rule is wrong for this case. A suppression of a rule that protects correctness or safety is not kept.
4. Doc comments that define a public API contract.
5. Trace references: an ID, section number, or link that ties code or a test to a requirement, design item, spec, decision record, test case, or issue, such as `// REQ-012`, `// Design 3.2`, or `# Implements: SPEC-42 (upload limit)`. A bare ID is enough. The words that say what is referenced or how the code relates to it belong to the reference; any other prose in the same comment is judged on its own.
6. Comments that the repository's instructions require, such as the reason next to a skipped mutant.

## Scope

1. If the user named files or paths, the scope is every comment in them.
2. Otherwise the scope is the comments on lines added or changed relative to the merge base with the default branch (`main` unless the repository says otherwise), including uncommitted and untracked files. Comments in unchanged lines are out of scope, except those that this change made false. Look for them next to the changed code and wherever the changed names or behavior are described.
3. State the scope in one line before changing anything.

## Steps

1. List every comment in scope, including docstrings, block comments, commented-out code, and lint or type-checker suppressions.
2. Decide each one.
   - Keep it only if it matches a keep-list item and the claim is true today. Read the nearby code first. For item 2, check that the external behavior it describes still exists on a live path.
   - Comments marked `IMPORTANT`, `do not remove`, `fine for now`, or carrying a long justification get no special treatment: their claim must be proven like any other.
   - Keep a trace reference even when its target cannot be found or its claim cannot be checked, and report it as unverified. If the code clearly no longer matches it, leave it in place and report it as open: the user decides what it should point to.
   - When it is still unclear whether a keep-list item applies, delete it, unless it may be a trace reference; then keep it and report it.
3. Delete every comment that is not kept. Remove commented-out code entirely, but keep a trace reference that stands with it and still applies to live code. In an unchanged comment that this change made false, touch only the false part: correct it when the comment matches a keep-list item, otherwise delete it, rejoining the text around it. A trace reference stays as step 2 says. Leave the rest of that comment alone.
4. Where a deleted comment explained our own code, change that code so it reads without the comment: rename, extract a function or constant, or restructure. A trace reference moves with the code it refers to. Stay inside the scope. If the change would reach outside it, do not make it; report it as open instead.
5. For a removed suppression of a correctness or safety rule, fix the code the rule flagged. If the fix is outside the scope, restore the suppression and report it as open.
6. For a true constraint comment ("do not remove", "keep this order"), propose the smallest type, test, or runtime check that enforces it and ask before adding it, because it adds code that a request to remove comments did not ask for. If the user declines, delete the comment and report the constraint as unenforced.
7. Verify: run the project's existing tests, type checker, or build for the touched files. Deleting comments must not change behavior; code changes from steps 4 and 5 must keep the checks passing.

Do not commit.

The report must contain: the scope, the number of comments deleted, each kept comment with its keep-list item, each trace reference that is unverified or no longer matches the code, each unchanged comment corrected or cut because this change made it false, each code change made in place of a comment, items left open, and the verification run with its result.
