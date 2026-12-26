#!/bin/sh
# PostToolUse hook: fix the edited Markdown file, and report to Claude what
# cannot be fixed automatically (exit 2 sends stderr to Claude).

file=$(jq -r '.tool_input.file_path // empty') || exit 0
case "$file" in
  "$CLAUDE_PROJECT_DIR"/*.md) ;;
  *) exit 0 ;;
esac
[ -f "$file" ] || exit 0
command -v markdownlint-cli2 >/dev/null 2>&1 || exit 0

cd "$CLAUDE_PROJECT_DIR" || exit 0
# --no-globs: ignore the globs in the config file, which cover every file.
# The leading colon makes the path literal instead of a glob.
output=$(markdownlint-cli2 --fix --no-globs ":${file#"$CLAUDE_PROJECT_DIR"/}" 2>&1) && exit 0
printf '%s\n' "$output" >&2
exit 2
