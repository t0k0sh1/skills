# Principle catalog

The principles a project can adopt. `/harness:retro principles` proposes from this list. In a project without `.claude/rules/principles.md`, the ones under **Default** are in effect: `principles.py` next to this file reads their `Rule` lines and injects them at session start. In a project with that file, only the principles it lists are in effect.

Each entry has the rule, which is the line a project adopts, when it fits a project, and when and how to carry it out.

## Default

### Prove It Works

Rule: before calling anything done, check the real artifact: run it and read the actual output. A proxy such as "it compiles" is not proof. Say what you could not check.

Adopt when: always.

Trigger: before declaring any task done.

Verify against the real artifact: run the feature, read the actual value, inspect the diff. Proxies (file mtimes, self-reports, cached output, "it compiles") do not count. When a check fails, find out whether the check or the system is wrong before acting on it. Script the check when you can, so it can be rerun.

### Fix Root Causes

Rule: reproduce a defect first, fix the first wrong decision in the code, and look for the same fault elsewhere. A guard, retry, or swallowed error that hides it is not a fix.

Adopt when: always.

Trigger: debugging.

The root cause is the first place the system did something it should not do, or failed to handle a state it should handle.

- Reproduce first. Ask "why" until the answer is a wrong decision in the code. When stuck, instrument and read the actual state.
- Ask whether the state that triggered the symptom is legitimate. If it is, handle it where the code broke. If it should never exist, a check there hides the bug, so find what produced it. Guards, retries, swallowed errors, clamped values, and discarded state are the usual ways to hide a bug.
- Fix the pattern, not the instance. Find every place with the same fault.
- If the deciding fact took a deep dig, propose the cheap, always-on signal (a log line, metric, or assertion) that would have shown it at first look.

### Attack the Premise

Rule: when two fixes that share an assumption have failed the same check, test the assumption before a third.

Adopt when: always.

Trigger: two or more fixes that share one premise have failed the same check.

Do not start the next fix before the premise is written down and tested.

- Write the premise down: the one sentence every failed fix assumed.
- Find an observation that would come out differently if the premise were false, and make it. Look at how the failures are distributed, not only at how large they are.
- If the evidence contradicts the premise, look for what the failures share that it did not predict. If one part always lands on the failing side, change what puts it there instead of adding a mechanism that cleans up after it.

### Smallest Change

Rule: build what the requirement and observed use demand. Validate at the system boundary and trust the types inside it.

Adopt when: always, unless extension by outside users is the product, as in a framework.

Trigger: sizing a diff, or tempted to add abstractions, layers, options, or guards.

Make the smallest change that solves the problem. Put a repeated decision behind one source of truth instead of repeating it. Design for observed usage, not speculative edge cases: no validators, parsers, or guards beyond what the requirement demands. Validate where data crosses a system boundary (CLI args, config, network, external APIs), parse it into the internal types there, and trust those types inside: no re-validation and no redundant null checks. A smaller diff matters because it is easier to read and has less surface to break, not because it is less work.

### Subtract Before You Add

Rule: remove what is dead or made redundant first, then build on what is left.

Adopt when: the project's owner may delete what is dead. Leave out where a change must stay inside a narrow area.

Trigger: sequencing an addition, refactor, or rewrite.

Remove dead code, redundant checks, and stub references first, then build on the simpler base. Leave the design no more complex than you found it.

### Migrate Callers, Then Delete

Rule: when replacing something internal, move every caller and delete the old one in the same change.

Adopt when: every caller is in reach. Leave out where outside users depend on the old interface.

Trigger: replacing an internal API, function, or format while old callers still exist.

Migrate every caller and delete the old one in the same change. Update tests to assert the new contract, and delete tests that only protect the old implementation. Keep a compatibility layer only when users outside the repository depend on the old one.

### Test Behavior, Not Implementation

Rule: a test fails when what a user of the code can observe is wrong, and survives any other edit.

Adopt when: the project keeps tests.

Trigger: writing, changing, or keeping a test.

A test asserts what users of the code can observe through its interface: return values, errors, state they can read back, and effects on outside systems. Judge each test against two imagined edits:

- Break the behavior (a wrong value, a skipped or doubled effect). If the test still passes, it proves nothing. The usual causes are a loose assertion, an expected value computed by the code under test, and an assertion on data the test built itself.
- Change the internals and keep every observable result. If the test fails, it is pinned to the implementation.

Keep a test that catches the first edit and survives the second; rewrite or delete the rest. Derive the expected value from the requirement, not from the code. Assert the error type callers branch on, not the message.

### Derive Cases From the Requirement

Rule: each test case comes from a line of the requirement or from real use. Name the cases left untested.

Adopt when: the project keeps tests.

Trigger: writing success criteria, or deciding which tests a change needs.

List the cases before writing the tests. Tie each case to a line of the requirement or to an input seen in real use:

- Each behavior the requirement names, and each branch it distinguishes.
- The edges of each input range the requirement defines: empty, one, the limit, and one past the limit.
- Each error that callers branch on, with an input that triggers it.
- For each "this never happens" case, a neighboring case where it does happen. Without the pair, a test passes when the code does nothing at all.

Add no case that neither the requirement nor real use reaches (Smallest Change). A coverage percentage is a proxy, not a target: a line can run without any assertion checking its result. Report the case list with the tests, and name each case left untested and why.

### Explain the Number

Rule: report a measurement with its run count, its spread, and what limits it.

Adopt when: decisions rest on measurements.

Trigger: before measuring, and before trusting, reporting, or acting on a measured number (speedup, regression, latency, throughput, eval result).

