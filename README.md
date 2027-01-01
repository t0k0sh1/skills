# t0k0sh1-skills

A marketplace for Claude Code with one plugin, `harness`: working principles that apply to every request, and commands for the larger pieces of work.

## Principles

Ordinary requests follow these without a command:

| Where | What | Applies to |
| --- | --- | --- |
| `.claude/rules/principles.md` of a project | The principles the project has adopted, and its own trade-offs | that project |
| `.claude/rules/goals.md` of a project | How the project's success is measured, with guardrails | that project |
| `plugins/harness/hooks/catalog.md` | The principles a project can choose from; those under **Default** apply where nothing was adopted, an earlier one before a later one | projects without a `principles.md` |
| `plugins/harness/hooks/output.md` | How results, problems, and next steps are reported | every session |

The project files are optional. Once `principles.md` exists, only the principles in it are in effect. A change to the catalog reaches such a project only when you run `/harness:retro principles` there again.

`/harness:retro principles` picks from the catalog and asks about the project's own trade-offs, `/harness:retro goals` sets up the goals, and `/harness:retro` changes both later from corrections and from defects that got past review. It writes only what you approve. The files hold rules without rationale, and `docs/` stays for people. When they are committed, they apply to everyone who uses Claude Code in that repository.

The steps of a playbook, such as reproducing a bug before fixing it, are part of `tackle` and hold whatever a project adopts from the catalog. The steps of any command yield to your instructions, to the repository's own rules, and to the principles that a project wrote for itself.

## Commands

