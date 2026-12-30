#!/usr/bin/env python3
"""List the sentences a pull request adds to documents, and check their verdicts.

Usage:
  statements.py list  --tree DIR --base REV [--since SHA] --out FILE
  statements.py check --tree DIR --base REV [--since SHA] --file FILE

`list` writes one row per sentence that the head has and the merge base with
REV does not (nor SHA, in a later round), from document files and from string
literals in source files. The reviewer fills in each row. `check` reports every
row that is missing, was changed, or lacks what its verdict needs, and exits
with 1 until none is left.
"""

import argparse
import html
import json
import re
import subprocess
import sys
from pathlib import Path

DOCUMENTS = {".md", ".mdx", ".markdown", ".html", ".htm", ".rst", ".adoc", ".txt"}
SOURCES = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".go",
    ".java",
    ".js",
    ".jsx",
    ".json",
    ".kt",
    ".php",
    ".proto",
    ".py",
    ".rb",
    ".rs",
    ".scala",
    ".sh",
    ".swift",
    ".toml",
    ".ts",
    ".tsx",
    ".yaml",
    ".yml",
}
TESTS = re.compile(
    r"(^|/)(tests?|__tests__|testdata|fixtures|spec)/|(^|[/_.-])tests?[_.-]|"
    r"[_.-](tests?|spec)\.\w+$"
)
STRING = re.compile(
    r'"""(.+?)"""|"((?:[^"\\]|\\.)*)"|`((?:[^`\\]|\\.)*)`|'
    r"(?<!\w)'((?:[^'\\\n]|\\.)*)'",
    re.DOTALL,
)
BLOCK = re.compile(
    r"^\s*(?:[-*+]\s|\d+[.)]\s|#{1,6}\s|\||>|</?(?:p|li|ul|ol|h\d|td|th|tr|table|"
    r"thead|tbody|div|section|pre|dl|dt|dd|br)\b)",
    re.IGNORECASE,
)
SENTENCE_END = re.compile(
    r"(?<!\be\.g)(?<!\bi\.e)(?<!\bvs)(?<!\betc)[.!?][\"')\]*`]*\s+(?=\S)|;\s+"
)
GUARANTEE = re.compile(
    r"\b(?:always|never|only|must|cannot|can't|every|all|any|none|no|not|nothing|exact(?:ly)?|"
    r"keeps?|kept|remains?|stays?|survives?|preserve[sd]?|unchanged|unaffected|guarantee[sd]?|"
    r"until|unless|once|after|before|whenever|if|when)\b",
    re.IGNORECASE,
)
MIN_STRING_WORDS = 6
VERDICTS = ("holds", "fails", "cannot_tell", "not_behavior")
CODE_REF = re.compile(r"^(.+?):(\d+)(?:-(\d+))?$")


def git(tree, *args, missing_ok=False):
    result = subprocess.run(["git", "-C", tree, *args], capture_output=True, check=False)
    if result.returncode != 0:
        if missing_ok:
            return ""
        sys.exit(result.stderr.decode(errors="replace").strip())
    return result.stdout.decode(errors="replace")


def split_sentences(chars):
    """Split (character, line) pairs into (line, sentence) pairs."""
    text = "".join(c for c, _ in chars)
    start = 0
    for end in [m.end() for m in SENTENCE_END.finditer(text)] + [len(text)]:
        piece = text[start:end]
        words = " ".join(piece.split())
        if re.search(r"\w", words):
            lead = len(piece) - len(piece.lstrip())
            yield chars[start + lead][1], words
        start = end


def with_lines(text, line):
    pairs = []
    for char in text:
        pairs.append((char, line))
        line += char == "\n"
    return pairs


def document_sentences(text, markup):
    if markup:
        text = re.sub(
            r"<(script|style)\b.*?</\1>|<!--.*?-->",
            lambda m: "\n" * m.group().count("\n"),
            text,
            flags=re.DOTALL | re.IGNORECASE,
        )
    block, fenced = [], False
    for number, line in enumerate(text.splitlines(), 1):
        fence = not markup and re.match(r"\s*(```|~~~)", line)
        if fence:
            fenced = not fenced
        if fence or fenced or not line.strip() or BLOCK.match(line):
            yield from split_sentences(block)
            block = []
        if fence or fenced or not line.strip():
            continue
        block += [*with_lines(line + "\n", number)[:-1], ("\n", number)]
    yield from split_sentences(block)


