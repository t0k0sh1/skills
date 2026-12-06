# t0k0sh1-skills

A plugin marketplace for Claude Code.

## Layout

```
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
| `clear-output` | A `SessionStart` hook injects output rules into every session (also after `/clear`, resume and compaction): lead with the answer, no preamble or closers, and end work reports with short bullet lists of what was done, the limits or problems, and what comes next. Enabling the plugin turns it on; disable the plugin to turn it off. Derived from [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd) (MIT) |
| `rigor` | `/rigor:rigor` runs work that needs rigor: it matches the task to a playbook (investigation, bug fix, feature), copies the steps into the todo list, and applies a short set of principles (prove it works, fix root causes, attack the premise, smallest change, subtract before you add, no comments). `/rigor:no-comments` removes comments from changed code (or named files), keeping only license headers, external-dependency gotchas, tool directives, public API docs, and issue or spec links, and reshapes code that needed a comment. Both run only when invoked. Derived from [cursor/plugins pstack](https://github.com/cursor/plugins/tree/main/pstack) (MIT) |

## Install with Claude Code

From a terminal:

```bash
# 1. Register this marketplace (first time only)
claude plugin marketplace add t0k0sh1/skills

# 2. Install a plugin
claude plugin install <plugin-name>@t0k0sh1-skills
```

Inside a Claude Code session, the `/plugin` command does the same:

```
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
3. Register the plugin in `.claude-plugin/marketplace.json`. Bump the version in both `plugin.json` and the catalog entry when releasing changes.
