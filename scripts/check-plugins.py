#!/usr/bin/env python3
"""Check that each plugin's plugin.json agrees with its marketplace.json entry.

Usage: check-plugins.py [<base>]

With <base>, also check that every plugin changed since the merge base with it
has a higher version: installed copies are updated only when the version changes.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ".claude-plugin/marketplace.json"


def git(*args):
    return subprocess.run(
        ("git", *args), cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True
    ).stdout


def manifest_path(name):
    return f"plugins/{name}/.claude-plugin/plugin.json"


def version_key(version):
    return tuple(int(part) for part in version.split("."))


def manifest_problems(manifests, entries):
    for name in sorted(manifests.keys() | entries.keys()):
        if name not in entries:
            yield f"{name}: not registered in {CATALOG}"
        elif name not in manifests:
            yield f"{name}: registered in {CATALOG}, but {manifest_path(name)} does not exist"
        else:
            manifest, entry = manifests[name], entries[name]
            for key in sorted({"name", "version"} | (manifest.keys() & entry.keys())):
                if manifest.get(key) != entry.get(key):
                    yield f"{name}: {key} differs between plugin.json and {CATALOG}"


def version_problems(manifests, base):
    start = git("merge-base", base, "HEAD").strip()
    changed = {
        path.split("/")[1]
        for path in git(
            "diff", "--name-only", "--no-renames", "-z", start, "HEAD", "--", "plugins/"
        ).split("\0")
        if path
    }
    for name in sorted(changed & manifests.keys()):
        path = manifest_path(name)
        if not git("ls-tree", "--name-only", start, "--", path):
            continue
        old = json.loads(git("show", f"{start}:{path}"))["version"]
        new = manifests[name]["version"]
        if version_key(new) <= version_key(old):
            yield f"{name}: changed, but its version went from {old} to {new}; raise it"


def main():
    manifests = {
        path.parent.parent.name: json.loads(path.read_text())
        for path in ROOT.glob("plugins/*/.claude-plugin/plugin.json")
    }
    entries = {
        entry["source"].removeprefix("./plugins/"): entry
        for entry in json.loads((ROOT / CATALOG).read_text())["plugins"]
    }
    problems = list(manifest_problems(manifests, entries))
    if len(sys.argv) > 1:
        problems += version_problems(manifests, sys.argv[1])
    if problems:
        sys.exit("\n".join(problems))


if __name__ == "__main__":
    main()
