# Feature

1. Trace the affected subsystem: where the new behavior enters, which code it touches, and who calls it.
2. Name the data shape before writing logic. Pick the structure that encodes the domain (a state machine over scattered booleans, a table over branching, a typed model over repeated shape assumptions). Do not force it: keep plain code when the shape is clear, local, and unlikely to grow, and reject an abstraction that adds indirection without removing branches or invalid states. If the change crosses a function boundary, settle the caller's usage and the signature first.
3. Write down the success criteria: the observable behavior that proves the feature works. When a goal in `.claude/rules/goals.md` bears on the feature, add its metric and its guardrail, and measure both before you change anything. If the feature exists only to improve something and nothing shows that it will, stop and propose the Experiment playbook to the user first; do not switch on your own.
4. Plan the PRs and the reviewer of each before editing, as `../pr-plan.md` says, and build in that order.
5. Remove what the new design makes dead before adding to it.
6. Build it in small units that each end in a check. Verify each unit before starting the next, even when a script or tool makes the edits.
7. Propagate the change to every reference: types, callers, tests, docs, and examples. Search for the old names and shapes; none should remain unless they are still correct. When an internal API is replaced, migrate its callers and delete it, unless users outside the repository depend on it. When stored data or a separately deployed part still uses the old form, plan the deletion as the last step.
8. Verify against the success criteria on the surface a user would use: run it and read the actual output. Measure again each metric and guardrail from step 3. "Inconclusive" or a different surface is not a pass; flag it.

The report must contain: what was built, the data shape chosen and why, how each success criterion was verified, and any open decisions. Use a table for design alternatives. Include the PR plan and the cleanup command to run next (Reporting).
