#!/usr/bin/env python3
"""Print the issue queue, a pull request's merge gate, or a commit's CI as JSON. Read-only.

Usage:
  burndown.py queue --repo OWNER/NAME [--search QUERY] [--added-since TIME] [ISSUE...]

ISSUE is a number, or a range of numbers: `7-` from #7 up, `-7` up to #7, `3-7`.
  burndown.py pr --repo OWNER/NAME NUMBER
  burndown.py commit --repo OWNER/NAME SHA

Run `queue` inside a clone of the repository: branches and worktrees named after
an issue mark it as in progress, even when there is no pull request yet. Branches
under burndown/ and the worktrees named burndown or burndown-N are this skill's
own and do not count. A pull request is ours only when the authenticated user opened it from a
burndown/ branch of the same repository: a fork can use any branch name.
"""

import argparse
import functools
import hashlib
import json
import math
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import PurePath

LABEL = "burndown:needs-answer"
QUESTION_MARKER = "<!-- burndown-question -->"
CLOSED_MARKER = "<!-- burndown-closed -->"
OWN_COMMENT = "<!-- burndown"
OWN_BRANCHES = "burndown/"
OWN_WORKTREE_RE = re.compile(r"burndown(-\d+)?")
REVIEWED_RE = re.compile(r"<!-- burndown-reviewed ([0-9a-f]+) -->")
REVIEWED_STATUS = "reviewed"
ACK_RE = re.compile(r"<!-- burndown-ack (\S+) -->")
INSIDERS = {"MEMBER", "COLLABORATOR"}
NOT_RUN = {"SKIPPED", "NEUTRAL"}
RUN_ID_RE = re.compile(r"/actions/runs/(\d+)")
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
      latestOpinionatedReviews(first: 100, writersOnly: true) { nodes { state author { login } } }
      reviewThreads(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved path line
          comments(first: 50) {
            nodes {
              databaseId url body state authorAssociation
              author { __typename login }
            }
          }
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


def paginated(path, items=".[]"):
    lines = run("gh", "api", "--paginate", path, "--jq", items).split("\n")
    return [json.loads(line) for line in lines if line.strip()]


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def issue_range(value):
    """The lowest and highest issue number that an argument names."""
    match = re.fullmatch(r"(\d+)|(\d+)-|-(\d+)|(\d+)-(\d+)", value)
    if not match:
        raise ValueError(value)
    one, from_, up_to, low, high = match.groups()
    if one:
        return int(one), int(one)
    if from_:
        return int(from_), math.inf
    if up_to:
        return 0, int(up_to)
    if int(low) > int(high):
        raise ValueError(value)
    return int(low), int(high)


def login(user):
    return (user or {}).get("login")


@functools.cache
def can_write(repo, user):
    path = f"repos/{repo}/collaborators/{user}/permission"
    result = subprocess.run(
        ["gh", "api", path, "--jq", ".permission"], capture_output=True, text=True, check=False
    )
    return result.returncode == 0 and result.stdout.strip() in ("admin", "write")


def is_trusted(repo, item):
    """Whether the author may push: membership or a read-only invitation is not enough."""
    association = item["author_association"]
    return association == "OWNER" or (
        association in INSIDERS and can_write(repo, login(item["user"]))
    )


def question_state(comments, trusted):
    """What the last word of a run on the issue leaves open; None without one.

    `waiting` for an answer, `answered`, or `set_aside` when nothing is left to
    do. Only people who may push can ask, close, or answer: anyone can write a
    marker.
    """
    marked = [
        i
        for i, c in enumerate(comments)
        if any(m in (c["body"] or "") for m in (QUESTION_MARKER, CLOSED_MARKER)) and trusted(c)
    ]
    if not marked:
        return None
    if any(OWN_COMMENT not in (c["body"] or "") and trusted(c) for c in comments[marked[-1] + 1 :]):
        return "answered"
    return "set_aside" if CLOSED_MARKER in comments[marked[-1]]["body"] else "waiting"


def is_ours(pr, me):
    return (
        not pr["isCrossRepository"]
        and login(pr["author"]) == me
        and pr["headRefName"].startswith(OWN_BRANCHES)
    )


def claimed_by_prs(prs, repo):
    claims = {}
    for pr in prs:
        numbers = {int(n) for n in TITLE_TAG_RE.findall(pr["title"])}
        numbers |= {
            issue["number"]
            for issue in pr["closingIssuesReferences"]
            if f"{issue['repository']['owner']['login']}/{issue['repository']['name']}".lower()
            == repo.lower()
        }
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
        if not OWN_WORKTREE_RE.fullmatch(name):
            claim(name, "worktree")
    return claims


def status(issue, our_prs, claims, comments_of, trusted):
    if not trusted(issue):
        return "untrusted_author"
    if our_prs:
        return "our_pr"
    if claims:
        return "in_progress"
    state = question_state(comments_of(issue["number"]), trusted) if issue["comments"] else None
    if state:
        return state
    return "waiting" if LABEL in {label["name"] for label in issue["labels"]} else "ready"


def filed_by_burndown(issue, me):
    return login(issue["user"]) == me and OWN_COMMENT in (issue["body"] or "")


def added_since(issues, start, me):
    """Issues that people opened after the start, without those a run filed itself."""
    return [
        i for i in issues if parse_time(i["created_at"]) > start and not filed_by_burndown(i, me)
    ]


def queue(args):
    repo = args.repo
    issues = paginated(f"repos/{repo}/issues?state=open&per_page=100")
    issues = [i for i in issues if "pull_request" not in i]
    named = {low for low, high in args.issues if low == high}
    wanted = set(named)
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
    if args.added_since:
        issues = added_since(issues, args.added_since, me)
    by_pr, by_branch = claimed_by_prs(prs, repo), claimed_by_branches()
    result = []
    for issue in issues:
        number = issue["number"]
        in_range = any(low <= number <= high for low, high in args.issues)
        if limited and number not in wanted and not in_range:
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
                "created_at": issue["created_at"],
                "filed_by_burndown": filed_by_burndown(issue, me),
                "labels": [label["name"] for label in issue["labels"]],
                "status": status(
                    issue,
                    our_prs,
                    claims,
                    lambda n: paginated(f"repos/{repo}/issues/{n}/comments?per_page=100"),
                    functools.partial(is_trusted, repo),
                ),
                "our_prs": our_prs,
                "claimed_by": claims,
                "assignees": [a["login"] for a in issue["assignees"]],
                "opening": body[:120],
                "paths": sorted(set(PATH_RE.findall(body.split("<details>")[0]))),
            }
        )
    missing = sorted(named - {i["number"] for i in result})
    ours = [{k: pr[k] for k in ("number", "title", "headRefName")} for pr in prs if is_ours(pr, me)]
    return {"issues": result, "not_open": missing, "our_open_prs": ours}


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


