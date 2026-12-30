# Grill me

Settle what to build by interviewing the user until you share one understanding. Read-only: do not edit files until the user confirms the result.

You arrive here in one of two ways:

- **Direct**: the user asked to pin down or stress-test a plan.
- **Pre-stage**: Bug fix or Feature was matched, but the request leaves open a decision only the user can make. Remember that playbook; you return to it at the end.

## What to ask

Ask only about the user's intent: what to build, how it should behave, what is in and out of scope, where the answer changes what gets built.

- Facts (how the code works today, which library is in use, what a command prints) are yours to find. Read and run things yourself; never ask the user for something you can look up.
- Details that can be changed later at no risk are yours to decide. Do not ask; list them as assumptions in the summary.

## Steps

1. Map the open decisions as a tree: each decision branches into the decisions that depend on it. Look up the facts the tree needs first.
2. Ask in rounds. A round contains every decision whose prerequisites are already settled. A question whose answer depends on another question still open belongs to a later round. Number each question and give your recommended answer, worded so that "yes" accepts it:

   ```text
   **Q1. <title>**: <question, with options when there are several>
   Recommended: <your answer>

   **Q2. <title>**: ...
   Recommended: ...
   ```

   Then wait for the answers.
3. Fold the answers into the tree, recompute which decisions are now askable, and ask the next round. Push back when an answer conflicts with an earlier one or with a fact you found.
4. When no open decision remains, write the agreed result: the decisions, the assumptions you made, and what is out of scope. Ask the user to confirm it.
5. After confirmation, continue with the playbook for the work: the remembered one when you arrived as a pre-stage, otherwise Bug fix, Feature, or Experiment according to the result. Copy its steps into the todo list and use the agreed result as its success criteria. If the result calls for no code change, stop and hand back.

The report must contain the agreed result before any work starts.