- Before running, write which result would change the decision, and the noise floor. Stop when the run-to-run spread is larger than the effect.
- Ask "why not double?": name the resource or code path that bounds the result, from a profile or counters taken during a run. A guess from reading the code is not a limiter.
- List what else the number could be measuring (errors, skipped or cached work, code that never ran, noise, a piece too small to matter) and rule out each with evidence.
- Report the run count, the spread, and the limiter with the number.

### One Change per PR

Rule: split by what can be verified alone, and keep what a person has to judge (business rules, auth, money, personal data, irreversible operations) apart from the rest.

Adopt when: changes are reviewed as PRs. Leave out where work goes straight to the default branch.

Trigger: planning a change before building it, or splitting work into PRs or commits.

Split by verifiable change, not by issue or size, then by who has to review. `../skills/tackle/pr-plan.md` says how to plan the parts and which of them a person has to review.

### No Comments

Rule: make code readable without them. Keep license headers, behavior forced from outside, tool directives, public API docs, trace references, and what the repository requires.

Adopt when: the project has no convention that asks for comments.

Trigger: writing or changing code.

Do not write comments. The only exceptions are the kinds on the keep list in `../skills/refactor/comments.md` (license headers, behavior forced by an external dependency, tool directives, public API doc comments, trace references such as requirement or design IDs, comments that the repository's instructions require). Read that list before writing any comment. Add a trace reference only where the repository already uses them or the user asks; keep the existing ones, and move them with their code. Never suppress a lint rule that protects correctness or safety; fix the code.

If our own code seems to need an explanation, change the code instead: rename, extract, or restructure until it reads without prose. A constraint such as "do not remove" belongs in a type, test, or runtime check, not a comment. Narration, commented-out code, and justifications of workarounds are never kept. Apply this to code you write or change; leave comments in untouched code alone, except to correct or delete what your change made false.

## Optional

### Experience First

Rule: when what is convenient to build conflicts with what is good to use, choose what is good to use, and ship fewer features rather than rough ones.

Adopt when: people use the product directly, through a UI, a CLI, or an API they import.

Trigger: deciding what a feature does, which options it has, or whether it is finished.

The user is whoever consumes the work: the end user of a UI, the colleague who imports a library. Every feature, control, and option needs a reason to exist. Finish the details that the user meets: error states, feedback, empty states, spacing. Describe the impact of a choice from the user's side.

### Exhaust the Design Space

Rule: when a decision has no precedent in the project and is costly to undo, build two or three alternatives as throwaways and compare them before choosing.

Adopt when: the project often makes new interface or architecture decisions.

Trigger: a new interaction or structure that nothing in the codebase shows how to do.

Make the alternatives differ in kind, not in detail. Compare them side by side on the same input, choose by what the comparison shows, and delete the others. Skip it when the codebase already has a pattern for the case.

### Model the Domain

Rule: encode the domain in a data structure instead of scattering it across conditionals.

Adopt when: the project has business rules, workflows, or states.

Trigger: a feature that adds one more branch to a chain, or a second boolean that has to stay in sync with the first.

Use a state machine instead of scattered booleans, a table or discriminated union instead of branching spread across files, a typed model instead of loose parameters. Keep plain code when the shape is clear, local, and unlikely to grow, and reject an abstraction that removes no branch and no invalid state.

### Type System Discipline

Rule: make the compiler reject impossible states, mixed-up primitives, and unhandled variants.

Adopt when: the main language is statically typed or type-checked in CI.

Trigger: defining a type, or passing a primitive whose meaning the type does not show.

Give two values that share a primitive type but mean different things their own types, validated once when created. Parse external data (JSON, arguments, environment variables, database rows) into the typed model at the boundary. When a schema owns a shape, derive the type from it. Make the compiler fail on a variant that is not handled.

### Make Operations Idempotent

Rule: every operation that changes state ends in the same correct state however often it runs and wherever the previous run stopped.

Adopt when: the project has batches, migrations, deployments, queues, or retries.

Trigger: writing an operation that changes state and can be run again.

Read the present state, compare it with the goal, and apply only the difference. Whatever a run leaves behind (a lock, a temporary file, a claimed job) must be recognizable as stale by the next one. Write to a temporary path and rename it into place. Check: what happens when this runs twice, and when the previous run stopped at each possible point?

### Separate Before Serializing

Rule: when several actors would write the same thing, first give each its own place to write and merge on read; add a lock only when a single target is a real invariant.

Adopt when: the project has concurrent workers, processes, or agents.

Trigger: two or more actors that can write the same file, row, key, or branch.

Two workers that each write their own field of one file still share it. When one target is a real invariant, serialize in the structure (a single writer, compare-and-swap, a lock file, sequential phases), not by an instruction to take turns.

### Redesign From First Principles

Rule: integrate a new requirement as if the design had assumed it from the start, instead of bolting it on.

Adopt when: the design is still allowed to change. Leave out where stability of the present structure matters more.

Trigger: a requirement that the present design did not foresee.

Read everything the change affects, and ask what you would build if you wrote it today with this requirement known. Deliver that design in steps that each work on their own, and carry it through every reference: types, callers, tests, docs. Where it conflicts with Smallest Change, the one listed first in the project's file wins.

### Encode Lessons in Structure

Rule: when the same instruction or correction is needed a second time, turn it into a lint, a type, a test, or a script instead of writing it again.

Adopt when: the project has CI or hooks where a check can run.

Trigger: about to write the same warning, review comment, or rule again.

Use the strongest form that fits: a type, then a lint or test, then a script, then text. Once the structure enforces it, remove the text. When it needs judgment and cannot be enforced, keep the instruction and add an example of what goes wrong.
