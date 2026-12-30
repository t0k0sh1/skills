#!/usr/bin/env python3
"""Hand pull requests to GitHub's auto-merge, in repositories set up for it.

Usage:
  auto_merge.py gate --repo OWNER/NAME
  auto_merge.py state --repo OWNER/NAME NUMBER
  auto_merge.py reviewed --repo OWNER/NAME NUMBER --sha SHA [--no-reserve | --hold | --again]
  auto_merge.py reserve --repo OWNER/NAME NUMBER --sha SHA [--again] [--method METHOD]
  auto_merge.py hold --repo OWNER/NAME NUMBER
  auto_merge.py advance --repo OWNER/NAME [--unreserved] NUMBER...

A branch is gated when the repository allows auto-merge and a rule on the branch
requires both the `reviewed` status and resolved conversations. Without a gate
nothing is written: reserving a merge that nothing holds up merges at once.

`gate` (for the default branch) and `state` only read. `reviewed` records that
the commit SHA was reviewed and reserves the merge. `reserve` reserves it for a
commit that has the status. The status is always set after the reservation, so
that GitHub does the merge: when nothing is missing, `gh pr merge --auto` would
merge by itself. While a commit waits for that, its status is pending with the
description HELD, which still counts as reviewed, so that a run that was cut off
can be repeated.

`hold` takes a reservation back because another pull request has to be merged
first, and `reviewed --hold` does the same before it sets the status, while
`--no-reserve` leaves a reservation as it is. A line with the time in the body
tells a hold from a reservation that somebody cancelled, which only `--again`
makes once more. Reserving removes the line.

`advance` merges the base branch into the one of the given pull requests that is
next, and only when nothing else is missing, so that the others are not updated
again after every merge. It also finishes an update that was cut off. Run it
inside a clone of the repository: the review is carried over only when the new
commit is exactly what Git makes of the merge.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from urllib.parse import quote

CONTEXT = "reviewed"
DESCRIPTION = "Reviewed by the harness plugin"
HELD = "Reviewed; held back until the merge is reserved"
ON_HOLD_RE = re.compile(r"^<!-- merge-on-hold (\S+) -->$\n?", re.MULTILINE)
HOLD_SECONDS = 120
PASSED = {"SUCCESS", "NEUTRAL", "SKIPPED"}
UPDATE_TRIES = 20
STALLED_SECONDS = 3600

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
      id number state body isDraft headRefOid baseRefName mergeable reviewDecision
      autoMergeRequest { enabledAt }
      timelineItems(last: 1, itemTypes: [
        AUTO_MERGE_ENABLED_EVENT, AUTO_SQUASH_ENABLED_EVENT, AUTO_REBASE_ENABLED_EVENT,
        AUTO_MERGE_DISABLED_EVENT
      ]) { nodes { __typename ... on AutoMergeDisabledEvent { createdAt } } }
      commits(last: 1) { nodes { commit { oid statusCheckRollup { id } } } }
    }
  }
}
"""

PAGE_QUERY = """
query($id: ID!, $after: String) {
  node(id: $id) {
    ... on %s {
      page: %s(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes { %s }
      }
    }
  }
}
"""

CONTEXTS = """
__typename
... on CheckRun { name conclusion startedAt isRequired(pullRequestNumber: %d) }
... on StatusContext { context state description createdAt isRequired(pullRequestNumber: %d) }
"""


def run(*command, payload=None):
    return subprocess.run(
        command,
        input=None if payload is None else json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )


def gh(*args, payload=None):
    result = run("gh", *args, payload=payload)
    if result.returncode != 0:
        sys.exit(f"gh {' '.join(args[:3])} failed: {result.stderr.strip()}")
    return result.stdout


def gh_json(*args):
    return json.loads(gh(*args))


def graphql(query, **variables):
    payload = {"query": query, "variables": variables}
    return json.loads(gh("api", "graphql", "--input", "-", payload=payload))["data"]


