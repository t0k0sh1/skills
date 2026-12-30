#!/usr/bin/env python3
"""Hand pull requests to GitHub's auto-merge, in repositories set up for it.

Usage:
  auto_merge.py state --repo OWNER/NAME NUMBER
  auto_merge.py reviewed --repo OWNER/NAME NUMBER --sha SHA [--no-reserve]
  auto_merge.py reserve --repo OWNER/NAME NUMBER --sha SHA [--method merge|squash|rebase]
  auto_merge.py advance --repo OWNER/NAME [--burndown]

A branch is gated when the repository allows auto-merge and a rule on the branch
requires both the `reviewed` status and resolved conversations. Without a gate
nothing is written: reserving a merge that nothing holds up merges at once.

`state` only reads. `reviewed` records that the commit SHA was reviewed and
reserves the merge. `reserve` reserves it for a commit that has the status. The
status is always set after the reservation, so that GitHub does the merge: when
nothing is missing, `gh pr merge --auto` would merge by itself. `advance` merges the base branch
into the one pull request that is next, and only when nothing else is missing,
so that the others are not updated again after every merge.
"""

import argparse
import json
import subprocess
import sys
import time

CONTEXT = "reviewed"
DESCRIPTION = "Reviewed by the harness plugin"
BURNDOWN = "burndown/"
PASSED = {"SUCCESS", "NEUTRAL", "SKIPPED"}
UPDATE_TRIES = 20

REPO_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    autoMergeAllowed viewerDefaultMergeMethod
    defaultBranchRef { name }
  }
}
"""

RESERVE = """
mutation($id: ID!, $sha: GitObjectID!, $method: PullRequestMergeMethod!) {
  enablePullRequestAutoMerge(
    input: {pullRequestId: $id, expectedHeadOid: $sha, mergeMethod: $method}
  ) { clientMutationId }
}
"""

PR_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      id number state isDraft headRefOid baseRefName mergeable
      autoMergeRequest { enabledAt }
      reviewThreads(first: 100) { totalCount nodes { isResolved } }
      commits(last: 1) { nodes { commit { oid statusCheckRollup {
        contexts(first: 100) { nodes {
          __typename
          ... on CheckRun {
            name status conclusion startedAt isRequired(pullRequestNumber: $number)
          }
          ... on StatusContext {
            context state createdAt isRequired(pullRequestNumber: $number)
          }
        } }
      } } } }
    }
  }
}
"""


