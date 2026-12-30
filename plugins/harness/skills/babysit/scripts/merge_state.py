#!/usr/bin/env python3
"""Print what decides whether a pull request can be merged, as JSON. Read-only.

Usage: merge_state.py <pr-url>

Each gate is pass, fail, or wait (not known yet). Whether an unresolved thread
is a nit, and whether a review body or plain comment holds an open finding, is
a matter of reading, so the text is returned without a judgment. It can be long,
so it goes to a temporary file whose path is printed as `text_file`. The diff
goes to `diff_file`, which is null when GitHub refuses it, as it does for very
large diffs.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time

URL_RE = re.compile(r"^https://([^/\s]+)/([\w.-]+)/([\w.-]+)/pull/(\d+)(?:[/?#].*)?$")
SHA1_OR_SHA256 = r"(?:[0-9a-f]{64}|[0-9a-f]{40})"
AI_MARKER_RE = re.compile(
    rf"<!-- pr-review sha=({SHA1_OR_SHA256}) verdict=(?:open|fixed|withdrawn)"
    rf"(?: reviewed=({SHA1_OR_SHA256}))? -->"
)
NOT_RUN = {"SKIPPED", "NEUTRAL"}
MERGEABLE_TRIES = 4
REVIEWED_STATUS = "reviewed"

PR_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      id url title body state isDraft headRefOid headRefName isCrossRepository baseRefName
      mergeable mergeStateStatus reviewDecision
      author { login }
      commits(last: 1) { nodes { commit { id oid statusCheckRollup { id } } } }
    }
  }
}
"""

PAGE_QUERY = """
query($id: ID!, $after: String) {
  node(id: $id) {
    ... on %s {
      page: %s {
        pageInfo { hasNextPage endCursor }
        nodes { %s }
      }
    }
  }
}
"""

THREAD = """
isResolved isOutdated path line
comments(first: 100) { totalCount nodes { url body state createdAt author { login } } }
"""

CONTEXT = """
__typename
... on CheckRun {
  name status conclusion detailsUrl
  isRequired(pullRequestNumber: %d)
  checkSuite { databaseId }
}
... on StatusContext {
  context state targetUrl
  isRequired(pullRequestNumber: %d)
}
"""

SUITE = """
databaseId status conclusion
app { databaseId }
workflowRun { url event workflow { databaseId name } }
"""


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
    if result.returncode != 0 or payload.get("errors") or not payload.get("data"):
        messages = [e.get("message", "unknown error") for e in payload.get("errors") or []]
        sys.exit(
            "GitHub request failed: "
            + ("; ".join(messages) or result.stderr.strip() or "gh returned no data")
        )
    return payload["data"]


def connection(host, node_id, kind, field, selection):
    query = PAGE_QUERY % (kind, field, selection)
    nodes, after = [], None
    while True:
        page = graphql(host, query, id=node_id, after=after)["node"]["page"]
        if page is None:
            return nodes
        nodes += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return nodes
        after = page["pageInfo"]["endCursor"]


def save(text, suffix):
    with tempfile.NamedTemporaryFile(
        "w", prefix="merge-check-", suffix=suffix, delete=False, encoding="utf-8"
    ) as file:
        file.write(text)
    return file.name


def diff_file(target):
    host, owner, name, number = target
    result = subprocess.run(
        [
            "gh",
            "api",
            "--hostname",
            host,
            "-H",
            "Accept: application/vnd.github.diff",
            f"repos/{owner}/{name}/pulls/{number}",
        ],
        capture_output=True,
        check=False,
        text=True,
        errors="replace",
    )
    return save(result.stdout, ".diff") if result.returncode == 0 else None