def connection(node_id, kind, field, selection):
    nodes, after = [], None
    while True:
        query = PAGE_QUERY % (kind, field, selection)
        page = graphql(query, id=node_id, after=after)["node"]["page"]
        nodes += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return nodes
        after = page["pageInfo"]["endCursor"]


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
    path = f"repos/{repo}/rules/branches/{quote(branch, safe='')}?per_page=100"
    result = run("gh", "api", "--paginate", "--slurp", path)
    if result.returncode == 0:
        pages = json.loads(result.stdout)
    elif "HTTP 403" in result.stderr and "Upgrade to" in result.stderr:
        # The plan of a private repository can leave rulesets out.
        pages = []
    else:
        sys.exit(f"reading the rules of {branch} failed: {result.stderr.strip()}")
    return missing_settings(settings["autoMergeAllowed"], [r for page in pages for r in page])


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def held_at(body, cancelled):
    """Whether the body says that this cancellation was only a hold.

    A cancellation long after the line was written is somebody else's.
    """
    match = ON_HOLD_RE.search((body or "").replace("\r", ""))
    if not match:
        return False
    try:
        after = (cancelled - parse_time(match.group(1))).total_seconds()
    except ValueError:
        return False
    return -HOLD_SECONDS <= after <= HOLD_SECONDS


def latest_checks(nodes):
    """The newest result of each required check, by name and kind."""
    latest = {}
    for node in nodes:
        run = node["__typename"] == "CheckRun"
        if (not run and node["context"] == CONTEXT) or not node["isRequired"]:
            continue
        at = (node["startedAt"] if run else node["createdAt"]) or "9999"
        state = (node["conclusion"] or "PENDING") if run else node["state"]
        key = (run, node["name"] if run else node["context"])
        if key not in latest or at >= latest[key][0]:
            latest[key] = (at, state)
    return {key: state for key, (_, state) in latest.items()}


def summary(pr, contexts, threads, now):
    """What a pull request still lacks, the update from its base left out."""
    status = next((c for c in contexts if c.get("context") == CONTEXT), None)
    held = bool(status) and status["state"] == "PENDING" and status["description"] == HELD
    reviewed = held or (bool(status) and status["state"] == "SUCCESS")
    lacks = []
    if pr["isDraft"]:
        lacks.append("draft")
    if not reviewed:
        lacks.append("not_reviewed")
    if not all(t["isResolved"] for t in threads):
        lacks.append("unresolved_threads")
    if pr["mergeable"] == "CONFLICTING":
        lacks.append("conflict")
    if pr["reviewDecision"] in ("REVIEW_REQUIRED", "CHANGES_REQUESTED"):
        lacks.append("approval")
    states = latest_checks(contexts).values()
    if any(state not in PASSED | {"PENDING", "EXPECTED"} for state in states):
        lacks.append("checks_failing")
    cancelled = next(
        (
            parse_time(e["createdAt"])
            for e in pr["timelineItems"]["nodes"]
            if e["__typename"] == "AutoMergeDisabledEvent"
        ),
        None,
    )
    on_hold = cancelled is not None and held_at(pr["body"], cancelled)
    since = parse_time(status["createdAt"]) if reviewed else now
    return {
        "id": pr["id"],
        "number": pr["number"],
        "state": pr["state"],
        "head": pr["headRefOid"],
        "base": pr["baseRefName"],
        "reserved": pr["autoMergeRequest"] is not None,
        "on_hold": on_hold,
        "taken_back": cancelled is not None and not on_hold,
        "reviewed": reviewed,
        "held": held,
        "reviewed_for": int((now - since).total_seconds()),
        "lacks": lacks,
    }


def load_pr(repo, number):
    owner, name = repo.split("/", 1)
    pr = graphql(PR_QUERY, owner=owner, name=name, number=number)["repository"]["pullRequest"]
    commit = pr["commits"]["nodes"][0]["commit"]
    if commit["oid"] != pr["headRefOid"]:
        sys.exit(f"#{number} is being pushed to; run this again")
    rollup = commit["statusCheckRollup"]
    selection = CONTEXTS % (number, number)
    contexts = (
        connection(rollup["id"], "StatusCheckRollup", "contexts", selection) if rollup else []
    )
    threads = connection(pr["id"], "PullRequest", "reviewThreads", "isResolved")
    return summary(pr, contexts, threads, datetime.now(timezone.utc))


def behind(repo, pr):
    path = f"repos/{repo}/compare/{quote(pr['base'], safe='')}...{pr['head']}"
    return int(gh("api", path, "--jq", ".behind_by")) > 0


def choose(prs):
    """The pull request to update, and the one that has to merge or fail before.

    `prs` are summaries with `behind`. One that lacks something is passed over,
    and so is one that has not merged long after its review although nothing
    seems to be missing, as when a required check never reports.
    """
    able = sorted((p for p in prs if not p["lacks"]), key=lambda p: p["number"])
    current = [p for p in able if not p["behind"] and p["reviewed_for"] < STALLED_SECONDS]
    if current:
        return None, current[0]["number"]
    waiting = [p for p in able if p["behind"]]
    return (waiting[0] if waiting else None), None


