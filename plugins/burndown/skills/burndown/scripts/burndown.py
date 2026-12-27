#!/usr/bin/env python3
"""Print the issue queue or one pull request's merge gate as JSON. Read-only.

Usage:
  burndown.py queue --repo OWNER/NAME [--search QUERY] [ISSUE...]
  burndown.py pr --repo OWNER/NAME NUMBER

Run `queue` inside a clone of the repository: branches and worktrees named after
an issue mark it as in progress, even when there is no pull request yet. Branches
under burndown/ and the worktree named burndown are this skill's own and do not
count. A pull request is ours only when the authenticated user opened it from a
burndown/ branch of the same repository: a fork can use any branch name.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import PurePath

LABEL = "burndown:needs-answer"
QUESTION_MARKER = "<!-- burndown-question -->"
OWN_COMMENT = "<!-- burndown"
OWN_BRANCHES = "burndown/"
OWN_WORKTREE = "burndown"
ACK_RE = re.compile(r"<!-- burndown-ack (\S+) -->")
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
NOT_RUN = {"SKIPPED", "NEUTRAL"}
REPLACEABLE = {"CANCELLED", "STALE"}
COMPARE_LIMIT = 300
SEARCH_LIMIT = 1000
SETTLE_SECONDS = 300
PATH_RE = re.compile(r"(?<![\w/.-])(?:[\w.-]+/)+[\w.-]+\.\w+")
TITLE_TAG_RE = re.compile(r"\[#(\d+)[^\]]*\]")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
BRANCH_NUMBER_RE = re.compile(r"(?:^|[/_#-])(?:issue|bug|fix|gh)?#?(\d+)(?=$|[/_-])", re.IGNORECASE)

THREADS_QUERY = """
query($owner: String!, $name: String!, $pr: Int!, $after: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $pr) {
      latestOpinionatedReviews(first: 100) { nodes { state author { login } } }
      reviewThreads(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved path line
          comments(first: 50) { nodes { databaseId url body state author { login } } }
        }
      }
    }
  }
}
"""


def run(*args):
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        sys.exit(f"{' '.join(args[:3])} failed: {result.stderr.strip()}")
    return result.stdout


def gh_json(*args):
    return json.loads(run("gh", *args))


def paginated(path):
    lines = run("gh", "api", "--paginate", path, "--jq", ".[]").split("\n")
    return [json.loads(line) for line in lines if line.strip()]


def login(user):
    return (user or {}).get("login")


def question_state(comments):
    """Whether our last question on the issue is waiting or answered; None without one.

    Only a comment by someone with access to the repository is an answer.
    """
    questions = [i for i, c in enumerate(comments) if QUESTION_MARKER in (c["body"] or "")]
    if not questions:
        return None
    replies = comments[questions[-1] + 1 :]
    replied = any(
        c["author_association"] in TRUSTED and OWN_COMMENT not in (c["body"] or "") for c in replies
    )
    return "answered" if replied else "waiting"


def is_ours(pr, me):
    return (
        not pr["isCrossRepository"]
        and login(pr["author"]) == me
        and pr["headRefName"].startswith(OWN_BRANCHES)
    )


def claimed_by_prs(prs):
    claims = {}
    for pr in prs:
        numbers = {int(n) for n in TITLE_TAG_RE.findall(pr["title"])}
        numbers |= {issue["number"] for issue in pr["closingIssuesReferences"]}
        for number in numbers:
            claims.setdefault(number, []).append(pr)
    return claims


def claimed_by_branches():
    claims = {}

    def claim(name, kind):
        for number in BRANCH_NUMBER_RE.findall(DATE_RE.sub("", name)):
            entries = claims.setdefault(int(number), [])
            if f"{kind} {name}" not in entries:
                entries.append(f"{kind} {name}")

    for ref in run("git", "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines():
        if not ref.startswith(OWN_BRANCHES):
            claim(ref, "branch")
    listing = run("git", "worktree", "list", "--porcelain").splitlines()
    paths = [line[len("worktree ") :] for line in listing if line.startswith("worktree ")]
    for path in paths[1:]:
        name = PurePath(path).name
        if name != OWN_WORKTREE:
            claim(name, "worktree")
    return claims


def status(issue, our_prs, claims, comments_of):
    if issue["author_association"] not in TRUSTED:
        return "untrusted_author"
    if our_prs:
        return "our_pr"
    if claims:
        return "in_progress"
    state = question_state(comments_of(issue["number"])) if issue["comments"] else None
    if state:
        return state
    return "waiting" if LABEL in {label["name"] for label in issue["labels"]} else "ready"


def queue(args):
    repo = args.repo
    issues = paginated(f"repos/{repo}/issues?state=open&per_page=100")
    issues = [i for i in issues if "pull_request" not in i]
    wanted = set(args.issues)
    if args.search:
        found = gh_json(
            "issue", "list", "--repo", repo, "--state", "open",
            "--limit", str(SEARCH_LIMIT), "--search", args.search, "--json", "number",
        )  # fmt: skip
        if len(found) >= SEARCH_LIMIT:
            sys.exit(f"the search matches {SEARCH_LIMIT} issues or more; narrow it")
        wanted |= {i["number"] for i in found}
    limited = bool(args.issues or args.search)
    prs = gh_json(
        "pr", "list", "--repo", repo, "--state", "open", "--limit", "100000", "--json",
        "number,title,closingIssuesReferences,isCrossRepository,author,headRefName",
    )  # fmt: skip
    me = gh_json("api", "user")["login"]
    by_pr, by_branch = claimed_by_prs(prs), claimed_by_branches()
    result = []
    for issue in issues:
        number = issue["number"]
        if limited and number not in wanted:
            continue
        issue_prs = by_pr.get(number, [])
        our_prs = [pr["number"] for pr in issue_prs if is_ours(pr, me)]
        claims = [f"PR #{pr['number']}" for pr in issue_prs if pr["number"] not in our_prs]
        claims += by_branch.get(number, [])
        body = issue["body"] or ""
        result.append(
            {
                "number": number,
                "title": issue["title"],
                "labels": [label["name"] for label in issue["labels"]],
                "status": status(
                    issue,
                    our_prs,
                    claims,
                    lambda n: paginated(f"repos/{repo}/issues/{n}/comments?per_page=100"),
                ),
                "our_prs": our_prs,
                "claimed_by": claims,
                "assignees": [a["login"] for a in issue["assignees"]],
                "opening": body[:120],
                "paths": sorted(set(PATH_RE.findall(body.split("<details>")[0]))),
            }
        )
    missing = sorted(set(args.issues) - {i["number"] for i in result})
    return {"issues": result, "not_open": missing}


def conclusion(item):
    if item["__typename"] == "CheckRun":
        return item["conclusion"] if item["status"] == "COMPLETED" else "PENDING"
    return item["state"]


def bucket(item):
    result = conclusion(item)
    if result in ("PENDING", "EXPECTED"):
        return "pending"
    if result == "SUCCESS":
        return "passed"
    return "not_run" if result in NOT_RUN else "failing"


def check_key(item):
    return item.get("workflowName"), item.get("name") or item.get("context")


def without_replaced(rollup):
    """Drop cancelled runs that a newer run of the same check replaces."""

    def replaced(item):
        return conclusion(item) in REPLACEABLE and any(
            check_key(other) == check_key(item)
            and bucket(other) != "not_run"
            and conclusion(other) not in REPLACEABLE
            and (other.get("startedAt") or "") > (item.get("startedAt") or "")
            for other in rollup
        )

    return [item for item in rollup if not replaced(item)]


def group_checks(rollup):
    groups = {"failing": [], "pending": [], "not_run": [], "passed": []}
    for item in rollup:
        groups[bucket(item)].append(
            {
                "name": item.get("name") or item.get("context"),
                "link": item.get("detailsUrl") or item.get("targetUrl"),
            }
        )
    return groups


def finished_at(item):
    for key in ("completedAt", "startedAt"):
        value = item.get(key)
        if value and not value.startswith("0001-"):
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return None


def seconds_since_last_check(rollup, now):
    times = [finished_at(item) for item in rollup if bucket(item) != "not_run"]
    if not times or None in times:
        return None
    return (now - max(times)).total_seconds()


def review_state(repo, number):
    owner, name = repo.split("/", 1)
    threads, after = [], None
    while True:
        command = [
            "api", "graphql", "-f", f"query={THREADS_QUERY}", "-f", f"owner={owner}",
            "-f", f"name={name}", "-F", f"pr={number}",
        ]  # fmt: skip
        if after:
            command += ["-f", f"after={after}"]
        pr = gh_json(*command)["data"]["repository"]["pullRequest"]
        threads += pr["reviewThreads"]["nodes"]
        if not pr["reviewThreads"]["pageInfo"]["hasNextPage"]:
            break
        after = pr["reviewThreads"]["pageInfo"]["endCursor"]
    objectors = [
        login(review["author"])
        for review in pr["latestOpinionatedReviews"]["nodes"]
        if review["state"] == "CHANGES_REQUESTED"
    ]
    return open_threads(threads), objectors


def open_threads(threads):
    """Unresolved threads, without the ones the viewer has drafted but not submitted."""
    return [
        {
            "thread_id": t["id"],
            "path": t["path"],
            "line": t["line"],
            "reply_to_comment_id": t["comments"]["nodes"][0]["databaseId"],
            "comments": [
                {"author": login(c["author"]), "url": c["url"], "body": c["body"]}
                for c in t["comments"]["nodes"]
            ],
        }
        for t in threads
        if not t["isResolved"]
        and t["comments"]["nodes"]
        and t["comments"]["nodes"][0]["state"] != "PENDING"
    ]


def ack_value(kind, item):
    digest = hashlib.sha256((item["body"] or "").encode()).hexdigest()[:12]
    return f"{kind}:{item['id']}@{digest}"


def unanswered(reviews, comments, me):
    """Review bodies and comments without our ack for their present text."""
    acked = {
        marker
        for c in comments
        if login(c["user"]) == me
        for marker in ACK_RE.findall(c["body"] or "")
    }
    items = [
        (ack_value("review", r), r)
        for r in reviews
        if (r["body"] or "").strip() and r["state"] != "PENDING"
    ]
    items += [
        (ack_value("comment", c), c)
        for c in comments
        if not (login(c["user"]) == me and ACK_RE.search(c["body"] or ""))
    ]
    return [
        {"ack": ack, "author": login(i["user"]), "url": i["html_url"], "body": i["body"]}
        for ack, i in items
        if ack not in acked
    ]


def changed_files(repo, base, head):
    comparison = gh_json("api", f"repos/{repo}/compare/{base}...{head}")
    files = comparison["files"]
    names = {f["filename"] for f in files}
    names |= {f["previous_filename"] for f in files if f.get("previous_filename")}
    return comparison["merge_base_commit"]["sha"], names, len(files) >= COMPARE_LIMIT


def overlap_with_base(repo, base, head):
    """Files that both sides changed since they parted; None when GitHub cut a list off."""
    fork_point, ours, ours_cut = changed_files(repo, base, head)
    _, theirs, theirs_cut = changed_files(repo, fork_point, base)
    if theirs and (ours_cut or theirs_cut):
        return None
    return sorted(ours & theirs)


def blockers(pr, checks, settled, findings, objectors):
    fix, wait = [], []
    if findings:
        fix.append("open_findings")
    if checks["failing"]:
        fix.append("checks_failing")
    if pr["mergeable"] == "CONFLICTING" or pr["mergeStateStatus"] == "DIRTY":
        fix.append("conflict")
    if pr["mergeStateStatus"] == "BEHIND":
        fix.append("behind_base")
    if objectors or pr["reviewDecision"] == "CHANGES_REQUESTED":
        wait.append("changes_requested")
    if pr["isDraft"]:
        wait.append("draft")
    if pr["reviewDecision"] == "REVIEW_REQUIRED":
        wait.append("approval_required")
    if checks["pending"]:
        wait.append("checks_pending")
    elif not checks["passed"] and not checks["failing"]:
        wait.append("no_checks")
    elif settled is None or settled < SETTLE_SECONDS:
        wait.append("settling")
    if "UNKNOWN" in (pr["mergeable"], pr["mergeStateStatus"]):
        wait.append("mergeable_unknown")
    if pr["mergeStateStatus"] == "BLOCKED" and not fix and not wait:
        wait.append("blocked_by_branch_rule")
    return fix, wait


def pull_request(args):
    repo, number = args.repo, args.number
    pr = gh_json(
        "pr", "view", str(number), "--repo", repo, "--json",
        "number,url,title,state,isDraft,headRefName,headRefOid,baseRefName,"
        "mergeable,mergeStateStatus,reviewDecision,statusCheckRollup,"
        "isCrossRepository,author,mergeCommit",
    )  # fmt: skip
    rollup = pr.pop("statusCheckRollup") or []
    if pr["state"] != "OPEN":
        return {"pr": pr, "gate": pr["state"].lower()}
    me = gh_json("api", "user")["login"]
    if not is_ours(pr, me):
        return {"pr": pr, "gate": "not_ours"}
    rollup = without_replaced(rollup)
    checks = group_checks(rollup)
    settled = seconds_since_last_check(rollup, datetime.now(timezone.utc))
    threads, objectors = review_state(repo, number)
    others = unanswered(
        paginated(f"repos/{repo}/pulls/{number}/reviews?per_page=100"),
        paginated(f"repos/{repo}/issues/{number}/comments?per_page=100"),
        me,
    )
    fix, wait = blockers(pr, checks, settled, threads + others, objectors)
    return {
        "pr": pr,
        "gate": "fix" if fix else "wait" if wait else "ready",
        "fix": fix,
        "wait": wait,
        "changes_requested_by": objectors,
        "base_overlap": overlap_with_base(repo, pr["baseRefName"], pr["headRefOid"]),
        "checks": checks,
        "threads": threads,
        "comments": others,
    }


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    queue_parser = commands.add_parser("queue")
    queue_parser.add_argument("--repo", required=True)
    queue_parser.add_argument("--search")
    queue_parser.add_argument("issues", type=int, nargs="*")
    queue_parser.set_defaults(handler=queue)
    pr_parser = commands.add_parser("pr")
    pr_parser.add_argument("--repo", required=True)
    pr_parser.add_argument("number", type=int)
    pr_parser.set_defaults(handler=pull_request)
    args = parser.parse_args()
    json.dump(args.handler(args), sys.stdout, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
