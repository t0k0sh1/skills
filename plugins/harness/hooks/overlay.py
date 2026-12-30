#!/usr/bin/env python3
import hashlib
import json
import os
import sys
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
OVERLAY_DIR = CONFIG_DIR / "retro" / "overlays"
INSTALLED = CONFIG_DIR / "plugins" / "installed_plugins.json"


def split_frontmatter(text):
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end == -1:
        return {}, text
    meta = {}
    for line in text[4:end].splitlines():
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip()] = value.strip()
    return meta, text[end + 4 :].lstrip("\n")


def installs():
    try:
        plugins = json.loads(INSTALLED.read_text())["plugins"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    found = {}
    for key, entries in plugins.items():
        name = key.partition("@")[0]
        for entry in entries:
            if entry.get("installPath"):
                found.setdefault(name, []).append(
                    (entry.get("version", ""), Path(entry["installPath"]))
                )
    return found


def skill_file(install_path, skill):
    for path in sorted(install_path.rglob("SKILL.md")):
        if path.parent.name == skill or split_frontmatter(path.read_text())[0].get("name") == skill:
            return path
    return None


def targets(plugin, skill, found):
    result = []
    for version, install_path in found.get(plugin, []):
        path = skill_file(install_path, skill)
        if path:
            result.append((version, hashlib.sha256(path.read_bytes()).hexdigest()))
    return result


def overlay_status(plugin, skill, meta, found):
    if found is None:
        return "unknown: cannot read installed plugin versions"
    if plugin not in found:
        return "orphaned: plugin not installed"
    current = targets(plugin, skill, found)
    if not current:
        return "orphaned: skill not found in the installed plugin"
    if not meta.get("sha256"):
        return "stale: not stamped"
    if all(sha != meta["sha256"] for _, sha in current):
        versions = ", ".join(sorted({version for version, _ in current}))
        based_on = meta.get("based_on") or "an unknown version"
        return f"stale: skill changed since {based_on} (installed {versions})"
    return None


def inject():
    event = json.load(sys.stdin)
    name = (event.get("tool_input") or {}).get("skill") or event.get("command_name") or ""
    plugin, sep, skill = name.partition(":")
    if not sep:
        return
    path = OVERLAY_DIR / plugin / f"{skill}.md"
    if not path.is_file():
        return
    meta, body = split_frontmatter(path.read_text())
    status = overlay_status(plugin, skill, meta, installs())
    lines = [
        (
            f"RETRO OVERLAY for {name} ({path}). It amends the skill above; "
            "where they conflict, follow the overlay."
        ),
    ]
    if status:
        lines.append(
            f"This overlay is {status}. Tell the user to review it with /harness:retro overlays."
        )
    lines.append("")
    lines.append(body)
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": event.get("hook_event_name", ""),
                    "additionalContext": "\n".join(lines),
                }
            }
        )
    )


def check(quiet):
    if not OVERLAY_DIR.is_dir():
        return
    found = installs()
    rows = []
    for path in sorted(OVERLAY_DIR.glob("*/*.md")):
        meta, _ = split_frontmatter(path.read_text())
        plugin, skill = path.parent.name, path.stem
        status = overlay_status(plugin, skill, meta, found)
        if status or not quiet:
            rows.append(f"- {plugin}:{skill} ({path}): {status or 'current'}")
    if not rows:
        return
    if quiet:
        print(
            "RETRO: some skill overlays need review. "
            "Tell the user once, briefly, to run /harness:retro overlays."
        )
    print("\n".join(rows))


def stamp(name):
    plugin, sep, skill = name.partition(":")
    if not sep:
        sys.exit(f"expected <plugin>:<skill>, got {name}")
    path = OVERLAY_DIR / plugin / f"{skill}.md"
    if not path.is_file():
        sys.exit(f"no overlay at {path}")
    found = installs() or {}
    current = targets(plugin, skill, found)
    if not current:
        sys.exit(f"{name}: skill not found in any installed plugin")
    version, sha = current[0]
    _, body = split_frontmatter(path.read_text())
    path.write_text(f"---\nbased_on: {version}\nsha256: {sha}\n---\n\n{body}")
    print(f"stamped {path}: based_on {version}, sha256 {sha[:12]}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "inject":
        inject()
    elif mode == "check":
        check(quiet="--quiet" in sys.argv)
    elif mode == "stamp" and len(sys.argv) > 2:
        stamp(sys.argv[2])
    else:
        sys.exit("usage: overlay.py inject | check [--quiet] | stamp <plugin>:<skill>")