def write_status(repo, sha, description, value="success"):
    payload = {"state": value, "context": CONTEXT, "description": description}
    gh("api", "-X", "POST", f"repos/{repo}/statuses/{sha}", "--input", "-", payload=payload)


def is_reviewed_commit(repo, sha):
    statuses = gh_json("api", f"repos/{repo}/commits/{sha}/status?per_page=100")["statuses"]
    return any(
        s["context"] == CONTEXT
        and (s["state"] == "success" or (s["state"] == "pending" and s["description"] == HELD))
        for s in statuses
    )


def clean_merge_tree(first, second):
    """The tree of the merge as Git makes it, or None on a conflict or without the commits."""
    if run("git", "fetch", "--quiet", "origin", first, second).returncode != 0:
        return None
    result = run("git", "merge-tree", "--write-tree", first, second)
    return result.stdout.strip() if result.returncode == 0 else None


def only_took_in_base(repo, sha, base):
    """Whether GitHub made this commit by merging the base into a reviewed one.

    A conflict resolved on the website is committed by GitHub too, with whatever
    was typed there, so the content has to be that of the plain merge.
    """
    commit = gh_json("api", f"repos/{repo}/commits/{sha}")
    parents = [p["sha"] for p in commit["parents"]]
    signed = commit["commit"]["verification"]["verified"]
    by_github = signed and (commit["committer"] or {}).get("login") == "web-flow"
    if len(parents) != 2 or not by_github:
        return False
    path = f"repos/{repo}/compare/{parents[1]}...{quote(base, safe='')}"
    in_base = gh("api", path, "--jq", ".status").strip() in ("identical", "ahead")
    return (
        in_base
        and is_reviewed_commit(repo, parents[0])
        and clean_merge_tree(*parents) == commit["commit"]["tree"]["sha"]
    )


def gate(args):
    settings = load_repo(args.repo)
    missing = branch_missing(args.repo, settings, settings["defaultBranchRef"]["name"])
    return {"gated": not missing, "missing_settings": missing}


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


def write_hold(repo, number, wanted):
    """Add or remove the line of a hold, and leave the rest of the body as it is."""
    path = f"repos/{repo}/pulls/{number}"
    body = (gh_json("api", path)["body"] or "").replace("\r", "")
    changed = ON_HOLD_RE.sub("", body).rstrip()
    if wanted:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        changed += f"\n\n<!-- merge-on-hold {now} -->\n"
    gh("api", "-X", "PATCH", path, "--input", "-", payload={"body": changed})


def take_back(repo, pr):
    """Cancel a reservation, saying first that it is only on hold."""
    if pr["reserved"]:
        write_hold(repo, pr["number"], True)
        gh("pr", "merge", str(pr["number"]), "--repo", repo, "--disable-auto")


def request_merge(args, settings, pr):
    """Reserve the merge, and take it back when the PR moved to another base.

    Somebody who took a reservation back wants to decide on the merge, so only
    `--again` reserves it once more.
    """
    if "draft" in pr["lacks"] or (pr["taken_back"] and not args.again):
        return False
    if pr["reviewed"] and not pr["held"]:
        write_status(args.repo, args.sha, HELD, "pending")
    method = (args.method or settings["viewerDefaultMergeMethod"]).upper()
    graphql(RESERVE, id=pr["id"], sha=args.sha, method=method)
    base = gh_json("api", f"repos/{args.repo}/pulls/{args.number}")["base"]["ref"]
    if base != pr["base"]:
        gh("pr", "merge", str(args.number), "--repo", args.repo, "--disable-auto")
        write_status(args.repo, args.sha, DESCRIPTION)
        sys.exit(f"#{args.number} moved from {pr['base']} to {base}; nothing is reserved")
    if pr["on_hold"]:
        write_hold(args.repo, args.number, False)
    return True


