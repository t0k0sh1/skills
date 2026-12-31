# Experiment

Find out whether an idea is worth doing before it is built. The output is a verdict with measurements, not a feature. Keep experiment code out of the working tree: put it in a scratch directory or a separate worktree, and delete it at the end.

1. Rewrite the request as a claim that can turn out false: which change improves what, for whom, by how much. Separate the outcome the user wants from the solution they named, and measure whether the outcome's present state is really the problem.
2. Hold the claim against `.claude/rules/principles.md`. If a principle rules the solution out, reject it without a trial, name the principle, and look for another way to the same outcome that the principles allow. If you find one, go on with it as the claim.
3. Hold it against `.claude/rules/goals.md`: which metric should move, and which guardrail is at risk. Without that file or a goal that fits, propose the measure and what must not get worse, and ask the user to confirm them once.
4. Before you see any result, write down what result means adopt and what means reject, and, for a number that varies between runs, how many runs you will make and how large the noise between them is. Set the limit at the smallest effect that is worth having the change for, not at the target of a goal: a step toward the target can be worth it, and the report says how far it gets. Do not move these limits afterwards; if they turn out to be wrong, say so and start this step again.
5. List the ways to show the claim false, from the cheapest: data and code that already exist, a measurement of the present state, a throwaway prototype, a trial on realistic data. Do the cheapest first, and stop as soon as one settles the claim. A measurement that shows the time or the failures are elsewhere settles it: say where they are.
6. Measure the baseline and the change under the same conditions. For a performance number, name what limits it, from a profile. Rule out what else the numbers could be showing: errors, cached or skipped work, code that never ran.
7. Give exactly one verdict, and recommend nothing that contradicts it:
   - **Adopt**: the limit for adopting was met and no guardrail got worse.
   - **Adapt**: a different form of the idea met it. Say which.
   - **Reject**: a principle rules it out, or the limit was not met. A result between the limits is a reject for now: say what would have to change.
   - **Ask**: the measurements are in, and what is left is a trade-off that no principle decides. Put it as one question with your recommendation.
8. Delete the experiment code and data, and stop any process it started. Write no research document into the project.

Stop after the verdict, even when it is Adopt or Adapt. When the user says to go ahead, read `feature.md` and continue with it: the claim, the metric, and the guardrail are its success criteria. Build it anew instead of promoting the prototype.

The report must contain: the verdict, the claim, the limits set in advance, the measurements with their baseline and conditions, the run count and spread of those that vary between runs, what limits a performance number, and what was not tested. If the same kind of decision will come up again, name it as a candidate for `/harness:retro`.