def source_sentences(text):
    for match in STRING.finditer(text):
        group = next((i for i in range(1, 5) if match.group(i) is not None), None)
        if not group or len(match.group(group).split()) < MIN_STRING_WORDS:
            continue
        line = text.count("\n", 0, match.start(group)) + 1
        literal = re.sub(
            r"\\\n\s*", lambda m: " " * (len(m.group()) - 1) + "\n", match.group(group)
        )
        yield from split_sentences(with_lines(literal, line))


def sentences(path, text):
    suffix = Path(path).suffix.lower()
    if suffix in DOCUMENTS:
        markup = suffix in {".html", ".htm"}
        for line, sentence in document_sentences(text, markup):
            words = sentence
            if markup:
                words = " ".join(html.unescape(re.sub(r"</?\w[^>]*>", "", words)).split())
            if len(words.split()) > 2:
                yield line, words
    elif suffix in SOURCES and not TESTS.search(path):
        yield from source_sentences(text)


def statements(tree, base, since):
    merge_base = git(tree, "merge-base", base, "HEAD").strip()
    if since:
        git(tree, "rev-parse", "--verify", f"{since}^{{commit}}")
    changed = git(tree, "diff", "-z", "--name-status", "-M", merge_base, "HEAD").split("\0")
    rows, index = [], 0
    while index < len(changed) and changed[index]:
        status = changed[index][0]
        old = changed[index + 1]
        path = changed[index + 2] if status in "RC" else old
        index += 3 if status in "RC" else 2
        if status == "D":
            continue
        seen = set()
        for revision, name in ((merge_base, old), (since, path)):
            if revision:
                before = git(tree, "show", f"{revision}:{name}", missing_ok=True)
                seen |= {words for _, words in sentences(name, before)}
        for line, words in sentences(path, git(tree, "show", f"HEAD:{path}")):
            if words not in seen:
                seen.add(words)
                rows.append(
                    {
                        "id": f"S{len(rows) + 1}",
                        "at": f"{path}:{line}",
                        "words": words,
                        "verdict": "",
                        "code": [],
                        "note": "",
                    }
                )
    return rows


def bad_reference(tree, reference):
    match = CODE_REF.match(reference) if isinstance(reference, str) else None
    if not match:
        return f"{reference!r} is not file:line"
    path, first, last = match.group(1), int(match.group(2)), int(match.group(3) or match.group(2))
    if Path(path).suffix.lower() in DOCUMENTS:
        return f"{path} is a document, not the code"
    text = git(tree, "show", f"HEAD:{path}", missing_ok=True)
    if not 1 <= first <= last <= len(text.splitlines()):
        return f"{reference} does not exist at the head"
    return None


def problems(tree, expected, rows):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return ["the file must hold a JSON list of rows"]
    found = {row.get("id"): row for row in rows}
    result = [
        f"{row['id']} {row['at']}: the row is missing or its words were changed"
        for row in expected
        if any(found.get(row["id"], {}).get(key) != row[key] for key in ("at", "words"))
    ]
    for row in rows:
        name = f"{row.get('id')} {row.get('at')}"
        verdict, code, note = row.get("verdict"), row.get("code"), str(row.get("note") or "")
        words = str(row.get("words") or "")
        if verdict not in VERDICTS:
            result.append(f"{name}: verdict must be one of {', '.join(VERDICTS)}")
            continue
        if verdict in ("holds", "fails"):
            if not isinstance(code, list) or not code:
                result.append(f"{name}: code needs the file:line of the behavior")
            else:
                result += [
                    f"{name}: {bad}"
                    for bad in (bad_reference(tree, reference) for reference in code)
                    if bad
                ]
        if verdict == "holds" and GUARANTEE.search(words) and not note.strip():
            result.append(
                f"{name}: note needs a case that meets the sentence's conditions "
                "and could still miss its promise, and why it does not"
            )
        if verdict in ("fails", "cannot_tell") and not note.strip():
            result.append(f"{name}: note needs the reason")
    return result


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name, target in (("list", "--out"), ("check", "--file")):
        command = commands.add_parser(name)
        command.add_argument("--tree", required=True)
        command.add_argument("--base", required=True)
        command.add_argument("--since")
        command.add_argument(target, dest="file", type=Path, required=True)
    args = parser.parse_args()
    expected = statements(args.tree, args.base, args.since)
    if args.command == "list":
        if args.file.exists():
            sys.exit(f"{args.file} exists already; nothing was written.")
        args.file.write_text(
            json.dumps(expected, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"{len(expected)} statements written to {args.file}")
        return
    try:
        rows = json.loads(args.file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        sys.exit(f"Cannot read {args.file}: {error}")
    found = problems(args.tree, expected, rows)
    if found:
        print("\n".join(found))
        sys.exit(1)
    print(f"All {len(rows)} rows are complete.")


if __name__ == "__main__":
    main()