def reviewed(args):
    settings = load_repo(args.repo)
    pr = open_at(args.repo, args.number, args.sha)
    default = settings["defaultBranchRef"]["name"]
    missing = branch_missing(args.repo, settings, pr["base"])
    marked = not missing or not branch_missing(args.repo, settings, default)
    if marked and args.hold:
        take_back(args.repo, pr)
    reserved = pr["reserved"] and not (marked and args.hold)
    if not missing and not reserved and not args.no_reserve and not args.hold:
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
    if missing:
        return {"gated": False, "missing_settings": missing, "reserved": False, "why": "not gated"}
    if not pr["reviewed"]:
        sys.exit(f"{args.sha} has no {CONTEXT} status")
    requested = not pr["reserved"] and request_merge(args, settings, pr)
    if requested or pr["held"]:
        write_status(args.repo, args.sha, DESCRIPTION)
    reserved = pr["reserved"] or requested
    why = None if reserved else "draft" if "draft" in pr["lacks"] else "taken back"
    return {"gated": True, "missing_settings": [], "reserved": reserved, "why": why}


def hold(args):
    pr = load_pr(args.repo, args.number)
    if pr["state"] != "OPEN":
        sys.exit(f"#{args.number} is {pr['state'].lower()}")
    take_back(args.repo, pr)
    return {"reserved": False, "was_reserved": pr["reserved"]}


def carry_over(repo, number, head, base):
    """Give the commit that only took the base in the status of the one before."""
    marked = only_took_in_base(repo, head, base)
    if marked:
        write_status(repo, head, "Reviewed before the base was merged in")
    return {"number": number, "head": head, "marked": marked}


def update(repo, pr):
    """Merge the base in on GitHub, and carry the review over to that commit."""
    if run("git", "merge-tree", "--write-tree", "HEAD", "HEAD").returncode != 0:
        sys.exit("advance needs Git 2.38 or newer, inside a clone; nothing was updated")
    path = f"repos/{repo}/pulls/{pr['number']}"
    payload = {"expected_head_sha": pr["head"]}
    gh("api", "-X", "PUT", f"{path}/update-branch", "--input", "-", payload=payload)
    for _ in range(UPDATE_TRIES):
        time.sleep(1)
        head = gh_json("api", path)["head"]["sha"]
        if head != pr["head"]:
            return carry_over(repo, pr["number"], head, pr["base"])
    sys.exit(f"GitHub has not updated #{pr['number']} yet; run this again")


def advance(args):
    settings = load_repo(args.repo)
    base = settings["defaultBranchRef"]["name"]
    missing = branch_missing(args.repo, settings, base)
    if missing:
        return {"gated": False, "missing_settings": missing}
    prs = [load_pr(args.repo, number) for number in args.numbers]
    prs = [
        p
        for p in prs
        if p["state"] == "OPEN" and p["base"] == base and (p["reserved"] or args.unreserved)
    ]
    finished = []
    for pr in prs:
        if "not_reviewed" in pr["lacks"]:
            carried = carry_over(args.repo, pr["number"], pr["head"], base)
            if carried["marked"]:
                pr["lacks"].remove("not_reviewed")
                finished.append(carried)
        pr["behind"] = not pr["lacks"] and behind(args.repo, pr)
    chosen, in_flight = choose(prs)
    return {
        "gated": True,
        "updated": update(args.repo, chosen) if chosen else None,
        "finished": finished,
        "in_flight": in_flight,
        "passed_over": {p["number"]: p["lacks"] for p in prs if p["lacks"]},
        "stalled": [
            p["number"]
            for p in prs
            if not p["lacks"] and not p["behind"] and p["reviewed_for"] >= STALLED_SECONDS
        ],
    }


def arguments(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)

    def command(name, handler):
        added = commands.add_parser(name)
        added.add_argument("--repo", required=True)
        added.set_defaults(handler=handler)
        return added

    command("gate", gate)
    command("state", state).add_argument("number", type=int)
    for name, handler in (("reviewed", reviewed), ("reserve", reserve)):
        added = command(name, handler)
        added.add_argument("number", type=int)
        added.add_argument("--sha", required=True)
        added.add_argument("--method", choices=("merge", "squash", "rebase"))
        either = added.add_mutually_exclusive_group()
        either.add_argument("--again", action="store_true")
        if name == "reviewed":
            either.add_argument("--no-reserve", action="store_true")
            either.add_argument("--hold", action="store_true")
    command("hold", hold).add_argument("number", type=int)
    added = command("advance", advance)
    added.add_argument("--unreserved", action="store_true")
    added.add_argument("numbers", type=int, nargs="+")
    return parser.parse_args(argv)


def main():
    args = arguments()
    json.dump(args.handler(args), sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