def gh(*args, payload=None):
    result = subprocess.run(
        ["gh", *args],
        input=None if payload is None else json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        sys.exit(f"gh {' '.join(args[:3])} failed: {result.stderr.strip()}")
    return result.stdout


def graphql(query, **variables):
    payload = {"query": query, "variables": variables}
    return json.loads(gh("api", "graphql", "--input", "-", payload=payload))["data"]


def load_repo(repo):
    owner, name = repo.split("/", 1)
    return graphql(REPO_QUERY, owner=owner, name=name)["repository"]


def missing_settings(auto_merge_allowed, rules):
    """What keeps a branch from being gated; empty when it is."""
    contexts, conversations = set(), False
    for rule in rules:
        parameters = rule.get("parameters") or {}
        if rule["type"] == "required_status_checks":
            contexts |= {c["context"] for c in parameters["required_status_checks"]}
        if rule["type"] == "pull_request":
            conversations |= parameters["required_review_thread_resolution"]
    missing = []
    if not auto_merge_allowed:
        missing.append("auto-merge is not allowed")
    if CONTEXT not in contexts:
        missing.append(f"the status {CONTEXT} is not required")
    if not conversations:
        missing.append("resolved conversations are not required")
    return missing


def branch_missing(repo, settings, branch):
    if not settings["autoMergeAllowed"]:
        return missing_settings(False, [])
    pages = json.loads(
        gh("api", "--paginate", "--slurp", f"repos/{repo}/rules/branches/{branch}?per_page=100")
    )
    return missing_settings(True, [rule for page in pages for rule in page])


def latest_checks(nodes):
    """The newest result of each required check, by name and kind."""
    latest = {}
    for node in nodes:
        run = node["__typename"] == "CheckRun"
        if not node["isRequired"]:
            continue
        name = node["name"] if run else node["context"]
        at = (node["startedAt"] if run else node["createdAt"]) or "9999"
        state = (node["conclusion"] or "PENDING") if run else node["state"]
        key = (run, name)
        if key not in latest or at >= latest[key][0]:
            latest[key] = (at, state)
    return {key: state for key, (_, state) in latest.items()}


def summary(pr):
    """What a pull request still lacks, the update from its base left out."""
    commit = pr["commits"]["nodes"][0]["commit"]
    rollup = commit["statusCheckRollup"]
    checks = latest_checks(rollup["contexts"]["nodes"] if rollup else [])
    reviewed = checks.pop((False, CONTEXT), None) == "SUCCESS"
    threads = pr["reviewThreads"]
    unresolved = sum(not t["isResolved"] for t in threads["nodes"])
    lacks = []
    if pr["isDraft"]:
        lacks.append("draft")
    if not reviewed:
        lacks.append("not_reviewed")
    if unresolved or threads["totalCount"] > len(threads["nodes"]):
        lacks.append("unresolved_threads")
    if pr["mergeable"] == "CONFLICTING":
        lacks.append("conflict")
    if any(state not in PASSED | {"PENDING", "EXPECTED"} for state in checks.values()):
        lacks.append("checks_failing")
    return {
        "id": pr["id"],
        "number": pr["number"],
        "state": pr["state"],
        "head": pr["headRefOid"],
        "base": pr["baseRefName"],
        "reserved": pr["autoMergeRequest"] is not None,
        "reviewed": reviewed,
        "lacks": lacks,
    }


def load_pr(repo, number):
    owner, name = repo.split("/", 1)
    data = graphql(PR_QUERY, owner=owner, name=name, number=number)
    return summary(data["repository"]["pullRequest"])


def behind(repo, pr):
    path = f"repos/{repo}/compare/{pr['base']}...{pr['head']}"
    return int(gh("api", path, "--jq", ".behind_by")) > 0


def choose(prs):
    """The pull request to update, and the one that has to merge or fail before.

    `prs` are summaries with `behind`. One that lacks something is passed over,
    so that a failure or an open question does not hold up the others.
    """
    able = sorted((p for p in prs if not p["lacks"]), key=lambda p: p["number"])
    current = [p for p in able if not p["behind"]]
    if current:
        return None, current[0]["number"]
    return (able[0], None) if able else (None, None)


def write_status(repo, sha, description, value="success"):
    payload = {"state": value, "context": CONTEXT, "description": description}
    gh("api", "-X", "POST", f"repos/{repo}/statuses/{sha}", "--input", "-", payload=payload)


def state(args):
    settings = load_repo(args.repo)
    pr = load_pr(args.repo, args.number)
    missing = branch_missing(args.repo, settings, pr["base"])
    return {"gated": not missing, "missing_settings": missing, **pr}


def open_at(repo, number, sha):
    pr = load_pr(repo, number)
    if pr["state"] != "OPEN":
        sys.exit(f"#{number} is {pr['state'].lower()}")
    if pr["head"] != sha:
        sys.exit(f"#{number} is at {pr['head']}, not at {sha}: somebody pushed")
    return pr


def request_merge(args, settings, pr):
    if "draft" in pr["lacks"]:
        return False
    if pr["reviewed"]:
        write_status(args.repo, args.sha, "Held back until the merge is reserved", "pending")
    method = (args.method or settings["viewerDefaultMergeMethod"]).upper()
    graphql(RESERVE, id=pr["id"], sha=args.sha, method=method)
    return True


def reviewed(args):
    settings = load_repo(args.repo)
    pr = open_at(args.repo, args.number, args.sha)
    default = settings["defaultBranchRef"]["name"]
    missing = branch_missing(args.repo, settings, pr["base"])
    marked = not missing or not branch_missing(args.repo, settings, default)
    reserved = pr["reserved"]
    if not missing and not reserved and not args.no_reserve:
        reserved = request_merge(args, settings, pr)
    if marked:
        write_status(args.repo, args.sha, DESCRIPTION)
    return {
        "gated": not missing,
        "missing_settings": missing,
        "marked": marked,
        "reserved": reserved,
    }


def reserve(args):
    settings = load_repo(args.repo)
    pr = open_at(args.repo, args.number, args.sha)
    missing = branch_missing(args.repo, settings, pr["base"])
    if not missing and not pr["reviewed"]:
        sys.exit(f"{args.sha} has no {CONTEXT} status")
    reserved = not missing and pr["reserved"]
    if not missing and not reserved and request_merge(args, settings, pr):
        write_status(args.repo, args.sha, DESCRIPTION)
        reserved = True
    return {"gated": not missing, "missing_settings": missing, "reserved": reserved}


def update(repo, pr, base_sha):
    """Merge the base in on GitHub, and carry the review over to that commit."""
    number, old = pr["number"], pr["head"]
    path = f"repos/{repo}/pulls/{number}"
    payload = {"expected_head_sha": old}
    gh("api", "-X", "PUT", f"{path}/update-branch", "--input", "-", payload=payload)
    for _ in range(UPDATE_TRIES):
        time.sleep(1)
        head = json.loads(gh("api", path))["head"]["sha"]
        if head != old:
            break
    else:
        sys.exit(f"GitHub has not updated #{number} yet; run this again")
    commit = json.loads(gh("api", f"repos/{repo}/commits/{head}"))
    parents = [p["sha"] for p in commit["parents"]]
    by_github = (commit["committer"] or {}).get("login") == "web-flow"
    if len(parents) != 2 or parents[0] != old or not by_github:
        return {"number": number, "head": head, "marked": False}
    in_base = json.loads(gh("api", f"repos/{repo}/compare/{parents[1]}...{base_sha}"))
    marked = in_base["status"] in ("identical", "ahead", "behind")
    if marked:
        write_status(repo, head, f"Reviewed at {old[:12]}; only the base was merged in")
    return {"number": number, "head": head, "marked": marked}


def advance(args):
    settings = load_repo(args.repo)
    base = settings["defaultBranchRef"]["name"]
    missing = branch_missing(args.repo, settings, base)
    if missing:
        return {"gated": False, "missing_settings": missing}
    rows = json.loads(
        gh(
            "pr", "list", "--repo", args.repo, "--author", "@me", "--base", base,
            "--limit", "200", "--json", "number,headRefName,isCrossRepository",
        )
    )  # fmt: skip
    prs = [
        load_pr(args.repo, row["number"])
        for row in rows
        if not row["isCrossRepository"] and row["headRefName"].startswith(BURNDOWN) == args.burndown
    ]
    prs = [p for p in prs if p["reserved"] or args.burndown]
    for pr in prs:
        pr["behind"] = not pr["lacks"] and behind(args.repo, pr)
    chosen, in_flight = choose(prs)
    result = {
        "gated": True,
        "updated": None,
        "in_flight": in_flight,
        "passed_over": {p["number"]: p["lacks"] for p in prs if p["lacks"]},
    }
    if chosen:
        sha = json.loads(gh("api", f"repos/{args.repo}/commits/{base}"))["sha"]
        result["updated"] = update(args.repo, chosen, sha)
    return result


def arguments(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)

    def command(name, handler):
        added = commands.add_parser(name)
        added.add_argument("--repo", required=True)
        added.set_defaults(handler=handler)
        return added

    command("state", state).add_argument("number", type=int)
    for name, handler in (("reviewed", reviewed), ("reserve", reserve)):
        added = command(name, handler)
        added.add_argument("number", type=int)
        added.add_argument("--sha", required=True)
        added.add_argument("--method", choices=("merge", "squash", "rebase"))
        if name == "reviewed":
            added.add_argument("--no-reserve", action="store_true")
    command("advance", advance).add_argument("--burndown", action="store_true")
    return parser.parse_args(argv)


def main():
    args = arguments()
    json.dump(args.handler(args), sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
