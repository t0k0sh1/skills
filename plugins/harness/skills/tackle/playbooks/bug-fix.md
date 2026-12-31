# Bug fix

Every shipped line traces to runtime evidence. A belt-and-suspenders change that "might help" is a hypothesis, not a fix, and it does not ship, except as a mitigation that the user agreed to (**Mitigation**). When evidence refutes a hypothesis, revert what it motivated.

1. Reproduce it yourself on the surface where it was reported (the same command, test, page, or input). If it will not reproduce directly, synthesize the trigger, tighten conditions, or add instrumentation until it fires. Ask the user only with a specific reason you cannot reach the target, after driving it as far as it goes. When it still does not reproduce, or the harm has to stop before the cause is found, go to **Mitigation**.
2. Narrow the cause. List the candidate hypotheses and rule them out with runtime evidence until one survives. Confirm the surviving mechanism with evidence before fixing.
3. Plan the PRs and the reviewer of each before editing, as `../pr-plan.md` says, and build in that order.
4. Fix it at the root cause: the first place the system did something it should not do, or failed to handle a state it should handle. A guard, retry, clamped value, or swallowed error that hides the symptom is not a fix. Make the smallest change the evidence justifies, and find every other place with the same fault. `../pr-plan.md` says which of them go into this PR. When two attempts have failed the same check, undo them, write down the assumption they share, and test it before a third.
5. Verify on the same surface as step 1. The original repro now passes. "Inconclusive" or a different surface is not a pass; flag it. Unit tests show branch behavior, not that the bug is gone.
6. If there is a cheap local test path, add a test that fails without the fix and passes with it. Assert what a user of the code can observe. Skip it when the test would be expensive or unclear, and say so, unless the project's rules require one.

The report must contain: what was broken, the root cause with its evidence, the fix, and how it was verified, with the failing-then-passing repro output pasted verbatim. If finding the root cause took a deep dig, also propose the always-on signal that would have shown it at first look. Include the PR plan and the cleanup command to run next (Reporting).

## Mitigation

A mitigation stops the harm without a confirmed cause. It is not a fix.

1. Propose it: what it changes, what it hides or leaves open, and the hypotheses that the evidence leaves. Wait for the answer.
2. After a yes, plan the PR and its reviewer as in step 3, make the change, and show by a run that the harm stops. When no run can show it, because the bug fires rarely or cannot be triggered safely, show what the change does on a constructed input, and report that its effect on the harm is unconfirmed. Add a test for the new behavior as in step 6.
3. After a no, make no mitigation. If the bug can be reproduced, go on with step 2 of the playbook. Otherwise report and stop.
4. After a yes, if the bug can be reproduced, look for the cause as step 2 of the playbook says, on a copy of the code without the mitigation, and bring the fix back into the working tree. Once it holds there, propose removing the mitigation, or, when it stays, verify the two together. The report then covers both. Otherwise report and stop.

The report of a mitigation must contain: that it is one and not a fix, the change, the output of that run, what about the cause is unconfirmed, the signal that would show the cause next time, the PR plan, and the cleanup command. After a no, it contains what is known, what is unconfirmed, and that signal.
