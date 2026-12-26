# Bug fix

Be scientific. Every shipped line traces to runtime evidence. A belt-and-suspenders change that "might help" is a hypothesis, not a fix, and it does not ship. When evidence refutes a hypothesis, revert what it motivated.

1. Reproduce it yourself on the surface where it was reported (the same command, test, page, or input). If it will not reproduce directly, synthesize the trigger, tighten conditions, or add instrumentation until it fires. Ask the user only with a specific reason you cannot reach the target, after driving it as far as it goes.
2. Narrow the cause. List the candidate hypotheses, then rule them out until one survives. Each pass, take the split that cuts the most remaining space and get runtime evidence for it. When program state is unclear, add logging and read it as the code runs. Check `git log` for a recent regression. Do not guess. Confirm the surviving mechanism with evidence before fixing.
3. Plan the PRs and the reviewer of each before editing, and build in that order (One Change per PR).
4. Fix it at the root cause (Fix Root Causes). Make the smallest change the evidence justifies, and find every other place with the same fault.
5. Verify on the same surface as step 1. The original repro now passes. "Inconclusive" or a different surface is not a pass; flag it. Unit tests show branch behavior, not that the bug is gone.
6. If there is a cheap local test path, add a test that fails without the fix and passes with it (Test Behavior, Not Implementation). Skip it when the test would be expensive or unclear, and say so.

The report must contain: what was broken, the root cause with its evidence, the fix, and how it was verified, with the failing-then-passing repro output pasted verbatim. If finding the root cause took a deep dig, also propose the always-on signal that would have shown it at first look. Include the PR plan (One Change per PR) and the cleanup command to run next (Reporting).
