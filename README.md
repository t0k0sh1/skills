# t0k0sh1-skills

A plugin marketplace for Claude Code.

## Layout

```text
.
├── .claude-plugin/
│   └── marketplace.json      # marketplace catalog
├── plugins/
│   └── example-plugin/       # one directory per plugin
│       ├── .claude-plugin/
│       │   └── plugin.json   # plugin metadata
│       ├── skills/           # <name>/SKILL.md
│       ├── agents/           # subagents (*.md)
│       ├── hooks/            # hooks.json and files it uses
│       └── output-styles/    # output styles (*.md)
└── README.md
```

## Plugins

| Name | What it does |
| --- | --- |
| `clear-output` | A `SessionStart` hook injects output rules into every session (also after `/clear`, resume and compaction): report what was done, then what is wrong or unverified, then what comes next, without mixing them, and cut process narrative, unchanged or fine-checked details, and caveats that change nothing. Enabling the plugin turns it on; disable the plugin to turn it off. Derived from [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd) (MIT) |
| `rigor` | `/rigor:rigor` runs work that needs rigor: it matches the task to a playbook (investigation, bug fix, feature, grill me), interviews you first when a bug fix or feature leaves your intent open, restates an investigation's question and waits for your confirmation before reading code, copies the steps into the todo list, and applies a short set of principles (prove it works, fix root causes, attack the premise, smallest change, subtract before you add, migrate callers then delete, test behavior not implementation, derive cases from the requirement, explain the number, one change per PR, no comments), and gives each claim in its replies evidence or a measured, inferred, or guess label. Before building a bug fix or feature, it plans the PRs so that what you have to review (business fit, consistency with other processes, legal compliance, auth, money, personal data, irreversible operations) is apart from what an agent review and a passing check can settle. Its report ends with the cleanup command to run next, `/refactor:refactor light` or `/refactor:refactor deep`, and the signs in the code behind a `deep` recommendation. `/rigor:no-comments` removes comments from changed code (or named files), along with statements in unchanged comments that the change made false, keeping only license headers, external-dependency gotchas, tool directives, public API docs, trace references (requirement, design, spec, or issue IDs and links, bare IDs included), and comments that the repository's instructions require, and reshapes code that needed a comment. Both run only when invoked. Derived from [cursor/plugins pstack](https://github.com/cursor/plugins/tree/main/pstack) and [mattpocock/skills](https://github.com/mattpocock/skills) grilling (MIT) |
| `retro` | `/retro:retro` gathers durable lessons from the conversation, auto memory, overlays that need review, and defects that got past review (reverts, bug fixes, and closed bug issues of the last 90 days, ten per run, asking which step should have caught each one and what it lacked; `escapes 10` goes on after the first ten), and places each on the highest rung that can hold it: a check (lint, test, CI), a hook or permission, a skill (your own source, or an overlay on another plugin's skill), CLAUDE.md, or memory. It proposes first and writes only the rows you approve; a memory promoted to a higher rung is deleted. An overlay lives at `~/.claude/retro/overlays/<plugin>/<skill>.md` and amends that skill without forking it: hooks inject it right after the skill whenever it runs (typed or called by Claude), and at startup flag overlays whose target skill has changed since they were written. Requires `python3`. Derived from [cursor/plugins pstack](https://github.com/cursor/plugins/tree/main/pstack) reflect and correct (MIT) |
| `shepherd` | `/shepherd:shepherd [pr...]` runs `/code-review` (`high origin/<base>...HEAD`) and, when the change touches auth, secrets, external input, new network entry points, or dependencies, `/security-review`, and, when the `codex-review` plugin is installed, that skill beside them; then commits, pushes, opens the GitHub PR (with a body from `create-pr` when that plugin is installed), and watches it on a self-paced `/loop`. If a split into several PRs was proposed or agreed in the conversation, invoking it approves that split: it reviews the whole change, then opens one PR per part, stacked where a part builds on another, and watches them all in one loop, rebasing stacked PRs as their parents change or merge. Each PR title starts with its issue: `[#12]` when merging it closes the issue, `[#12 1/3]` for one of several PRs in merge order (the last one closes it), `[#12 partial]` when work on the issue is left. When the conversation says who has to review a PR, its body states that, with the questions for you or the check that proves the change. It reads findings from all three places reviewers write (review threads, review bodies, plain PR comments) from people and any bot, CodeRabbit included. A finding about the PR is fixed in the PR, along with every other instance of the same fault in the change; a valid finding outside it is put to you as fix-here or open-an-issue when there is evidence of real harm or it may be a vulnerability, and is otherwise only recorded on the PR as out of scope; a wrong one is answered with evidence. Every finding ends replied to and resolved (or acknowledged, where GitHub has no resolve). When findings still call for fixes after three rounds of them on a PR, it stops fixing, says what the findings share, and asks you whether to change the approach, go on, or leave them. Passes never wait inside the session and the watch adds no edit restrictions, so you can answer or ask for changes at any time. Conflicts are rebased and pushed with `--force-with-lease`. It stops when two passes five minutes apart both find every finding closed, CI finished green, and the PR mergeable; if only an approving review is missing, it says so and keeps watching hourly. `/shepherd:shepherd off` stops the watch in that session at any time and lists what is left on each PR. It never merges. Requires `gh` and `python3`. Derived from [cursor/plugins pstack](https://github.com/cursor/plugins/tree/main/pstack) babysit and opening-a-pr (MIT) |
| `codex-review` | `/codex-review:codex-review [base-ref]` asks Codex for a second opinion beside `/code-review`, without repeating it: Codex gets one or two named invariants and looks for a sequence of events that breaks them. It runs only when the change alters concurrency, partial-failure handling, persistence or compatibility, or a state machine, and the invariant at risk can be written in one sentence; any other change is skipped with a one-line reason. Uncommitted changes are included. Each finding is checked against the code, and an empty result is not taken as evidence that the change is safe. Installing it is what turns it on in `shepherd`; without it, `shepherd` works as before. It sends the change to Codex. Requires the [`codex@openai-codex`](https://github.com/openai/codex-plugin-cc) plugin, logged in, and `node`; when they are missing it says so and `shepherd` goes on |
| `bughunt` | `/bughunt:bughunt [<from>..<to>] [path...]` hunts for defects without changing code. Called with no arguments, it asks whether to hunt in the whole codebase or in a commit range, and for a range offers starting commits (the merge base with the default branch, the latest tag, `HEAD~10`) or takes one you type. With no range it covers the whole codebase (or the given paths): it inventories tracked files, drops generated and vendored ones, and identifies regions sized for one agent each, with their entry points, external boundaries, and concurrency. With `<from>..<to>` it covers that diff plus the callers, callees, and shared state it touches, reads the tree at `<to>` (through a temporary worktree when `HEAD` is elsewhere), and tags each finding as introduced or pre-existing. Six lenses, each with its own tracing method: functional, security, performance, resource leaks, concurrency, and error handling with data integrity; lenses that apply to nothing are skipped. On a scope larger than about 20 files it uses subagents. In codebase mode, one per region (at most 6 at a time) applies the functional, performance, leak, and error-handling lenses and maps its region's inputs, sinks, shared state, and locks; then one security and one concurrency subagent trace across regions through the merged map. In range mode, one subagent per applicable lens runs in parallel. Every candidate is verified against the code (reproduced when cheap) and labeled confirmed or plausible, or dropped; the report lists findings by severity with a failure scenario and evidence, then what each lens covered and skipped. It then asks, per finding, whether to file an issue, fix it now, or do nothing. For an issue it checks for duplicates, drafts it in English, warns before disclosing a security finding in a repository that is not private, and creates it only after you approve the draft. For a fix it gives you the `/rigor:rigor` command to run and changes nothing itself. Unlike `/code-review` and `/security-review`, it takes any commit range or the whole codebase and covers more lenses. |
| `refactor` | `/refactor:refactor [light\|deep] [path\|symbol\|<from>..<to>\|#<pr>]` cleans up or restructures code without changing its behavior. With no scope it works on the diff against the default branch (uncommitted files included); it also takes a commit range, a PR whose branch is checked out, or a path or symbol of existing code. `light` replaces `/simplify`: it looks through four lenses (reuse, simplification, efficiency, altitude), stays within the present modules and types, applies the changes without asking, and checks them with the project's existing tests; it also edits code that no test covers, where reading shows the same behavior, and lists those edits. `deep`, the default, adds three lenses (layers, state, domain shape), names the target shape, waits for your approval before editing existing code (a diff is edited without asking), and first pins the current behavior with tests that it has seen fail; code that cannot be pinned is left alone. Both make one checked unit at a time, revert a unit that removes no branch, layer, copy, state, or wasted work, add no comments, report bugs without fixing them, and commit nothing. Claude can also start it when you ask for a cleanup or a refactoring in other words. Derived from [cursor/plugins pstack](https://github.com/cursor/plugins/tree/main/pstack) refactoring playbook and principles (MIT) |
| `pr-review` | `/pr-review:pr-review <pr-url>` reviews a GitHub PR as its reviewer, from any directory: it reads the code in a temporary clone and asks whether the PR does what it set out to do. It lists the requirements from the PR and its linked issues and checks each one in the code, looks for cases the change should handle and does not (inputs and state, partial failure, missed callers, compatibility, permission checks), uses `/code-review` for candidates of wrong results, and compares what documents say (CHANGELOG, docs, README, ADRs, CLI help, API and tool descriptions) with what the code does: statements the PR adds or changes, existing statements it makes wrong, and changes the repository's convention says to record. A document finding has to show the statement, the behavior that contradicts it, and what goes wrong for a reader who believes it (a change left unrecorded against a written rule of the repository needs only the rule and the change); which side to change is left to the author. Security beyond permission checks, performance, style and wording, design, code comments (except the source of CLI help and API or tool descriptions), tests, and older problems are out of scope. It posts the findings it has verified, without asking you first, as review threads in one review, and reports them to you with links. Then it watches the PR on a self-paced `/loop`: after a push or a reply it judges each finding on the new code, not on the author's word. A fixed finding is confirmed and resolved, one that still holds gets a follow-up comment, and one the author refutes with evidence is withdrawn; deferrals and standing disagreements are put to you. Reviews converge: each finding carries a fixed condition for being resolved, a thread gets at most two follow-ups before you are asked, a later run reviews only what changed since the last one, including where changes taken in from the base branch conflict with the PR (if the last one did not check documents, you are asked once whether to review the whole PR again), and a problem the first round missed is shown to you once, not posted unless you ask, and kept in a local record under `~/.claude/pr-review/` so that it is not raised again. It touches only the threads it opened. If the session ends, the same command resumes the watch. It stops when every finding is closed, the PR is merged or closed, or seven days have passed. It never pushes, approves, requests changes, or merges, and it does not run the PR's code. Requires `gh` and `python3` |
| `merge-check` | `/merge-check:merge-check <pr-url>` judges once, from any directory, whether a GitHub PR can be merged. It requires that every review finding except nits is resolved and that CI is all green (every check on the head commit, not only the required ones), and also that the PR is not a draft, has no conflict, has no standing change request, and is not blocked by a branch rule. A finding is a nit only when its own reviewer marked it as one; when in doubt it blocks. The answer is mergeable, not mergeable, or undecided (checks still pending, no CI result at all, or an open finding in a review body or plain comment, which GitHub cannot resolve), with each blocker and its link; unresolved nits and skipped checks are listed apart. Separately from that answer, it reads the diff and says whether an AI review is enough or which parts a human has to look at. Changes to auth, money, personal data, or irreversible operations always need a human; so do open questions about business fit, consistency with other processes, legal compliance, intent, a risk someone must accept, facts outside the repository, and disputes. Each comes as a question with its `file:line`. It also says whether an AI review of the current head is visible on the PR. Read-only: it never comments, resolves, approves, or merges. Requires `gh` and `python3` |
| `burndown` | `/burndown:burndown [issue or range... \| search query \| status \| drain \| off \| resume] [fast] [workers=N]` works through the open bug issues of a GitHub repository without asking you anything until it has ended, on a self-paced `/loop`. **It merges into the default branch**: invoking it approves that for the issues in the queue. Up to three worker subagents at a time, or as many as `workers=N` says, take one issue each in a worktree of their own (`.claude/worktrees/burndown-1` and up); use `workers=1` when the repository's checks cannot run twice on one machine. A worker reproduces the bug, and fixes it when the correct behavior is settled by a source (documentation, spec, test, sibling implementation, your answer), nobody who uses the software correctly has to change anything, no setting, dependency, or public API is added, and a check proves the fix. The area does not matter, so fixes in authentication or in code that can lose data are merged too; the report lists them first, with what to check before a release. Otherwise it posts numbered questions with options and a recommendation on the issue, adds the label `burndown:needs-answer`, and goes on. When the run has ended, it asks you these questions in the session, posts your answers on the issues from your account, and offers to start on them; or answer in a comment and run it again. Before opening a PR, the worker removes comments by the same keep list as `/rigor:no-comments`, runs `/code-review`, again after fixes that change code (three times at most), runs `/security-review` when the change touches security, and runs `codex-review` when that plugin is installed, which sends the change to Codex if it alters concurrency, partial-failure handling, persistence, or a state machine. It does not run `/refactor:refactor`. A PR is merged (squash, pinned to the judged commit) only when every review finding is closed, every check is green and has been for five minutes, and the default branch has not changed the same source files since; if the default branch turns red because of a merge, that merge is reverted. Workflows that run on a schedule are not counted in that: their failures are only named in the report, even when a merge caused them. Open PRs, counting those that wait for you, and issues in work are together at most twice the number of workers, and never limited to fewer than three. Nothing is merged while the default branch's CI is running, unless you add `fast`: then every PR that is ready is merged at once. A PR's own CI must be green in both modes. With `fast`, several merges can be on the default branch before its CI reports a failure; merging stops then, a worker looks for the merge at fault, and when it cannot be told apart, all merges since the last green commit are reverted. Do not use it where every push to the default branch is deployed, unless you accept that. It never merges a PR that it did not open itself, or one that somebody else has pushed to. It does not work with a merge queue. A PR is not tested again on top of unrelated changes that reached the default branch in the meantime, and a review that arrives in the seconds between the last look and the merge is missed; enforce up-to-date branches and resolved conversations in the repository's rules if that matters. It leaves alone issues that have an open PR or a local branch or worktree with their number in the name, and issues opened by people who cannot push to the repository. A range of issue numbers is written `2661-` (from #2661 up), `-2661` (up to #2661), or `2661-2700`. Without arguments, issues that people open during the run join it; issues that it files itself wait for the next run, and once it has ended, new issues need a new call. `off` stops at once and leaves the issues in work, the open PRs, and a merge whose CI is still running as they are; `drain` starts no further issue, finishes those, and then stops by itself; `resume` after a drain goes on draining, and any other start takes issues from the queue again. Progress is kept in `.git/burndown/run.md`, so the same command resumes after the session ends (`resume` if it ended less than two hours ago without `off`; it keeps the scope of that run). Requires `gh` and `python3`. Parts are derived from [cursor/plugins pstack](https://github.com/cursor/plugins/tree/main/pstack) (MIT) |
| `i-merge-it` | `/i-merge-it:i-merge-it` is how you tell Claude that you merged the PR. Without asking, it fetches, switches to the default branch, fast-forwards it, and deletes the merged branches, local and on `origin`. A branch is deleted when its tip is in a merged PR, so squash and rebase merges count, or, for a local branch that is not on `origin`, when it had commits and the default branch contains them. On `origin` it deletes only branches whose PR you opened or merged. It keeps, and lists with the reason, branches with an open PR, with commits their merged PR does not have, whose PR went into a branch that is gone and never reached the default branch, that look long-lived (protected, named like `develop` or `release/*`, merged more than once, or targeted by other PRs), without commits yet, or checked out in a worktree. Deleted branches are reported with their SHA so you can restore them. Uncommitted changes and ignored files are never overwritten; it reports the conflict instead. In a fork it updates from `origin` and says when the fork is behind its parent. In a linked worktree it stops without changing anything. `/i-merge-it:prune-local` pulls the current branch, fast-forward only, then deletes only the merged local branches, by the same rules, for clearing up several merges at once. It changes nothing on `origin`, does not switch branches, and keeps branches checked out in any worktree. Requires `gh` and `python3` |
| `show-me` | `/show-me:show-me [topic]` draws the smallest text visual that makes a point clear: pseudocode, a call tree, a component tree, a file tree, a diff over the shape of a change, or Mermaid where it renders (not in a terminal reply). With no topic it takes the point under discussion. Claude also uses it on its own when an explanation would make the reader rebuild a structure, a flow, or a change from prose, and other skills can call it. Derived from [humanlayer/skills](https://github.com/humanlayer/skills) (`show-me`), without its HTML artifacts. |
| `create-pr` | `/create-pr:create-pr [base]` opens a GitHub PR for the current work. It creates a branch when you are on the default branch, commits what belongs to the work, runs the checks that the repository documents, pushes, and creates the PR. The body has a summary, evidence from before and after the change, and the danger of merging: whether a revert restores the former state, and who is affected if the change is wrong. A repository's PR template keeps its headings. The summary's visual comes from `show-me` when that plugin is installed. Claude also uses it when you ask for a PR in other words. `/create-pr:create-pr body <base-ref>` only writes the body to a file; `shepherd` uses that when this plugin is installed, and writes the body itself without it. If the branch already has an open PR, it asks before it pushes there and updates the body. When a split into several PRs was proposed or agreed in the conversation, it opens one PR per part. It never merges, force-pushes, reviews, or watches. Requires `gh`. Derived from [mattpocock/skills](https://github.com/mattpocock/skills) (`pr`) (MIT) |
| `writing-for-agents` | `/writing-for-agents:writing-for-agents` is a reference for documents that an agent reads: skills, `AGENTS.md`, `CLAUDE.md`, and docs that these point to. It covers wording the pointers that decide when a document is read (a skill's description is one), placing steps and reference material, checkable completion criteria, when to split a document, and pruning lines that change nothing. Claude uses it on its own when it creates or edits such a document. Copied from [mattpocock/skills](https://github.com/mattpocock/skills) 1.3.2 (MIT), with a heading added and the advice on weak words changed. `mattpocock-skills` contains the same skill, and a single skill of a plugin cannot be disabled, so with both plugins enabled Claude sees it twice |

## Workflow

`rigor` is the entry point for doing the work. Claude Code's built-in commands handle finishing it, and `shepherd` takes it through review to a mergeable PR. For a feature or bug fix:

```text
/rigor:rigor <task>     do the work, following the playbook
/rigor:no-comments      remove comments, reshape code that needed one
/refactor:refactor light
                        apply reuse, simplification, and efficiency cleanups
                        (or deep, when rigor's report recommends it)
/shepherd:shepherd      review, commit, push, open the PR, close every finding
/i-merge-it:i-merge-it  after you merge: back to main, delete the merged branches
```

Why this order:

- `/rigor:no-comments` runs before `/refactor:refactor` because it can extract functions or constants to replace a comment; `/refactor:refactor` then trims any extraction that went too far.
- `/shepherd:shepherd` comes last because it commits and pushes, and its `/code-review` and `/security-review` should see the final code.

Other situations:

| Situation | Use |
| --- | --- |
| A question, no change | `/rigor:rigor` alone (investigation playbook). Skip the finishing steps. |
| Pin down what to build before any work | `/rigor:rigor grill me on <plan>`. Bug fix and feature also start with these questions on their own when your intent is unclear. |
| Choose an approach before building | `/rigor:rigor` as an investigation, then call it again for the feature. For a large feature, agree on the design in plan mode first. |
| Look for defects in the whole codebase, or in recent commits | `/bughunt:bughunt` and choose the scope, or pass it: `/bughunt:bughunt .` (codebase) or `/bughunt:bughunt <from>..<to>` (a range). It never changes code. For each finding, choose to file an issue, fix it now (it gives you the `/rigor:rigor` command to run), or do nothing. |
| Many open bug issues, more than you can take through the workflow one by one | `/burndown:burndown`, in a session on the model you want the fixes made with. Try it on two or three issue numbers first. It merges what needs no decision and leaves questions on the rest. |
| Make code easier to read without changing what it does | `/refactor:refactor light` for a quick cleanup of the current diff, `/refactor:refactor deep` to restructure it. Add a path or symbol for existing code. |
| Claude asks whether to open the work as several PRs | Answer with `/shepherd:shepherd` instead of `y`: it opens the PRs as proposed, after the review, and watches them all. |
| Open a PR without a review or a watch | Ask for a PR, or `/create-pr:create-pr`. `/shepherd:shepherd <pr>` can take it from there. |
| One or more PRs already exist | `/shepherd:shepherd <pr>...`: it reviews each branch again, then watches the PRs. |
| Stop watching the PRs | `/shepherd:shepherd off`, in the session that runs the watch |
| Review someone else's PR and follow it until your findings are fixed | `/pr-review:pr-review <pr-url>`. `shepherd` is the author's side of the same exchange. |
| Decide whether a PR can be merged now, and whether a human has to look at it | `/merge-check:merge-check <pr-url>`. It looks once and changes nothing; `shepherd` is what gets a PR there. |
| Pull the current branch and clear out merged local branches, without touching `origin` or switching branches | `/i-merge-it:prune-local`, at any time |
| See how something works, or what a change does to its structure | `/show-me:show-me <topic>`, at any time |
| Long or unattended work | Combine with `/loop`. |
| After `/clear` | Call `/rigor:rigor` again; the clear removes its instructions. |

Avoid running another bug-fix or TDD skill in the same session as `/rigor:rigor`: their steps compete with the playbook's.

### Parallel bug fixes

To fix several independent bugs at once, run one Claude Code session per bug, each in its own worktree. Subagents do not fit here: `rigor` and `shepherd` run only when you invoke them, and both may need to ask you questions.

1. Once per repository, add `.claude/worktrees/` to `.gitignore`. List ignored files that each worktree needs, such as `.env`, in `.worktreeinclude`.
2. In a separate terminal for each bug, run `claude -w <bug-name>` from the main checkout.
3. In each session, install the dependencies, then follow the workflow above from `/rigor:rigor <bug>` to `/shepherd:shepherd`.
4. After you merge a PR, `/exit` its session and choose to remove the worktree. This deletes the worktree and its local branch, along with any uncommitted changes and ignored files in it.
5. When all are merged, start `claude` in the main checkout and run `/i-merge-it:i-merge-it` once to update the default branch and delete the merged branches, or `/i-merge-it:prune-local` to delete only local ones.

- `/i-merge-it:i-merge-it` refuses to run inside a worktree and changes nothing; run it in the main checkout. `/i-merge-it:prune-local` does not switch branches, so it works in either.
- Worktrees isolate files only. Give each session its own ports, databases, and containers if they run at the same time.
- Fix bugs that touch the same code, or may share a root cause, one after another in a single session.

## Install with Claude Code

From a terminal:

```bash
# 1. Register this marketplace (first time only)
claude plugin marketplace add t0k0sh1/skills

# 2. Install a plugin
claude plugin install <plugin-name>@t0k0sh1-skills
```

Inside a Claude Code session, the `/plugin` command does the same:

```text
/plugin marketplace add t0k0sh1/skills
/plugin install <plugin-name>@t0k0sh1-skills
```

After installing, restart Claude Code or open a new session for the plugin to take effect. `claude plugin list` shows what is installed.

To develop against a local checkout instead, add its path in place of `t0k0sh1/skills`
(`claude plugin marketplace add /path/to/skills`).

### Getting updates

Changes pushed to this repository do not reach installed plugins automatically. Pull them in with:

```bash
claude plugin marketplace update t0k0sh1-skills
claude plugin update <plugin-name>
```

## Uninstall from Claude Code

```bash
# Remove a plugin
claude plugin uninstall <plugin-name>
```

To pause a plugin without removing it, disable it:

```bash
claude plugin disable <plugin-name>
claude plugin enable <plugin-name>    # re-enable
```

To remove the marketplace registration itself:

```bash
claude plugin marketplace remove t0k0sh1-skills
```

All of these also work inside a session through `/plugin`, for example `/plugin uninstall <plugin-name>`.

## Adding a plugin

1. Create `plugins/<plugin-name>/.claude-plugin/plugin.json`.
2. Add skills (`skills/<skill-name>/SKILL.md`), agents, hooks, or output styles under the plugin directory.
3. Register the plugin in `.claude-plugin/marketplace.json`. Every PR that changes a plugin bumps its version in both `plugin.json` and the catalog entry. CI checks this; to check your commits locally, run `scripts/check-plugins.py origin/main`.
