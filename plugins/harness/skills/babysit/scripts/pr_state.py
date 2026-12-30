#!/usr/bin/env python3
"""Print one pull request's review and merge state as JSON.

Usage: pr_state.py <pr-number> [--repo OWNER/NAME]

Findings come from all three places reviewers write: review threads,
review bodies, and plain PR comments. A review body or plain comment counts
as handled once a PR comment by the authenticated user carries its ack
marker. Comments by the authenticated user that carry an ack marker are
this skill's own answers, not findings.
"""

import argparse
import json
import re
import subprocess
import sys

ACK_RE = re.compile(r"<!-- shepherd-ack (\S+) -->")

THREADS_QUERY = """
query($owner: String!, $name: String!, $pr: Int!, $after: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $pr) {
      reviewThreads(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          isResolved
          isOutdated
          path
          line
          comments(first: 50) {
            nodes { databaseId url body createdAt author { login } }
          }
        }
      }
    }
  }
}
"""


def gh(*args):
    result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        sys.exit(f"gh {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def gh_json(*args):
    return json.loads(gh(*args))


def paginated(path):
    lines = gh("api", "--paginate", path, "--jq", ".[]").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def review_threads(owner, name, pr):
    threads, after = [], None
    while True:
        args = [
            "api",
            "graphql",
            "-f",
            f"query={THREADS_QUERY}",
            "-F",
            f"owner={owner}",
            "-F",
            f"name={name}",
            "-F",
            f"pr={pr}",
        ]
        if after:
            args += ["-f", f"after={after}"]
        data = gh_json(*args)["data"]["repository"]["pullRequest"]["reviewThreads"]
        threads += data["nodes"]
        if not data["pageInfo"]["hasNextPage"]:
            return threads
        after = data["pageInfo"]["endCursor"]


FAILED = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"}


def bucket(item):
    if item["__typename"] == "CheckRun":
        if item["status"] != "COMPLETED":
            return "pending"
        return "fail" if item["conclusion"] in FAILED else "pass"
    if item["state"] in ("PENDING", "EXPECTED"):
        return "pending"
    return "fail" if item["state"] in FAILED else "pass"


def checks(rollup):
    return [
        {
            "name": item.get("name") or item.get("context"),
            "bucket": bucket(item),
            "link": item.get("detailsUrl") or item.get("targetUrl"),
        }
        for item in rollup or []
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pr", type=int)
    parser.add_argument("--repo")
    args = parser.parse_args()

    repo = args.repo or gh_json("repo", "view", "--json", "nameWithOwner")["nameWithOwner"]
    owner, name = repo.split("/", 1)
    pr = gh_json(
        "pr",
        "view",
        str(args.pr),
        "--repo",
        repo,
        "--json",
        "number,url,state,isDraft,headRefName,headRefOid,baseRefName,"
        "mergeable,mergeStateStatus,reviewDecision,statusCheckRollup",
    )
    check_list = checks(pr.pop("statusCheckRollup"))

    me = gh_json("api", "user")["login"]
    issue_comments = paginated(f"repos/{repo}/issues/{args.pr}/comments")
    acked = {
        m
        for c in issue_comments
        if c["user"]["login"] == me
        for m in ACK_RE.findall(c["body"] or "")
    }

    open_threads = [
        {
            "thread_id": t["id"],
            "path": t["path"],
            "line": t["line"],
            "outdated": t["isOutdated"],
            "reply_to_comment_id": t["comments"]["nodes"][0]["databaseId"],
            "comments": [
                {"author": (c["author"] or {}).get("login"), "url": c["url"], "body": c["body"]}
                for c in t["comments"]["nodes"]
            ],
        }
        for t in review_threads(owner, name, args.pr)
        if not t["isResolved"]
    ]

    open_reviews = []
    for r in paginated(f"repos/{repo}/pulls/{args.pr}/reviews"):
        marker = f"review:{r['id']}"
        if (r["body"] or "").strip() and marker not in acked:
            open_reviews.append(
                {
                    "ack": marker,
                    "author": r["user"]["login"],
                    "state": r["state"],
                    "url": r["html_url"],
                    "body": r["body"],
                }
            )

    open_comments = []
    for c in issue_comments:
        marker = f"issue-comment:{c['id']}@{c['updated_at']}"
        own_answer = c["user"]["login"] == me and ACK_RE.search(c["body"] or "")
        if own_answer or marker in acked:
            continue
        open_comments.append(
            {"ack": marker, "author": c["user"]["login"], "url": c["html_url"], "body": c["body"]}
        )

    pending = [c["name"] for c in check_list if c["bucket"] == "pending"]
    failing = [c["name"] for c in check_list if c["bucket"] == "fail"]

    blockers = []
    if pr["state"] != "OPEN":
        blockers.append(f"pr_{pr['state'].lower()}")
    if pr["isDraft"]:
        blockers.append("draft")
    if open_threads:
        blockers.append("unresolved_threads")
    if open_reviews or open_comments:
        blockers.append("unanswered_comments")
    if pending:
        blockers.append("checks_pending")
    if failing:
        blockers.append("checks_failing")
    if pr["mergeable"] == "UNKNOWN":
        blockers.append("mergeable_unknown")
    if pr["mergeable"] == "CONFLICTING" or pr["mergeStateStatus"] == "DIRTY":
        blockers.append("conflict")
    if pr["mergeStateStatus"] == "BEHIND":
        blockers.append("behind_base")
    if pr["mergeStateStatus"] == "BLOCKED" and not blockers:
        blockers.append(
            "approval_required"
            if pr["reviewDecision"] == "REVIEW_REQUIRED"
            else "blocked_by_branch_protection"
        )

    json.dump(
        {
            "repo": repo,
            "pr": pr,
            "checks": {"pending": pending, "failing": failing, "all": check_list},
            "unresolved_threads": open_threads,
            "unanswered_reviews": open_reviews,
            "unanswered_comments": open_comments,
            "blockers": blockers,
            "done": not blockers,
        },
        sys.stdout,
        indent=2,
        ensure_ascii=False,
    )
    print()


if __name__ == "__main__":
    main()