| Command | What it does |
| --- | --- |
| `/harness:tackle <task>` | Investigate, try out, fix, or build, by a playbook. Asks first when your intent is open; `grill me on <plan>` does only that. |
| `/harness:refactor [light\|deep] [scope]` | Clean up (`light`) or restructure (`deep`) without changing behavior. Both also remove comments. |
| `/harness:review-code [base]` | Review your change: `/code-review`, `/security-review` when it applies, both by a subagent on another model than the session's, questions to Codex and Gemini, and the principles in effect. Changes nothing. |
| `/harness:review-pr <url>` | Review a PR as its reviewer: post findings as threads and follow them until they are fixed. |
| `/harness:pr [base]` | Commit, review, fix what the review finds, push, and open a PR, or one per part of an agreed split, with evidence and the risk of merging in its body. Reserves the merge where GitHub [merges by itself](#let-github-merge). |
| `/harness:babysit [number...]` | Run `pr` when there is no PR, and watch it until every finding is closed, CI is green, and it can be merged. Reviews its own fixes before pushing them. Never merges. Where GitHub [merges by itself](#let-github-merge), it ends by updating the default branch and deleting merged local branches. `off` stops the watch. |
| `/harness:babysit all [except number...]` | The same for every open PR of yours, those opened later included, in a worktree of its own, until `off`. |
| `/harness:babysit check [url\|number]` | Judge once whether any PR can be merged, and which parts a human has to look at. Changes nothing. |
| `/harness:merged [local]` | After you merge: update the default branch and delete merged branches, local and on origin. `local` pulls the current branch and leaves origin alone. |
| `/harness:find-bugs [range] [path...]` | Hunt for defects in the whole codebase or a commit range. Never changes code. |
| `/harness:fix-issues [issue...]` | Fix and merge open bug issues unattended, and leave questions on those that need a decision. |
| `/harness:retro` | Turn lessons into a check, a hook, a skill, a project principle or goal, CLAUDE.md, or memory. |

Claude also uses three skills that are not in the command list: `show-me` draws structures and flows, `second-opinion` asks Codex and Gemini to break the change (see below), and `writing-for-agents` is a reference for writing skills and CLAUDE.md.

### Second opinion

`review-code` picks up to three viewpoints that a change puts at risk, such as reruns, migration, or external systems, and asks each model one question per viewpoint: six calls at most, none when no viewpoint applies. Codex needs the `codex` CLI and Gemini the Antigravity CLI `agy`, both signed in; one that is missing or fails is left out.

This sends the diff, and files the models read, to OpenAI and Google, also from the unattended `/harness:fix-issues`. Set these environment variables to change that, for one repository under `env` in its `.claude/settings.json`:

| Variable | Default |
| --- | --- |
| `SECOND_OPINION_MODELS` | `codex,gemini`; `none` turns both off |
| `SECOND_OPINION_CODEX_MODEL` | `gpt-6.3-astra` |
| `SECOND_OPINION_CODEX_EFFORT` | `medium` |
| `SECOND_OPINION_GEMINI_MODEL` | `gemini-4-neon-medium` |

## Workflow

```text
/harness:tackle <task>    do the work
/harness:refactor light   clean up and remove comments (or deep, when tackle recommends it)
/harness:babysit          review and open the PR (with pr), close every finding
/harness:merged           after you merge
```

- To find out whether an idea is worth building, ask `/harness:tackle` that (`/harness:tackle would caching the index make search faster?`). It checks the idea against the project's principles and goals, tries it cheaply, and stops with a verdict. Say to go ahead, and it builds the feature.
- Answer `/harness:babysit` when Claude asks whether to open the work as several PRs: it opens them as proposed, after the review, and watches them all.
- After `/clear`, call `/harness:tackle` again: the clear removes its playbook. The principles are injected again by themselves.
- Try `/harness:fix-issues` on two or three issue numbers first. Its branches, label, and markers on GitHub are named `burndown`, and those of `babysit` and `review-pr` are named `shepherd` and `pr-review`, after the former skills, so that PRs and issues from before the rename are still recognized.

### Develop and look after PRs in separate sessions

- **Developing sessions** end with `/harness:pr`: it reviews the change and opens the PR.
- **One other session** runs `/harness:babysit all` in the main checkout. It repairs CI, answers findings, and resolves conflicts on every open PR of yours. It does not review PRs as a whole. A draft is left alone.

### Let GitHub merge

Without this setup, you merge. With it, GitHub merges a PR once its own rules are met, one at a time, and no agent runs a merge. In the repository's settings:

1. Under **General**, select **Allow auto-merge**.
2. Under **Rules**, add a ruleset for the default branch with:
   - **Require a pull request before merging**, with no required approvals when you work alone, and **Require conversation resolution before merging**.
   - **Require status checks to pass**, with your CI jobs and a status named `reviewed`, and **Require branches to be up to date before merging**. Give each job a unique name: jobs that share one cannot be required one by one.

`pr` and `babysit` set `reviewed` on a commit only after a review saw its code, so every push takes it away. A question to you is an unresolved thread on the PR. After a merge, `babysit` takes the default branch into the next PR only; without a `babysit` or `fix-issues` session, a PR that fell behind waits.

When `/harness:babysit` ends after such a merge, it switches from the merged branch to the default branch, pulls, and deletes merged local branches. It leaves origin alone: select **Automatically delete head branches** under **General**, or run `/harness:merged` when the report names a branch that is left there. It stays on a branch that has new commits or uncommitted changes, or that belongs to other work, and does nothing in a linked worktree. `/harness:babysit all` and `off` never tidy up: run `/harness:merged` in the main checkout.

With the ruleset, nobody pushes to the default branch directly, and a PR opened without `pr` needs `/harness:pr` on its branch, or the `reviewed` status set by hand.

### Parallel bug fixes

To fix several independent bugs yourself, run one session per bug, each in its own worktree: `tackle` and `babysit` run only when you call them, and both may need to ask you questions.

1. Once per repository, add `.claude/worktrees/` to `.gitignore`, and list ignored files that each worktree needs, such as `.env`, in `.worktreeinclude`.
2. For each bug, run `claude -w <bug-name>` from the main checkout, and follow the workflow.
3. After you merge a PR, `/exit` its session and choose to remove the worktree. This also deletes uncommitted changes and ignored files in it.
4. When all are merged, run `/harness:merged` in the main checkout. It refuses to run in a worktree; `/harness:merged local` works in either.

Worktrees isolate files only: give each session its own ports and databases. Fix bugs that touch the same code one after another.

## Install

```bash
claude plugin marketplace add t0k0sh1/skills
claude plugin install harness@t0k0sh1-skills
```

Open a new session afterwards. To develop against a local checkout, add its path in place of `t0k0sh1/skills`. To try it for one session without installing, run `claude --plugin-dir <checkout>/plugins/harness`.

To update:

```bash
claude plugin marketplace update t0k0sh1-skills
claude plugin update harness@t0k0sh1-skills
```

With one of the former plugins installed (`rigor`, `shepherd`, and the others), `claude plugin marketplace update t0k0sh1-skills` replaces them with `harness` in your settings, through `renames` in `marketplace.json`. Run `claude plugin install harness@t0k0sh1-skills` afterwards to install it.

## Changing the plugin

Every PR that changes the plugin bumps its version in both `plugins/harness/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`. CI checks this; to check your commits locally, run `scripts/check-plugins.py origin/main`.

## Sources

Parts are derived from [cursor/plugins pstack](https://github.com/cursor/plugins/tree/main/pstack), [mattpocock/skills](https://github.com/mattpocock/skills), [humanlayer/skills](https://github.com/humanlayer/skills), and [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd), all MIT. `plugins/harness/LICENSE` says which.
