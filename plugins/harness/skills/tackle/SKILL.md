---
name: tackle
description: Take on a task by its playbook - investigation, experiment, bug fix, feature, or grill me - with questions first when your intent is open.
argument-hint: "<task>"
disable-model-invocation: true
---

# Tackle

Playbooks live in `playbooks/` next to this file. Resolve that path from this file's location.

## Start

1. Restate the user's goal and the smallest change that meets it in one or two sentences, then proceed. For an investigation or an experiment, the first step of its playbook replaces this one.
2. Match the task to one playbook and read it in full:
   - **Investigation** (`playbooks/investigation.md`): a read-only question. How does X work, why is Y like this, are we sure.
   - **Experiment** (`playbooks/experiment.md`): whether an idea is worth doing. Would X make Y better, is it worth it, try whether. The effect is uncertain, and running something can show it.
   - **Bug fix** (`playbooks/bug-fix.md`): a defect to reproduce, root-cause, and fix.
   - **Feature** (`playbooks/feature.md`): new or changed behavior.
   - **Grill me** (`playbooks/grill-me.md`): the user wants to pin down or stress-test what to build before any work.
3. If you matched Bug fix or Feature and the request leaves open a decision only the user can make (what to build, how it should behave, what is in scope) and the answer would change what gets built, run Grill me first as a pre-stage. Facts you can look up and details that can safely change later do not count.
4. State the playbook you chose in one line, then copy its steps into your todo/task tool as the first items, verbatim, before any other work. If no such tool is available, follow the steps in order without mentioning it.
5. If no playbook fits, say so in one line, then apply the principles without one.

## Principles

The principles in effect are the ones in the project's `.claude/rules/principles.md`, or the ones under **Default** in the catalog when the project has no such file. Once the playbook is chosen, read `../../hooks/catalog.md` (from this file's directory): for each principle in effect that has an entry there, the entry says how to carry it out. An entry that is not in effect does not apply. Where the project's wording differs from the catalog, the project's wins. The steps of a playbook hold whichever principles of the catalog are in effect, but yield to a principle of the project's own.

In the final report, name each principle that changed a decision and the specific choice it changed, with its ID when it has one. Leave out principles that changed nothing, and steps the playbook required anyway. When a decision had to go to the user, no principle covered it, and the same kind of decision will come up again, name it in one line as a candidate for `/harness:retro`.

## Autonomy

- Reversible local work (reading, editing files, running tests and scripts) proceeds without asking. If a choice can be undone, make it, then say what you chose and why.
- Questions about the user's intent go through the Grill me playbook, not ad hoc.
- A choice you could settle by running something (a quick script, a throwaway prototype, a test) gets run instead of asked.
- Stop and confirm before irreversible or outward-facing actions: deleting data, force-pushing, deploying, pushing, opening PRs, or messaging anyone. When the user asks for a skill (by its command, or in words when you may start that skill), that is the confirmation for the actions of this kind that the skill's instructions tell you to take, unless they say to ask first, including during a watch it starts. It covers nothing beyond those steps, and a skill that you started unasked confirms nothing. Neither does a request in words for what a skill does that only its command can start.
- Commit only when the user asked for commits. Asking for a skill whose steps commit (by its command, or in words when you may start that skill) is asking for those commits.
- No is an acceptable answer. When asked whether to do something, give your real judgment, including "this is not worth it".

## Reporting

- Give each claim its evidence (the output you ran, or the file:line or source you read) or a label: measured, inferred, or guess.
- Never hand the user a check you could run. Run it and report the result.
- After a bug fix or feature that changed code, end with the cleanup command to run next, since the user has not read the code and cannot choose it. Recommend `/harness:refactor light`, unless the code you wrote or changed shows one of these signs; then recommend `/harness:refactor deep` and give the sign with each `file:line`:
  - the same condition is branched on in several places
  - the same state is held in two or more places
  - one change had to be made in many modules
  - a layer only passes values through

  Look for each sign in the diff. "The structure is fine" without having looked is not a reason for `light`. Recommend the command; do not run it.
- When a cleanup runs after the report, keep its edits for different planned PRs out of the same lines, and give the PR plan again if it no longer matches the code.

## Trade-offs

When comparing options, describe consequences for the result: behavior, correctness, risk, what the reader or user sees. Never weigh implementation effort, time, or amount of code to write.