def run_id(item):
    match = RUN_ID_RE.search(item.get("detailsUrl") or item.get("targetUrl") or "")
    return int(match.group(1)) if match else None


def workflow_runs(repo, sha):
    """The workflow, event, and branch of each run on the commit, by run ID."""
    runs = paginated(f"repos/{repo}/actions/runs?head_sha={sha}&per_page=100", ".workflow_runs[]")
    return {r["id"]: (r["workflow_id"], r["event"], r["head_branch"]) for r in runs}


def without_replaced(rollup, runs):
    """Drop results that a newer run of the same workflow, for the same event and branch, replaces.

    A skipped result replaces nothing: a run started by a label must not hide
    the tests that failed on the push.
    """

    def key(item):
        origin = runs.get(run_id(item))
        return origin and (*origin, item.get("name") or item.get("context"))

    def replaced(item):
        return key(item) and any(
            key(other) == key(item) and run_id(other) > run_id(item) and bucket(other) != "not_run"
            for other in rollup
        )

    return [item for item in rollup if not replaced(item)]


def current_checks(repo, sha, rollup):
    if all(bucket(item) != "failing" for item in rollup):
        return rollup
    return without_replaced(rollup, workflow_runs(repo, sha))


def group_checks(rollup):
    groups = {"failing": [], "pending": [], "not_run": [], "passed": []}
    for item in rollup:
        groups[bucket(item)].append(
            {
                "name": item.get("name") or item.get("context"),
                "result": conclusion(item),
                "link": item.get("detailsUrl") or item.get("targetUrl"),
            }
        )
    return groups


