# Bug fix

Every shipped line traces to runtime evidence. A belt-and-suspenders change that "might help" is a hypothesis, not a fix, and it does not ship. When evidence refutes a hypothesis, revert what it motivated.

1. Reproduce it yourself on the surface where it was reported (the same command, test, page, or input). If it will not reproduce directly, synthesize the trigger, tighten conditions, or add instrumentation until it fires. Ask the user only with a specific reason you cannot reach the target, after driving it as far as it goes. A change made without a reproduction, or to stop the harm first, is a mitigation: ship one only when the user agrees, and report it as that, with what about the cause is unconfirmed.
2. Narrow the cause. List the candidate hypotheses and rule them out with runtime evidence until one survives. Confirm the surviving mechanism with evidence before fixing.
3. Plan the PRs and the reviewer of each before editing, as `../pr-plan.md` says, and build in that order.
4. Fix it at the root cause: the first place the system did something it should not do, or failed to handle a state it should handle. A guard, retry, clamped value, or swallowed error that hides the symptom is not a fix. Make the smallest change the evidence justifies, and find every other place with the same fault. `../pr-plan.md` says which of them go into this PR. When two attempts have failed the same check, undo them, write down the assumption they share, and test it before a third.
5. Verify on the same surface as step 1. The original repro now passes. "Inconclusive" or a different surface is not a pass; flag it. Unit tests show branch behavior, not that the bug is gone.
6. If there is a cheap local test path, add a test that fails without the fix and passes with it. Assert what a user of the code can observe. Skip it when the test would be expensive or unclear, and say so, unless the project's rules require one.

The report must contain: what was broken, the root cause with its evidence, the fix, and how it was verified, with the failing-then-passing repro output pasted verbatim. If finding the root cause took a deep dig, also propose the always-on signal that would have shown it at first look. Include the PR plan and the cleanup command to run next (Reporting).
