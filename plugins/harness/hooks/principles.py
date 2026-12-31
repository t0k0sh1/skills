#!/usr/bin/env python3
import os
import re
import subprocess
from pathlib import Path

CATALOG = Path(__file__).resolve().with_name("catalog.md")
ADOPTED = Path(".claude/rules/principles.md")
PREAMBLE = re.compile(r"# .*|## Adopted|Earlier entries win over later ones\..*")

DEFAULT_INTRO = (
    "HARNESS PRINCIPLES (injected by the harness plugin). This project has not adopted "
    "its own, so these defaults decide how to work when a request leaves it open, in "
    "every task and without being asked for. The user's instructions, the project's "
    "own rules, and the steps of a skill that the user asked for (by its command, or in "
    "words when you may start that skill) and of the skills it runs, win over them. An "
    "earlier one wins over a later one. One that is about tests, PRs, or measurements does "
    "not apply where the project has none and the task adds none. When one changes a "
    "decision, name it."
)
ADOPTED_NOTE = (
    "HARNESS PRINCIPLES (injected by the harness plugin). This project has adopted its "
    "principles in {path}: read that file if it is not in your context. They decide how "
    "to work when a request leaves it open, in every task and without being asked for. "
    "Only the principles in it are in effect, and an earlier one wins over a later one. "
    "The user's instructions win over them. The steps of a skill that the user asked for "
    "(by its command, or in words when you may start that skill) and of the skills it "
    "runs, win over the entries taken from the harness catalog, but not over the project's "
    "own. When one changes a decision, cite its ID, or its name when it has none."
)


def project_dirs():
    start = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    yield start
    try:
        top = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return
    if top.returncode == 0 and top.stdout.strip():
        yield Path(top.stdout.strip())


def adopted_file():
    for directory in project_dirs():
        path = directory / ADOPTED
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines = filter(None, map(str.strip, text.splitlines()))
        if not all(PREAMBLE.fullmatch(line) for line in lines):
            return path
    return None


def default_rules(catalog):
    section = re.search(r"^## Default\n(.*?)(?=^## |\Z)", catalog, re.MULTILINE | re.DOTALL)
    return re.findall(r"^### (.+)\n\nRule: (.+)$", section.group(1), re.MULTILINE)


def message():
    path = adopted_file()
    if path:
        return ADOPTED_NOTE.format(path=path)
    rules = default_rules(CATALOG.read_text(encoding="utf-8"))
    lines = [f"- **{name}:** {rule[0].upper()}{rule[1:]}" for name, rule in rules]
    return "\n".join([DEFAULT_INTRO, "", *lines])


if __name__ == "__main__":
    print(message())
