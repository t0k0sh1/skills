#!/usr/bin/env python3
"""Post a pull request review and follow its threads.

Usage:
  review.py state <pr-url>
  review.py record <pr-url> --round FILE [--sha SHA]
  review.py post <pr-url> --sha SHA --reviewed SHA --findings FILE
  review.py note <pr-url> --thread ID --through COMMENT_URL --as asked|seen|left
  review.py answer <pr-url> --thread ID --sha SHA --verdict VERDICT --body-file FILE
                   [--user-approved]

A thread belongs to this skill when its first comment is by the authenticated
user and carries the marker. Every other thread is ignored by `state` and
refused by `answer`. The marker records the commit the finding was last judged
on and the verdict, so the state survives the session.

What GitHub cannot show, or should not (the requirements used, the problems
found but not posted, how replies were handled, which threads this skill
resolved), is kept in a local record under ~/.claude/pr-review.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

URL_RE = re.compile(r"^https://([^/\s]+)/([\w.-]+)/([\w.-]+)/pull/(\d+)(?:[/?#].*)?$")
SHA1_OR_SHA256 = r"(?:[0-9a-f]{64}|[0-9a-f]{40})"
MARKER_RE = re.compile(
    rf"<!-- pr-review sha=({SHA1_OR_SHA256}) verdict=(open|fixed|withdrawn)"
    rf"(?: reviewed=({SHA1_OR_SHA256}))? -->"
)
CLOSING = {"fixed", "withdrawn"}
MAX_OPEN_FOLLOWUPS = 2
RECORDS = Path.home() / ".claude" / "pr-review"

STATE_QUERY = """
query($owner: String!, $name: String!, $pr: Int!, $after: String) {
  viewer { login }
  repository(owner: $owner, name: $name) {
    pullRequest(number: $pr) {
      id number url title state isDraft headRefOid baseRefName
      author { login }
      reviews(first: 1, states: PENDING) { nodes { id } }
      reviewThreads(first: 50, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved isOutdated path line viewerCanResolve
          resolvedBy { login }
          opening: comments(first: 1) { nodes { ...comment } }
          comments(last: 50) { nodes { ...comment } }
        }
      }
    }
  }
}
fragment comment on PullRequestReviewComment {
  id url body createdAt author { login }
}
"""

START_REVIEW = """
mutation($pr: ID!, $sha: GitObjectID!) {
  addPullRequestReview(input: {pullRequestId: $pr, commitOID: $sha}) {
    pullRequestReview { id }
  }
}
"""

ADD_THREAD = """
mutation($input: AddPullRequestReviewThreadInput!) {
  addPullRequestReviewThread(input: $input) { thread { id } }
}
"""

SUBMIT_REVIEW = """
mutation($review: ID!) {
  submitPullRequestReview(input: {pullRequestReviewId: $review, event: COMMENT}) {
    pullRequestReview { url }
  }
}
"""

DELETE_REVIEW = """
mutation($review: ID!) {
  deletePullRequestReview(input: {pullRequestReviewId: $review}) {
    pullRequestReview { id }
  }
}
"""

REPLY = """
mutation($thread: ID!, $body: String!) {
  addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: $thread, body: $body}) {
    comment { url }
  }
}
"""

RESOLVE = """
mutation($thread: ID!) {
  resolveReviewThread(input: {threadId: $thread}) { thread { isResolved } }
}
"""


class GitHubError(Exception):
    pass


class Rejected(GitHubError):
    pass


def graphql(host, query, **variables):
    result = subprocess.run(
        ["gh", "api", "graphql", "--hostname", host, "--input", "-"],
        input=json.dumps({"query": query, "variables": variables}),
        capture_output=True,
        check=False,
        text=True,
    )
    try:
        payload = json.loads(result.stdout)
    except ValueError:
        payload = {}
    if payload.get("errors"):
        errors = payload["errors"]
        rejected = all(e.get("type") == "UNPROCESSABLE" for e in errors)
        raise (Rejected if rejected else GitHubError)(
            "; ".join(e.get("message", "unknown error") for e in errors)
        )
    if result.returncode != 0 or not payload.get("data"):
        raise GitHubError(result.stderr.strip() or "gh returned no data")
    return payload["data"]


def login(actor):
    return (actor or {}).get("login")


def marker(comment, me):
    if login(comment["author"]) != me:
        return None
    return next(reversed(list(MARKER_RE.finditer(comment["body"]))), None)


def with_marker(body, sha, verdict, reviewed=None):
    extra = f" reviewed={reviewed}" if reviewed else ""
    return f"{body.strip()}\n\n<!-- pr-review sha={sha} verdict={verdict}{extra} -->"


def describe(thread, me, record):
    comments = thread["comments"]["nodes"]
    marked = [i for i, c in enumerate(comments) if marker(c, me)]
    if marked:
        last = marked[-1]
        sha, verdict, _ = marker(comments[last], me).groups()
        replies = comments[last + 1 :]
    else:
        sha, verdict, _ = marker(thread["opening"]["nodes"][0], me).groups()
        replies = comments
    opening = thread["opening"]["nodes"][0]
    opened_at_sha, _, reviewed = marker(opening, me).groups()
    note = record["notes"].get(thread["id"], {})
    handled = [i for i, c in enumerate(replies) if c["url"] == note.get("through")]
    if handled:
        replies = replies[handled[-1] + 1 :]
    reopened = not thread["isResolved"] and thread["id"] in record["resolved"]
    left = note.get("as") == "left"
    confirmed = verdict in CLOSING and not replies
    followups = [comments[i] for i in marked if comments[i]["id"] != opening["id"]]
    return {
        "thread_id": thread["id"],
        "url": opening["url"],
        "path": thread["path"],
        "line": thread["line"],
        "outdated": thread["isOutdated"],
        "finding": MARKER_RE.sub("", opening["body"]).strip(),
        "checked_sha": sha,
        "verdict": verdict,
        "last_comment_url": (comments or [opening])[-1]["url"],
        "reviewed_sha": reviewed or opened_at_sha,
        "note": note.get("as"),
        "reopened": reopened,
        "opened_at": opening["createdAt"],
        "followups": len(followups),
        "may_follow_up": sum(marker(c, me).group(2) == "open" for c in followups)
        < MAX_OPEN_FOLLOWUPS,
        "new_replies": [
            {"author": login(c["author"]), "url": c["url"], "body": c["body"]} for c in replies
        ],
        "resolved": thread["isResolved"],
        "resolved_by": login(thread["resolvedBy"]),
        "can_resolve": thread["viewerCanResolve"],
        "closed": (
            thread["isResolved"]
            or left
            or (confirmed and not thread["viewerCanResolve"] and not reopened)
        ),
        "closed_by_other": thread["isResolved"] and verdict not in CLOSING,
    }


def load(target):
    host, owner, name, number = target
    threads, after = [], None
    while True:
        data = graphql(host, STATE_QUERY, owner=owner, name=name, pr=number, after=after)
        me = data["viewer"]["login"]
        pr = data["repository"]["pullRequest"]
        page = pr.pop("reviewThreads")
        threads += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    pr["author"] = login(pr["author"])
    pending = pr.pop("reviews")["nodes"]
    record = read_record(target)
    own = [
        describe(t, me, record)
        for t in threads
        if t["opening"]["nodes"] and marker(t["opening"]["nodes"][0], me)
    ]
    return me, pr, pending, own


def record_path(target):
    return RECORDS / ("__".join(str(part) for part in target).lower() + ".json")


def read_record(target):
    record = {
        "reviewed_sha": None,
        "documents_checked": False,
        "requirements": [],
        "declined": [],
        "notes": {},
        "resolved": [],
    }
    path = record_path(target)
    if path.exists():
        try:
            record.update(json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            sys.exit(f"The record {path} is not valid JSON. Repair or remove it.")
    return record


def save_record(target, record):
    path = record_path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)
    return str(path)


def cmd_state(target, args):
    me, pr, _, threads = load(target)
    record = read_record(target)
    newest = max(threads, key=lambda t: t["opened_at"], default=None)
    reviewed = record["reviewed_sha"] or (newest and newest["reviewed_sha"])
    return {
        "me": me,
        "pr": pr,
        "reviewed_sha": reviewed,
        "documents_checked": record["documents_checked"],
        "requirements": record["requirements"],
        "declined": record["declined"],
        "threads": threads,
        "done": bool(threads) and all(t["closed"] for t in threads),
    }


def cmd_record(target, args):
    with open(args.round, encoding="utf-8") as file:
        entry = json.load(file)
    fields = {
        "requirements": ("text", "source", "quote", "verdict"),
        "declined": ("path", "kind", "problem"),
    }
    for name, keys in fields.items():
        items = entry.get(name) if isinstance(entry, dict) else None
        if not isinstance(items, list) or not all(
            isinstance(item, dict) and all(key in item for key in keys) for item in items
        ):
            sys.exit(f"{name} must be a list of objects with {', '.join(keys)}. Nothing was saved.")
    record = read_record(target)
    record["requirements"] = entry["requirements"]
    record["declined"] += [d for d in entry["declined"] if d not in record["declined"]]
    if args.sha:
        record["reviewed_sha"] = args.sha
        record["documents_checked"] = True
    return {
        "record": save_record(target, record),
        "reviewed_sha": record["reviewed_sha"],
        "declined": len(record["declined"]),
    }


def own_thread(threads, thread_id):
    thread = next((t for t in threads if t["thread_id"] == thread_id), None)
    if thread is None:
        sys.exit("This skill did not open that thread on this PR; nothing was changed.")
    return thread


def cmd_note(target, args):
    _, _, _, threads = load(target)
    thread = own_thread(threads, args.thread)
    urls = {r["url"] for r in thread["new_replies"]} | {thread["last_comment_url"]}
    if args.through not in urls:
        sys.exit("--through must be the URL of a new reply or of the thread's last comment.")
    record = read_record(target)
    record["notes"][args.thread] = {"as": args.kind, "through": args.through}
    return {"record": save_record(target, record)}


def text(value):
    return isinstance(value, str) and bool(value.strip())


def refuse_marker(body):
    if "<!-- pr-review" in body:
        sys.exit("The text contains a pr-review marker. Take it out; nothing was posted.")


def read_findings(path):
    with open(path, encoding="utf-8") as file:
        findings = json.load(file)
    if not isinstance(findings, list) or not findings:
        sys.exit("The findings file must hold a non-empty JSON list.")
    for number, finding in enumerate(findings, 1):
        if not (
            isinstance(finding, dict)
            and text(finding.get("path"))
            and text(finding.get("body"))
            and text(finding.get("resolved_when"))
            and type(finding.get("line")) is int
            and type(finding.get("start_line", 0)) is int
        ):
            sys.exit(
                f"Finding {number} needs path, body, and resolved_when as text, and line "
                "(and start_line, if given) as an integer."
            )
        refuse_marker(finding["body"] + finding["resolved_when"])
        if finding.get("side", "RIGHT") not in ("LEFT", "RIGHT"):
            sys.exit(f"Finding {number}: side must be LEFT or RIGHT.")
    return findings


def add_thread(host, review, finding, sha, reviewed):
    base = {"pullRequestReviewId": review, "path": finding["path"]}
    side = finding.get("side", "RIGHT")
    body = f"{finding['body'].strip()}\n\n**Resolved when:** {finding['resolved_when'].strip()}"
    on_line = dict(
        base,
        line=finding["line"],
        side=side,
        subjectType="LINE",
        body=with_marker(body, sha, "open", reviewed),
    )
    start = finding.get("start_line")
    if start and start < finding["line"]:
        on_line.update(startLine=start, startSide=side)
    location = f"Line {finding['line']}: "
    on_file = dict(
        base, subjectType="FILE", body=with_marker(location + body, sha, "open", reviewed)
    )
    reason = "GitHub returned no thread"
    for level, attempt in (("line", on_line), ("file", on_file)):
        try:
            if graphql(host, ADD_THREAD, input=attempt)["addPullRequestReviewThread"]["thread"]:
                return level
        except Rejected as error:
            reason = str(error)
    raise GitHubError(f"{finding['path']}:{finding['line']}: {reason}")


def cmd_post(target, args):
    host = target[0]
    findings = read_findings(args.findings)
    _, pr, pending, _ = load(target)
    if pr["state"] != "OPEN":
        sys.exit(f"The PR is {pr['state'].lower()}; nothing was posted.")
    if pr["headRefOid"] != args.sha:
        sys.exit(f"The head moved to {pr['headRefOid']}; nothing was posted.")
    if pending:
        sys.exit(
            "You have an unsubmitted review on this PR. Submit or discard it on GitHub "
            "first; nothing was posted."
        )
    review = graphql(host, START_REVIEW, pr=pr["id"], sha=args.sha)["addPullRequestReview"][
        "pullRequestReview"
    ]["id"]
    try:
        placed = [
            {
                "path": f["path"],
                "line": f["line"],
                "placed_on": add_thread(host, review, f, args.sha, args.reviewed),
            }
            for f in findings
        ]
        submitted = graphql(host, SUBMIT_REVIEW, review=review)
    except Exception as error:  # noqa: BLE001 - whatever failed, the draft must go
        try:
            graphql(host, DELETE_REVIEW, review=review)
        except GitHubError as cleanup:
            sys.exit(
                f"Posting failed: {error}. The draft review could not be deleted either "
                f"({cleanup}); check the PR on GitHub before trying again."
            )
        sys.exit(f"Posting failed: {error}. The draft review was deleted; nothing was posted.")
    record = read_record(target)
    record["reviewed_sha"] = args.reviewed
    record["documents_checked"] = True
    save_record(target, record)
    return {
        "review_url": submitted["submitPullRequestReview"]["pullRequestReview"]["url"],
        "findings": placed,
    }


def cmd_answer(target, args):
    host = target[0]
    with open(args.body_file, encoding="utf-8") as file:
        body = file.read()
    if not body.strip():
        sys.exit("The body is empty; nothing was posted.")
    refuse_marker(body)
    _, pr, _, threads = load(target)
    thread = own_thread(threads, args.thread)
    if thread["resolved"]:
        sys.exit("The thread is already resolved; nothing was posted.")
    if pr["headRefOid"] != args.sha:
        sys.exit(
            f"The head moved to {pr['headRefOid']}; check the finding there first. "
            "Nothing was posted."
        )
    if args.verdict in CLOSING and thread["reopened"] and not args.user_approved:
        sys.exit(
            "Someone reopened this thread after it was resolved. Ask the user before "
            "closing it again; nothing was posted."
        )
    already = (
        thread["checked_sha"] == args.sha
        and thread["verdict"] == args.verdict
        and thread["followups"]
        and not thread["new_replies"]
    )
    if (
        args.verdict == "open"
        and not already
        and not thread["may_follow_up"]
        and not args.user_approved
    ):
        sys.exit(
            f"The thread already has {MAX_OPEN_FOLLOWUPS} follow-ups that left it open. "
            "Ask the user how to go on; nothing was posted."
        )
    reply = None
    if not already:
        reply = graphql(
            host, REPLY, thread=args.thread, body=with_marker(body, args.sha, args.verdict)
        )["addPullRequestReviewThreadReply"]["comment"]["url"]
        record = read_record(target)
        record["notes"].pop(args.thread, None)
        if args.verdict == "open" and args.thread in record["resolved"]:
            record["resolved"].remove(args.thread)
        save_record(target, record)
    resolved = False
    if args.verdict in CLOSING and thread["can_resolve"]:
        try:
            resolved = graphql(host, RESOLVE, thread=args.thread)["resolveReviewThread"]["thread"][
                "isResolved"
            ]
        except GitHubError as error:
            sys.exit(
                f"The reply is posted but resolving failed: {error}. "
                "Run the same command again; it will not post the reply twice."
            )
        record = read_record(target)
        if resolved and args.thread not in record["resolved"]:
            record["resolved"].append(args.thread)
            save_record(target, record)
    return {
        "reply_url": reply,
        "reply_already_posted": bool(already),
        "resolved": resolved,
        "can_resolve": thread["can_resolve"],
    }


def pr_url(value):
    match = URL_RE.match(value)
    if not match:
        raise argparse.ArgumentTypeError("expected https://<host>/<owner>/<repo>/pull/<number>")
    host, owner, name, number = match.groups()
    return host, owner, name, int(number)


def full_sha(value):
    if not re.fullmatch(SHA1_OR_SHA256, value):
        raise argparse.ArgumentTypeError("expected a full commit SHA of 40 or 64 characters")
    return value


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    state = commands.add_parser("state")
    post = commands.add_parser("post")
    record = commands.add_parser("record")
    answer = commands.add_parser("answer")
    note = commands.add_parser("note")
    for command in (state, post, record, note, answer):
        command.add_argument("url", type=pr_url)
    for command in (post, answer):
        command.add_argument("--sha", type=full_sha, required=True)
    record.add_argument("--sha", type=full_sha)
    post.add_argument("--reviewed", type=full_sha, required=True)
    note.add_argument("--thread", required=True)
    note.add_argument("--through", required=True)
    note.add_argument("--as", dest="kind", choices=["asked", "seen", "left"], required=True)
    post.add_argument("--findings", required=True)
    record.add_argument("--round", required=True)
    answer.add_argument("--thread", required=True)
    answer.add_argument("--verdict", choices=["open", "fixed", "withdrawn"], required=True)
    answer.add_argument("--body-file", required=True)
    answer.add_argument("--user-approved", action="store_true")
    args = parser.parse_args()
    handler = {
        "state": cmd_state,
        "post": cmd_post,
        "record": cmd_record,
        "note": cmd_note,
        "answer": cmd_answer,
    }[args.command]
    try:
        result = handler(args.url, args)
    except GitHubError as error:
        sys.exit(f"GitHub request failed: {error}")
    json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
