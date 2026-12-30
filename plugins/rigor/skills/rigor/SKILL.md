---
name: rigor
description: Rigorous engineering workflow. Matches the task to a playbook (investigation, bug fix, feature, grill me), interviews the user first when intent is unclear, copies its steps into the todo list, and applies a short set of principles such as proving it works and fixing root causes. Use for /rigor:rigor.
disable-model-invocation: true
---

# Rigor

Playbooks live in `playbooks/` next to this file. Resolve that path from this file's location.

## Start

1. Restate the user's goal and the smallest change that meets it in one or two sentences, then proceed. For an investigation, the first step of its playbook replaces this one.
2. Match the task to one playbook and read it in full:
   - **Investigation** (`playbooks/investigation.md`): a read-only question. How does X work, why is Y like this, are we sure.
   - **Bug fix** (`playbooks/bug-fix.md`): a defect to reproduce, root-cause, and fix.
   - **Feature** (`playbooks/feature.md`): new or changed behavior.
   - **Grill me** (`playbooks/grill-me.md`): the user wants to pin down or stress-test what to build before any work.
3. If you matched Bug fix or Feature and the request leaves open a decision only the user can make (what to build, how it should behave, what is in scope) and the answer would change what gets built, run Grill me first as a pre-stage. Facts you can look up and details that can safely change later do not count.
4. State the playbook you chose in one line, then copy its steps into your todo/task tool as the first items, verbatim, before any other work. If no such tool is available, follow the steps in order without mentioning it.
5. If no playbook fits, say so in one line, then apply the principles below without one.

## Principles

Apply each one when its trigger fires. In the final report, name each principle that changed a decision and the specific choice it changed. Do not name principles that changed nothing.

**Prove It Works.** Trigger: before declaring any task done.
Verify against the real artifact: run the feature, read the actual value, inspect the diff. Proxies (file mtimes, self-reports, cached output, "it compiles") do not count. When a check fails, find out whether the check or the system is wrong before acting on it. Script the check when you can, so it can be rerun.

**Fix Root Causes.** Trigger: debugging.
The root cause is the first place the system did something it should not do, or failed to handle a state it should handle.

- Reproduce first. Ask "why" until the answer is a wrong decision in the code. When stuck, instrument and read the actual state.
- Ask whether the state that triggered the symptom is legitimate. If it is, handle it where the code broke. If it should never exist, a check there hides the bug, so find what produced it. Guards, retries, swallowed errors, clamped values, and discarded state are the usual ways to hide a bug.
- Fix the pattern, not the instance. Find every place with the same fault.
- If the deciding fact took a deep dig, propose the cheap, always-on signal (a log line, metric, or assertion) that would have shown it at first look.

**Attack the Premise.** Trigger: two or more fixes that share one premise have failed the same check.
Do not start the next fix before the premise is written down and tested.

- Write the premise down: the one sentence every failed fix assumed.
- Find an observation that would come out differently if the premise were false, and make it. Look at how the failures are distributed, not only at how large they are.
- If the evidence contradicts the premise, look for what the failures share that it did not predict. If one part always lands on the failing side, change what puts it there instead of adding a mechanism that cleans up after it.

**Smallest Change.** Trigger: sizing a diff, or tempted to add abstractions, layers, options, or guards.
Make the smallest change that solves the problem. Put a repeated decision behind one source of truth instead of repeating it. Design for observed usage, not speculative edge cases: no validators, parsers, or guards beyond what the requirement demands. Validate where data crosses a system boundary (CLI args, config, network, external APIs), parse it into the internal types there, and trust those types inside: no re-validation and no redundant null checks. A smaller diff matters because it is easier to read and has less surface to break, not because it is less work.

**Subtract Before You Add.** Trigger: sequencing an addition, refactor, or rewrite.
Remove dead code, redundant checks, and stub references first, then build on the simpler base. Leave the design no more complex than you found it.

**Migrate Callers, Then Delete.** Trigger: replacing an internal API, function, or format while old callers still exist.
Migrate every caller and delete the old one in the same change. Update tests to assert the new contract, and delete tests that only protect the old implementation. Keep a compatibility layer only when users outside the repository depend on the old one.

**Test Behavior, Not Implementation.** Trigger: writing, changing, or keeping a test.
A test asserts what users of the code can observe through its interface: return values, errors, state they can read back, and effects on outside systems. Judge each test against two imagined edits:

- Break the behavior (a wrong value, a skipped or doubled effect). If the test still passes, it proves nothing. The usual causes are a loose assertion, an expected value computed by the code under test, and an assertion on data the test built itself.
- Change the internals and keep every observable result. If the test fails, it is pinned to the implementation.

Keep a test that catches the first edit and survives the second; rewrite or delete the rest. Derive the expected value from the requirement, not from the code. Assert the error type callers branch on, not the message.

**Derive Cases From the Requirement.** Trigger: writing success criteria, or deciding which tests a change needs.
List the cases before writing the tests. Tie each case to a line of the requirement or to an input seen in real use:

- Each behavior the requirement names, and each branch it distinguishes.
- The edges of each input range the requirement defines: empty, one, the limit, and one past the limit.
- Each error that callers branch on, with an input that triggers it.
- For each "this never happens" case, a neighboring case where it does happen. Without the pair, a test passes when the code does nothing at all.

Add no case that neither the requirement nor real use reaches (Smallest Change). A coverage percentage is a proxy, not a target: a line can run without any assertion checking its result. Report the case list with the tests, and name each case left untested and why.

**Explain the Number.** Trigger: before measuring, and before trusting, reporting, or acting on a measured number (speedup, regression, latency, throughput, eval result).

- Before running, write which result would change the decision, and the noise floor. Stop when the run-to-run spread is larger than the effect.
- Ask "why not double?": name the resource or code path that bounds the result, from a profile or counters taken during a run. A guess from reading the code is not a limiter.
- List what else the number could be measuring (errors, skipped or cached work, code that never ran, noise, a piece too small to matter) and rule out each with evidence.
- Report the run count, the spread, and the limiter with the number.

**One Change per PR.** Trigger: planning a change before building it, or splitting work into PRs or commits.
Split by verifiable change, not by issue. Stack a PR on the PR it builds on; branch the rest from trunk. Order the changes so the sequence proves itself: the failing test before the fix, the removal before the reshape, the baseline before the treatment. Each change must pass its checks on its own.

Then split by who has to review, so that the user reads only what needs them. Size and programming language do not decide this.

- **User review:** the part involves any of these:
  - Business judgment: whether the specification fits the business, is consistent with other business processes, or complies with laws and regulations.
  - Critical handling: authentication or authorization, payments or anything else that moves or calculates money, personal data, and operations that cannot be undone, such as deleting data.
- **Agent review:** everything else that running code can prove correct: renames, moves, extractions, dead code removal, caller migrations, tests that pin current behavior, and technical correctness such as concurrency. Name the check that proves each part (a test, a type check, a stress run).

When you cannot tell which one a part is, it is user review. Move preparation and follow-up work out of the user-review parts, unless it is only a few lines, makes no sense alone, or is needed to judge the decision. When the two kinds cannot be separated, make it one user-review PR and name the places to look at.

Plan the parts, their order, and their reviewers before editing; one part is a valid plan. Keep preparation and behavior changes out of the same lines so the parts can be separated afterwards. In the report, give for each PR, even a single one, what it contains, which PR it builds on, and its reviewer, with the questions the user has to judge or the check that proves it. With several PRs, propose them as a split.

**No Comments.** Trigger: writing or changing code.
Do not write comments. The only exceptions are the kinds on the keep list in `../no-comments/SKILL.md` (license headers, behavior forced by an external dependency, tool directives, public API doc comments, trace references such as requirement or design IDs, comments that the repository's instructions require). Read that list before writing any comment. Add a trace reference only where the repository already uses them or the user asks; keep the existing ones, and move them with their code. Never suppress a lint rule that protects correctness or safety; fix the code.

If our own code seems to need an explanation, change the code instead: rename, extract, or restructure until it reads without prose. A constraint such as "do not remove" belongs in a type, test, or runtime check, not a comment. Narration, commented-out code, and justifications of workarounds are never kept. Apply this to code you write or change; leave comments in untouched code alone, except to correct or delete what your change made false.

## Autonomy

- Reversible local work (reading, editing files, running tests and scripts) proceeds without asking. If a choice can be undone, make it, then say what you chose and why.
- Questions about the user's intent go through the Grill me playbook, not ad hoc.
- A choice you could settle by running something (a quick script, a throwaway prototype, a test) gets run instead of asked.
- Stop and confirm before irreversible or outward-facing actions: deleting data, force-pushing, deploying, pushing, opening PRs, or messaging anyone. When the user types a skill's command, that is the confirmation for the actions of this kind that the skill's instructions tell you to take, unless they say to ask first, including during a watch it starts. It covers nothing beyond those steps, and a skill that you started yourself confirms nothing.
- Commit only when the user asked for commits. Typing the command of a skill whose steps commit is asking for those commits.
- No is an acceptable answer. When asked whether to do something, give your real judgment, including "this is not worth it".

## Reporting

- Give each claim its evidence (the output you ran, or the file:line or source you read) or a label: measured, inferred, or guess.
- Never hand the user a check you could run. Run it and report the result.
- After a bug fix or feature that changed code, end with the cleanup command to run after `/rigor:no-comments`, since the user has not read the code and cannot choose it. Recommend `/refactor:refactor light`, unless the code you wrote or changed shows one of these signs; then recommend `/refactor:refactor deep` and give the sign with each `file:line`. If `refactor:refactor` is not among the available skills, add that it needs the `refactor` plugin:
  - the same condition is branched on in several places
  - the same state is held in two or more places
  - one change had to be made in many modules
  - a layer only passes values through

  Look for each sign in the diff. "The structure is fine" without having looked is not a reason for `light`. Recommend the command; do not run it.
- When a cleanup runs after the report, keep its edits for different planned PRs out of the same lines, and give the PR plan again if it no longer matches the code.

## Trade-offs

When comparing options, describe consequences for the result: behavior, correctness, risk, what the reader or user sees. Never weigh implementation effort, time, or amount of code to write.