def write_access(target, user):
    """Whether the user may push to the repository, or None when GitHub does not say."""
    host, owner, name, _ = target
    path = f"repos/{owner}/{name}/collaborators/{user}/permission"
    result = subprocess.run(
        ["gh", "api", "--hostname", host, path, "--jq", ".permission"],
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() in ("admin", "write")


def reviewers(reviews, head, pr_author, may_write):
    """Say who reviewed which commit. `by` is pr-review, bot, or person.

    A pr-review marker is text that anyone can write, so an entry with one also
    says whether its author may push (`can_write`) and opened the PR (`is_pr_author`).
    """
    result = []
    for review in reviews:
        comments = review["comments"]["nodes"]
        only_replies = comments and all(c["replyTo"] for c in comments)
        if review["state"] == "PENDING" or (
            review["state"] == "COMMENTED" and not review["body"].strip() and only_replies
        ):
            continue
        author = review["author"] or {}
        markers = (list(AI_MARKER_RE.finditer(c["body"])) for c in comments)
        marker = next((found[-1] for found in markers if found), None)
        covered = (marker and marker.group(2)) or (review["commit"] or {}).get("oid")
        by = "bot" if author.get("__typename") == "Bot" else "person"
        claim = {}
        if marker:
            owner = review["authorAssociation"] == "OWNER"
            claim = {
                "can_write": owner or may_write(author.get("login")),
                "is_pr_author": author.get("login") == pr_author,
            }
        result.append(
            {
                "author": author.get("login"),
                "by": "pr-review" if marker else by,
                "state": review["state"],
                "at": review["submittedAt"],
                "url": review["url"],
                "has_body": bool(review["body"].strip()),
                "line_comments": review["comments"]["totalCount"],
                "commit": covered,
                "on_head": covered == head,
                **claim,
            }
        )
    return result


def login(actor):
    return (actor or {}).get("login")


def load_pr(target):
    host, owner, name, number = target
    for attempt in range(MERGEABLE_TRIES):
        repository = graphql(host, PR_QUERY, owner=owner, name=name, number=number)["repository"]
        pr = repository["pullRequest"]
        if pr["state"] != "OPEN" or "UNKNOWN" not in (pr["mergeable"], pr["mergeStateStatus"]):
            break
        if attempt < MERGEABLE_TRIES - 1:
            time.sleep(3)
    return pr


def outcome(status, conclusion):
    if status != "COMPLETED":
        return "pending"
    if conclusion == "SUCCESS":
        return "passed"
    return "not_run" if conclusion in NOT_RUN else "failed"


def suite_key(suite):
    """Runs of one workflow for one event can supersede each other."""
    run = suite["workflowRun"]
    if run:
        return run["workflow"]["databaseId"], run["event"]
    return "app", (suite["app"] or {}).get("databaseId")


def superseded(entry, entries):
    """Whether another run of the same workflow and event replaces this result.

    A skipped result does not replace a failure: a run started by a label must
    not hide the tests that failed on the push. A cancelled job did not fail, so
    any newer run that did some work replaces it, whatever that run named or
    skipped.
    """
    related = [e for e in entries if e["key"] == entry["key"] and e is not entry]
    if entry["group"] == "not_run":
        return any(
            e["name"] == entry["name"] and (e["group"] != "not_run" or e["suite"] > entry["suite"])
            for e in related
        )
    newer = [e for e in related if e["suite"] > entry["suite"]]
    ran = [e for e in newer if e["group"] != "not_run"]
    if any(e["name"] == entry["name"] for e in ran):
        return True
    return bool(ran) and (entry["whole_run"] or entry["state"] == "CANCELLED")


def run_entries(contexts, suites):
    entries = []
    keys = {s["databaseId"]: suite_key(s) for s in suites}
    for item in contexts:
        suite = item["checkSuite"]["databaseId"]
        entries.append(
            {
                "key": keys.get(suite, ("suite", suite)),
                "suite": suite,
                "whole_run": False,
                "group": outcome(item["status"], item["conclusion"]),
                "name": item["name"],
                "state": item["conclusion"] or item["status"],
                "link": item["detailsUrl"],
                "required": item["isRequired"],
            }
        )
    for suite in suites:
        run = suite["workflowRun"]
        group = outcome(suite["status"], suite["conclusion"])
        # A job gets its check run only once it is ready to start, and a run that
        # waits for approval or fails to start has none.
        if (
            run
            and group in ("failed", "pending")
            and not any(e["suite"] == suite["databaseId"] and e["group"] == group for e in entries)
        ):
            entries.append(
                {
                    "key": suite_key(suite),
                    "suite": suite["databaseId"],
                    "whole_run": True,
                    "group": group,
                    "name": f"workflow: {run['workflow']['name']}",
                    "state": suite["conclusion"] or suite["status"],
                    "link": run["url"],
                    "required": None,
                }
            )
    return [e for e in entries if not superseded(e, entries)]


def checks(host, commit, number):
    contexts = []
    if commit["statusCheckRollup"]:
        contexts = connection(
            host,
            commit["statusCheckRollup"]["id"],
            "StatusCheckRollup",
            "contexts(first: 100, after: $after)",
            CONTEXT % (number, number),
        )
    suites = connection(
        host, commit["id"], "Commit", "checkSuites(first: 100, after: $after)", SUITE
    )
    entries = run_entries([c for c in contexts if c["__typename"] == "CheckRun"], suites)
    reviewed = False
    for item in contexts:
        if item["__typename"] == "StatusContext" and item["context"] == REVIEWED_STATUS:
            # Not a CI result: counted as one, it would make the PR look green
            # before any check has run.
            reviewed = item["state"] == "SUCCESS"
        elif item["__typename"] == "StatusContext":
            group = {"SUCCESS": "passed", "PENDING": "pending", "EXPECTED": "pending"}.get(
                item["state"], "failed"
            )
            entries.append(
                {
                    "group": group,
                    "name": item["context"],
                    "state": item["state"],
                    "link": item["targetUrl"],
                    "required": item["isRequired"],
                }
            )
    result = {"failed": [], "pending": [], "not_run": [], "passed": []}
    for entry in entries:
        result[entry["group"]].append({k: entry[k] for k in ("name", "state", "link", "required")})
    return result, reviewed


def ci_gate(ci):
    if ci["failed"]:
        return "fail", "not green: " + ", ".join(
            f"{c['name']} ({c['state']})" for c in ci["failed"]
        )
    if ci["pending"]:
        return "wait", "pending: " + ", ".join(c["name"] for c in ci["pending"])
    if not ci["passed"]:
        return "wait", "no check has passed on the head commit; nothing shows that CI is green"
    return "pass", f"{len(ci['passed'])} passed"


def merge_gate(pr, ci):
    """GitHub's own rules on the base branch, apart from conflicts and drafts.

    mergeStateStatus names one cause at a time, so the review decision is read
    on its own: a conflict would otherwise hide a missing approval.
    """
    status = pr["mergeStateStatus"]
    causes = []
    if pr["reviewDecision"] == "REVIEW_REQUIRED":
        causes.append("an approving review is required")
    if pr["reviewDecision"] == "CHANGES_REQUESTED":
        causes.append("changes are requested")
    if status == "BEHIND":
        causes.append("the base branch requires the head to be up to date, and it is behind")
    if causes:
        return "fail", "; ".join(causes)
    if status == "BLOCKED":
        if ci["pending"]:
            return "wait", "blocked while checks are pending"
        return "fail", (
            "a branch rule blocks the merge. GitHub does not say which: a failed "
            "check, a required check that never reported, or a rule that every "
            "conversation is resolved, nits included, are the usual ones"
        )
    if status == "UNKNOWN":
        return "wait", "GitHub has not computed the merge state yet"
    return "pass", status


def comment_text(connection_page):
    nodes = connection_page["nodes"]
    return {
        "comments_not_shown": connection_page["totalCount"] - len(nodes),
        "comments": [
            {"author": login(c["author"]), "at": c["createdAt"], "body": c["body"]} for c in nodes
        ],
    }


def thread_text(thread):
    return {
        "path": thread["path"],
        "line": thread["line"],
        "outdated": thread["isOutdated"],
        "url": thread["comments"]["nodes"][0]["url"],
        **comment_text(thread["comments"]),
    }


def pr_url(value):
    match = URL_RE.match(value)
    if not match:
        raise argparse.ArgumentTypeError("expected https://<host>/<owner>/<repo>/pull/<number>")
    host, owner, name, number = match.groups()
    return host, owner, name, int(number)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url", type=pr_url)
    target = parser.parse_args().url
    host, number = target[0], target[3]

    pr = load_pr(target)
    pr_id = pr.pop("id")
    commit = pr.pop("commits")["nodes"][0]["commit"]
    pr["author"] = login(pr["author"])
    body = pr.pop("body")
    if pr["state"] != "OPEN":
        json.dump({"pr": pr}, sys.stdout, indent=2, ensure_ascii=False)
        print()
        return

    def of_pr(field, selection):
        return connection(host, pr_id, "PullRequest", field, selection)

    ci, reviewed = checks(host, commit, number)
    # The viewer's own unsubmitted draft comments come back as threads too.
    threads = [
        t
        for t in of_pr("reviewThreads(first: 50, after: $after)", THREAD)
        if t["comments"]["nodes"] and t["comments"]["nodes"][0]["state"] != "PENDING"
    ]
    reviews = of_pr(
        "reviews(first: 100, after: $after)",
        "url body state submittedAt isMinimized authorAssociation author { __typename login } "
        "commit { oid } "
        "comments(first: 50) { totalCount nodes { body replyTo { id } } }",
    )
    issues = of_pr(
        "closingIssuesReferences(first: 20, after: $after)",
        "url title body comments(last: 50) "
        "{ totalCount nodes { body createdAt author { login } } }",
    )
    diff = diff_file(target)
    comments = of_pr(
        "comments(first: 100, after: $after)", "url body createdAt isMinimized author { login }"
    )
    opinions = of_pr(
        "latestOpinionatedReviews(first: 100, after: $after)", "url state author { login }"
    )

    if load_pr(target)["headRefOid"] != pr["headRefOid"] or commit["oid"] != pr["headRefOid"]:
        sys.exit("The head moved while reading the PR. Run the command again.")

    objections = [r for r in opinions if r["state"] == "CHANGES_REQUESTED"]
    gates = {
        "not_draft": ("fail", "the PR is a draft") if pr["isDraft"] else ("pass", ""),
        "no_conflict": {
            "MERGEABLE": ("pass", ""),
            "CONFLICTING": ("fail", f"conflicts with {pr['baseRefName']}"),
        }.get(pr["mergeable"], ("wait", "GitHub has not computed it yet")),
        "ci_green": ci_gate(ci),
        "no_changes_requested": (
            ("fail", "; ".join(f"{login(r['author'])}: {r['url']}" for r in objections))
            if objections
            else ("pass", "")
        ),
        "branch_rules": merge_gate(pr, ci),
    }
    unresolved = [t for t in threads if not t["isResolved"]]
    outside = [
        {
            "kind": "review",
            "author": login(r["author"]),
            "at": r["submittedAt"],
            "state": r["state"],
            "url": r["url"],
            "body": r["body"],
        }
        for r in reviews
        if r["body"].strip() and r["state"] != "PENDING" and not r["isMinimized"]
    ]
    outside += [
        {
            "kind": "comment",
            "author": login(c["author"]),
            "at": c["createdAt"],
            "url": c["url"],
            "body": c["body"],
        }
        for c in comments
        if not c["isMinimized"]
    ]

    text = {
        "pr_body": body,
        "linked_issues": [
            {"url": i["url"], "title": i["title"], "body": i["body"], **comment_text(i["comments"])}
            for i in issues
        ],
        "unresolved_threads": [thread_text(t) for t in unresolved],
        "resolved_threads": [thread_text(t) for t in threads if t["isResolved"]],
        "outside_threads": sorted(outside, key=lambda entry: entry["at"]),
    }

    json.dump(
        {
            "pr": pr,
            "gates": {name: {"status": s, "detail": d} for name, (s, d) in gates.items()},
            "checks": {
                "failed": ci["failed"],
                "pending": ci["pending"],
                "not_run": ci["not_run"],
                "passed": len(ci["passed"]),
            },
            "reviewed_status": reviewed,
            "threads": {"total": len(threads), "unresolved": len(unresolved)},
            "outside_threads": len(outside),
            "reviews": reviewers(
                reviews, pr["headRefOid"], pr["author"], lambda user: write_access(target, user)
            ),
            "text_file": save(json.dumps(text, indent=2, ensure_ascii=False), ".json"),
            "diff_file": diff,
        },
        sys.stdout,
        indent=2,
        ensure_ascii=False,
    )
    print()


if __name__ == "__main__":
    main()