def finished_at(item):
    for key in ("completedAt", "startedAt", "createdAt"):
        value = item.get(key)
        if value and not value.startswith("0001-"):
            return parse_time(value)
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
    return open_threads(threads, functools.partial(is_trusted, repo)), objectors


def open_threads(threads, trusted):
    """Unresolved threads, without the ones the viewer has drafted but not submitted."""
    return [
        {
            "thread_id": t["id"],
            "path": t["path"],
            "line": t["line"],
            "reply_to_comment_id": t["comments"]["nodes"][0]["databaseId"],
            "comments": [
                {
                    "author": login(c["author"]),
                    "trusted": trusted(
                        {"author_association": c["authorAssociation"], "user": c["author"]}
                    ),
                    "bot": (c["author"] or {}).get("__typename") == "Bot",
                    "url": c["url"],
                    "body": c["body"],
                }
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


def unanswered(reviews, comments, me, trusted):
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
        {
            "ack": ack,
            "author": login(i["user"]),
            "trusted": trusted(i),
            "bot": (i["user"] or {}).get("type") == "Bot",
            "url": i["html_url"],
            "body": i["body"],
        }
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


def split_reviewed(rollup):
    """The checks without the review status, and whether that status is set.

    It is no CI result: counted as one, it would make a PR look green before any
    check has run.
    """
    status = [i for i in rollup if i.get("context") == REVIEWED_STATUS]
    return (
        [i for i in rollup if i.get("context") != REVIEWED_STATUS],
        any(bucket(i) == "passed" for i in status),
    )


def is_reviewed(pr):
    """Whether the reviews saw the present head.

    The body names it, or it has the status that auto_merge.py sets, which also
    follows a review to the commit that only merged the base in.
    """
    return pr["reviewed_status"] or pr["headRefOid"] in REVIEWED_RE.findall(pr["body"] or "")


def blockers(pr, checks, settled, findings, objectors, foreign):
    fix, wait = [], []
    if not is_reviewed(pr):
        wait.append("unreviewed")
    if foreign:
        wait.append("foreign_commits")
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


def foreign_commits(repo, number, me):
    """Commits that another account made. One without an account is not listed.

    GitHub commits as web-flow when it merges the base in for `me`, the author.
    """
    return [
        c["sha"]
        for c in paginated(f"repos/{repo}/pulls/{number}/commits?per_page=100")
        if login(c["committer"]) not in (None, me)
        and not (login(c["committer"]) == "web-flow" and login(c["author"]) == me)
    ]


def commit_checks(repo, sha):
    runs = paginated(f"repos/{repo}/commits/{sha}/check-runs?per_page=100", ".check_runs[]")
    statuses = paginated(f"repos/{repo}/commits/{sha}/status?per_page=100", ".statuses[]")
    return [
        {
            "__typename": "CheckRun",
            "name": r["name"],
            "status": r["status"].upper(),
            "conclusion": (r["conclusion"] or "").upper(),
            "startedAt": r["started_at"],
            "completedAt": r["completed_at"],
            "detailsUrl": r["details_url"],
        }
        for r in runs
    ] + [
        {
            "__typename": "StatusContext",
            "context": s["context"],
            "state": s["state"].upper(),
            "createdAt": s["updated_at"],
            "targetUrl": s["target_url"],
        }
        for s in statuses
    ]


def settles_in(checks, settled):
    """Seconds until finished checks count as settled; None while that is unknown."""
    if checks["pending"] or settled is None:
        return None
    return max(0, math.ceil(SETTLE_SECONDS - settled))


def commit_result(checks, settled):
    if any(c["result"] != "CANCELLED" for c in checks["failing"]):
        return "red"
    if checks["failing"]:
        return "cancelled"
    if checks["pending"]:
        return "pending"
    if not checks["passed"]:
        return "no_checks"
    return "pending" if settled is None or settled < SETTLE_SECONDS else "green"


def split_scheduled(rollup, runs):
    """The checks that a schedule did not start, and those that it did.

    A scheduled workflow runs on whatever commit is the newest at that time, so
    its result does not say that this commit is at fault.
    """

    def scheduled(item):
        _, event, _ = runs.get(run_id(item), (None, None, None))
        return event == "schedule"

    return (
        [item for item in rollup if not scheduled(item)],
        [item for item in rollup if scheduled(item)],
    )


def commit(args):
    rollup = commit_checks(args.repo, args.sha)
    try:
        runs = workflow_runs(args.repo, args.sha)
    except SystemExit:
        if any(bucket(item) in ("pending", "failing") for item in rollup):
            raise
        runs = {}
    own, scheduled = split_scheduled(without_replaced(rollup, runs), runs)
    checks, scheduled = group_checks(own), group_checks(scheduled)
    settled = seconds_since_last_check(own, datetime.now(timezone.utc))
    return {
        "sha": args.sha,
        "ci": commit_result(checks, settled),
        "settles_in": settles_in(checks, settled),
        "checks": checks,
        "scheduled_failures": scheduled["failing"],
        "scheduled_pending": scheduled["pending"],
    }


def pull_request(args):
    repo, number = args.repo, args.number
    pr = gh_json(
        "pr", "view", str(number), "--repo", repo, "--json",
        "number,url,title,body,state,isDraft,headRefName,headRefOid,baseRefName,"
        "mergeable,mergeStateStatus,reviewDecision,statusCheckRollup,"
        "isCrossRepository,author,mergeCommit",
    )  # fmt: skip
    rollup, pr["reviewed_status"] = split_reviewed(pr.pop("statusCheckRollup") or [])
    if pr["state"] != "OPEN":
        return {"pr": pr, "gate": pr["state"].lower()}
    me = gh_json("api", "user")["login"]
    if not is_ours(pr, me):
        return {"pr": pr, "gate": "not_ours"}
    rollup = current_checks(repo, pr["headRefOid"], rollup)
    checks = group_checks(rollup)
    settled = seconds_since_last_check(rollup, datetime.now(timezone.utc))
    threads, objectors = review_state(repo, number)
    others = unanswered(
        paginated(f"repos/{repo}/pulls/{number}/reviews?per_page=100"),
        paginated(f"repos/{repo}/issues/{number}/comments?per_page=100"),
        me,
        functools.partial(is_trusted, repo),
    )
    foreign = foreign_commits(repo, number, me)
    fix, wait = blockers(pr, checks, settled, threads + others, objectors, foreign)
    del pr["body"]
    return {
        "pr": pr,
        "gate": "fix" if fix else "wait" if wait else "ready",
        "fix": fix,
        "wait": wait,
        "settles_in": settles_in(checks, settled),
        "changes_requested_by": objectors,
        "foreign_commits": foreign,
        "base_overlap": overlap_with_base(repo, pr["baseRefName"], pr["headRefOid"]),
        "checks": checks,
        "threads": threads,
        "comments": others,
    }


def arguments(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    queue_parser = commands.add_parser("queue")
    queue_parser.add_argument("--repo", required=True)
    queue_parser.add_argument("--search")
    queue_parser.add_argument("--added-since", type=parse_time, metavar="TIME")
    queue_parser.add_argument("issues", type=issue_range, nargs="*", metavar="ISSUE")
    queue_parser.set_defaults(handler=queue)
    pr_parser = commands.add_parser("pr")
    pr_parser.add_argument("--repo", required=True)
    pr_parser.add_argument("number", type=int)
    pr_parser.set_defaults(handler=pull_request)
    commit_parser = commands.add_parser("commit")
    commit_parser.add_argument("--repo", required=True)
    commit_parser.add_argument("sha")
    commit_parser.set_defaults(handler=commit)
    return parser.parse_args(argv)


def main():
    args = arguments()
    json.dump(args.handler(args), sys.stdout, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
