#!/usr/bin/env python3
"""Return to the default branch after a merge and delete the merged branches.

Usage: tidy.py --everywhere | --local | --after-merge NUMBER... [--repo OWNER/REPO]

With --local it pulls the current branch, fast-forward only, and deletes local
branches: it neither switches branches nor changes anything on a remote. With
--everywhere it also deletes branches on origin, and refuses to run in a linked
worktree. With --after-merge it returns to the default branch only from the branch
of one of these merged pull requests, and stays, without a pull, on a branch that
somebody still works on; it deletes local branches only, except the
`babysit/<number>` ones of a watch in another worktree, and refuses to run in a
linked worktree. Under `for_everywhere` it lists what --everywhere would still do for
the branches of these pull requests and what has to happen first, or null when that
could not be found out, and under `kept_by_everywhere` those that --everywhere would
keep too. --repo names the repository of these pull requests when it is not origin,
as for a fork. Without a mode, it exits with an error and changes nothing.

Acts on the repository of the current directory and its `origin` remote without
asking, and prints what it did as JSON. A branch is deleted only when its work
is known to be merged; every other branch is listed under `kept` with a reason.
Each deletion is announced on stderr with its SHA before it happens, so that an
interrupted run still shows what to restore.
"""

import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

PR_FIELDS = (
    "number,url,state,headRefOid,headRepositoryOwner,baseRefName,mergeCommit,author,mergedBy"
)
LONG_LIVED_RE = re.compile(
    r"(main|master|trunk|dev|develop|development|staging|stage|"
    r"prod|production|gh-pages|releases?([/-].*)?)$",
    re.IGNORECASE,
)
OWN_WORK_RE = re.compile(r"(commit|cherry-pick|revert|am)\b")
SCP_URL_RE = re.compile(r"^(?:[^@/]+@)?([^:/]+):(?!//)(.+)$")
WATCH_BRANCH_RE = re.compile(r"babysit/\d+")
CHANGED = "it changed while it was being checked"
JUDGED_AGAIN = (
    ("could not be checked", "this is solved: {reason}"),
    ("deletion failed", "this is solved: {reason}"),
    ("it is checked out in a worktree", "that worktree is removed or on another branch"),
    ("has an open PR", "GitHub shows no open PR for it"),
    ("a babysit watch may still use it", "that watch has ended"),
    (CHANGED, None),
)
JOBS = 8


class CommandError(Exception):
    pass


def execute(*args):
    return subprocess.run(args, capture_output=True, text=True, check=False)


def run(*args):
    done = execute(*args)
    if done.returncode:
        raise CommandError(done.stderr.strip() or f"{args[0]} exited with {done.returncode}")
    return done.stdout.strip("\n")


def succeeds(*args):
    return execute(*args).returncode == 0


def heads(prefix):
    out = run("git", "for-each-ref", "--format=%(refname)%09%(objectname)%09%(symref)", prefix)
    rows = (line.split("\t") for line in out.splitlines())
    return {name[len(prefix) :]: oid for name, oid, symref in rows if not symref}


def contains(descendant, tip):
    if descendant == tip:
        return True
    if not succeeds("git", "cat-file", "-e", f"{descendant}^{{commit}}") and not succeeds(
        "git", "fetch", "--quiet", "--no-write-fetch-head", "origin", descendant
    ):
        return False
    return succeeds("git", "merge-base", "--is-ancestor", tip, descendant)


def has_own_work(branch):
    log = execute("git", "reflog", "show", "--format=%gs", f"refs/heads/{branch}", "--")
    return any(OWN_WORK_RE.match(line) for line in log.stdout.splitlines())


def login(user):
    return (user or {}).get("login")


def origin_slug():
    """Return HOST/OWNER/REPO, with an SSH host alias resolved to the real host."""
    url = run("git", "remote", "get-url", "origin")
    scp = SCP_URL_RE.match(url)
    if scp:
        host, path, ssh = scp[1], scp[2], True
    else:
        parsed = urlparse(url)
        host, path, ssh = parsed.hostname, parsed.path, parsed.scheme == "ssh"
    if not host:
        raise CommandError(f"origin is not a GitHub URL: {url}")
    if ssh:
        config = dict(
            line.split(" ", 1) for line in run("ssh", "-G", host).splitlines() if " " in line
        )
        host = config.get("hostname", host)
        if host == "ssh.github.com":
            host = "github.com"
    return f"{host}/{path.strip('/').removesuffix('.git')}"


class GitHub:
    def __init__(self):
        slug = origin_slug()
        host = slug.split("/")[0]
        info = json.loads(
            run("gh", "repo", "view", slug, "--json", "nameWithOwner,owner,parent,defaultBranchRef")
        )
        self.host = host
        self.origin = f"{host}/{info['nameWithOwner']}"
        self.owner = login(info["owner"])
        self.default = info["defaultBranchRef"]["name"]
        self.defaults = {self.origin: self.default}
        self.parent = None
        if info["parent"]:
            parent = info["parent"]
            self.parent = f"{host}/{login(parent['owner'])}/{parent['name']}"
            self.defaults[self.parent] = run(
                "gh",
                "repo",
                "view",
                self.parent,
                "--json",
                "defaultBranchRef",
                "--jq",
                ".defaultBranchRef.name",
            )
        self.me = self.api("user", ".login")

    def api(self, path, jq):
        return run("gh", "api", "--hostname", self.host, path, "--jq", jq)

    def prs_from(self, branch, repos=None):
        return [
            {**pr, "repo": repo}
            for repo in repos or self.defaults
            for pr in json.loads(
                run(
                    "gh",
                    "pr",
                    "list",
                    "-R",
                    repo,
                    "--head",
                    branch,
                    "--state",
                    "all",
                    "--limit",
                    "100",
                    "--json",
                    PR_FIELDS,
                )
            )
        ]

    def heads_of(self, numbers, repo):
        """Return the head branches of these PRs and whether each is on origin.

        A branch of another fork counts only when the local one of its name holds its work.
        """
        heads_ = {}
        for number in numbers:
            fields = "headRefName,headRefOid,headRepositoryOwner"
            pr = json.loads(run("gh", "pr", "view", str(number), "-R", repo, "--json", fields))
            name, head = pr["headRefName"], pr["headRefOid"]
            tip = heads("refs/heads/").get(name)
            if self.from_origin(pr):
                heads_[name] = True
            elif tip and (contains(head, tip) or contains(tip, head)):
                heads_.setdefault(name, False)
        return heads_

    def is_base(self, branch):
        return any(
            run(
                "gh",
                "pr",
                "list",
                "-R",
                repo,
                "--base",
                branch,
                "--state",
                "all",
                "--limit",
                "1",
                "--json",
                "number",
            )
            != "[]"
            for repo in self.defaults
        )

    def protected_branches(self):
        repo = self.origin.split("/", 1)[1]
        return set(
            run(
                "gh",
                "api",
                "--hostname",
                self.host,
                "--paginate",
                f"repos/{repo}/branches?protected=true&per_page=100",
                "--jq",
                ".[].name",
            ).splitlines()
        )

    def parent_head(self):
        repo = self.parent.split("/", 1)[1]
        return self.api(f"repos/{repo}/commits/{self.defaults[self.parent]}", ".sha")

    def mine(self, pr):
        return self.me in (login(pr["author"]), login(pr["mergedBy"]))

    def from_origin(self, pr):
        return login(pr["headRepositoryOwner"]) == self.owner

    def landed(self, pr, remotes, seen=()):
        """Whether the merged PR's work is in a default branch or a branch still on origin."""
        base, repo = pr["baseRefName"], pr["repo"]
        if base == self.defaults[repo]:
            return True
        commit = (pr["mergeCommit"] or {}).get("oid")
        if not commit or (repo, base) in seen:
            return False
        targets = [remotes[self.default]]
        if repo == self.origin and base in remotes:
            targets.append(remotes[base])
        if any(contains(target, commit) for target in targets):
            return True
        return any(
            parent["state"] == "MERGED"
            and contains(parent["headRefOid"], commit)
            and self.landed(parent, remotes, (*seen, (repo, base)))
            for parent in self.prs_from(base, [repo])
        )


def long_lived(github, name, prs, protected):
    """Return why a merged branch looks like one that is meant to stay, or None."""
    if name in protected:
        return "it is protected"
    if LONG_LIVED_RE.match(name):
        return "its name is that of a long-lived branch"
    if len({pr["headRefOid"] for pr in prs if pr["state"] == "MERGED"}) > 1:
        return "it was merged more than once, like a long-lived branch"
    if github and github.is_base(name):
        return "other PRs target it"
    return None


def judge_remote(github, name, tip, remotes, protected):
    """Return (delete, reason, merged PR URL)."""
    prs = [pr for pr in github.prs_from(name) if github.from_origin(pr)]
    if any(pr["state"] == "OPEN" for pr in prs):
        return False, "has an open PR", None
    merged = [pr for pr in prs if pr["state"] == "MERGED"]
    if not merged:
        return False, "no merged PR", None
    covering = [pr for pr in merged if contains(pr["headRefOid"], tip)]
    if not covering:
        return False, "has commits that are not in its merged PR", merged[0]["url"]
    landed = [pr for pr in covering if github.landed(pr, remotes)]
    if not landed:
        return (
            False,
            f"merged into {covering[0]['baseRefName']}, which never reached the default branch",
            covering[0]["url"],
        )
    url = landed[0]["url"]
    if not any(github.mine(pr) for pr in landed):
        return False, "someone else's merged PR", url
    stays = long_lived(github, name, prs, protected)
    if stays:
        return False, stays, url
    return True, "PR merged", url


def judge_local(github, name, tip, main_oid, remotes, protected, on_remote):
    """Return (delete, reason, merged PR URL)."""
    prs = github.prs_from(name) if github else []
    if any(
        pr["state"] == "OPEN" and (github.from_origin(pr) or pr["headRefOid"] == tip) for pr in prs
    ):
        return False, "has an open PR", None
    landed = [
        pr
        for pr in prs
        if pr["state"] == "MERGED"
        and contains(pr["headRefOid"], tip)
        and github.landed(pr, remotes)
    ]
    url = landed[0]["url"] if landed else None
    if not landed and not contains(main_oid, tip):
        ahead = run("git", "rev-list", "--count", f"{main_oid}..{tip}")
        return False, f"{ahead} commit(s) not known to be merged", None
    stays = long_lived(github, name, [pr for pr in prs if github.from_origin(pr)], protected)
    if stays:
        return False, stays, url
    if landed:
        return True, "PR merged", url
    if on_remote:
        return False, "still on origin, and no merged PR", None
    if not has_own_work(name):
        return False, "no commits of its own yet", None
    return True, "contained in the default branch", None


def judge_all(judge, branches):
    def one(item):
        try:
            return judge(*item)
        except CommandError as error:
            return False, f"could not be checked: {error}", None

    with ThreadPoolExecutor(JOBS) as pool:
        return list(zip(branches.items(), pool.map(one, branches.items())))


def announce(where, row):
    print(f"deleting {where} branch {row['branch']} at {row['sha']}", file=sys.stderr, flush=True)


def in_linked_worktree():
    dirs = run("git", "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir")
    git_dir, common_dir = dirs.splitlines()
    return git_dir != common_dir


def fast_forward(target):
    run("git", "merge", "--quiet", "--ff-only", "--no-autostash", "--no-overwrite-ignore", target)


def switch_and_update(default, main_ref, result):
    branch = run("git", "branch", "--show-current")
    if not branch:
        head = run("git", "rev-parse", "HEAD")
        result["started_on"] = f"detached HEAD at {head}"
        if not run("git", "for-each-ref", "--count=1", "--contains", head):
            raise CommandError(f"HEAD is detached at {head}, whose commits are on no branch")
    if branch != default:
        switch = ("git", "switch", "--quiet", "--no-overwrite-ignore")
        if default in heads("refs/heads/"):
            run(*switch, default)
        else:
            run(*switch, "--track", "-c", default, f"origin/{default}")
    fast_forward(main_ref)


def reason_to_stay(github, default, numbers, repo):
    """Return why the checkout must not leave its branch, or None."""
    branch = run("git", "branch", "--show-current")
    if branch == default:
        return None
    if not branch:
        return "HEAD is detached"
    merged = [
        pr
        for pr in (github.prs_from(branch) if github else [])
        if pr["number"] in numbers
        and pr["repo"].lower() == repo.lower()
        and pr["state"] == "MERGED"
    ]
    if not merged:
        return f"{branch} is not known to be the branch of a merged PR of this watch"
    if not any(contains(pr["headRefOid"], "HEAD") for pr in merged):
        return f"{branch} has commits that are not in its merged PR"
    if run("git", "status", "--porcelain", "--untracked-files=no"):
        return "tracked files have uncommitted changes"
    return None


def pull(default, result):
    """Fast-forward the current branch to its upstream, if it has one that still exists."""
    branch = run("git", "branch", "--show-current")
    remote, ref = (
        execute("git", "config", f"branch.{branch}.{key}").stdout.strip()
        for key in ("remote", "merge")
    )
    if not (branch and remote and ref):
        result["pulled"] = "nothing: no upstream branch"
        return
    if ref == f"refs/heads/{default}" and branch != default and has_own_work(branch):
        # Moved onto the default branch, it would no longer be recognized as its merged PR's.
        result["pulled"] = f"nothing: {branch} has its own commits and its upstream is {default}"
        return
    if execute("git", "ls-remote", "--exit-code", remote, ref).returncode == 2:
        result["pulled"] = "nothing: the upstream branch is gone"
        return
    before = run("git", "rev-parse", "--short", "HEAD")
    # The upstream may be a URL, which has no remote-tracking branch, so use FETCH_HEAD.
    run("git", "fetch", "--quiet", remote, ref)
    fast_forward("FETCH_HEAD")
    after = run("git", "rev-parse", "--short", "HEAD")
    result["pulled"] = "already up to date" if before == after else f"{before}..{after}"


def delete_remote(rows, result):
    if not rows:
        return
    for row in rows:
        announce("remote", row)
    leases = [f"--force-with-lease=refs/heads/{row['branch']}:{row['sha']}" for row in rows]
    done = execute(
        "git",
        "push",
        "--porcelain",
        "--no-verify",
        *leases,
        "origin",
        *(f":refs/heads/{row['branch']}" for row in rows),
    )
    status = {}
    for line in done.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            status[parts[1].split(":", 1)[-1]] = (parts[0], parts[2])
    for row in rows:
        flag, detail = status.get(f"refs/heads/{row['branch']}", ("!", done.stderr.strip()))
        if flag == "-":
            result["deleted_remote"].append(row)
        else:
            result["kept"].append({**row, "reason": f"deletion failed: {detail}"})


def delete_local(rows, result):
    in_use = {
        line.removeprefix("branch refs/heads/")
        for line in run("git", "worktree", "list", "--porcelain").splitlines()
        if line.startswith("branch ")
    }
    for row in rows:
        if row["branch"] in in_use:
            row["reason"] += ", but it is checked out in a worktree"
            result["kept"].append(row)
            continue
        if heads("refs/heads/").get(row["branch"]) != row["sha"]:
            result["kept"].append({**row, "reason": CHANGED})
            continue
        announce("local", row)
        try:
            run("git", "branch", "--quiet", "-D", "--", row["branch"])
            result["deleted_local"].append(row)
        except CommandError as error:
            result["kept"].append({**row, "reason": f"deletion failed: {error}"})


def split(where, verdicts, result):
    """Record the branches to keep and return the rows to delete."""
    doomed = []
    for (name, tip), (delete, reason, pr) in verdicts:
        row = {"branch": name, "where": where, "sha": tip, "reason": reason, "pr": pr}
        (doomed if delete else result["kept"]).append(row)
    return doomed


def judge_left_on_origin(names, judge, others, result):
    """Judge the branches of these names that origin still has, and delete none."""
    watched = {name: tip for name, tip in others.items() if name in names}
    if not watched:
        return []
    refs = [f"refs/heads/{name}" for name in watched]
    lines = run("git", "ls-remote", "origin", *refs).splitlines()
    now = {ref: tip for tip, ref in (line.split("\t") for line in lines)}
    verdicts = []
    for (name, tip), verdict in judge_all(judge, watched):
        if f"refs/heads/{name}" in now:
            moved = now[f"refs/heads/{name}"] != tip
            verdicts.append(((name, tip), (False, CHANGED, None) if moved else verdict))
    return split("remote", verdicts, result)


def work_for_everywhere(names, default, main_oid, deletable, result):
    """Return what --everywhere would still do for these branches, and what has to happen first."""
    branch = run("git", "branch", "--show-current")
    other_work = branch != default and branch not in names
    work = []
    first = None
    if result["stayed"]:
        first = f"settled: {result['stayed']}"
    elif branch != default or not contains("HEAD", main_oid):
        first = "what `problems` says about it is fixed"
    if first and not other_work:
        work.append({"does": f"switch to {default} and update it", "after": [first]})
    for row in deletable:
        work.append({"does": f"delete {row['branch']} on origin", "after": []})
    for row in result["kept"]:
        if row["branch"] not in names:
            continue
        place = "on origin" if row["where"] == "remote" else "locally"
        first = [after for text, after in JUDGED_AGAIN if text in row["reason"]][:1]
        if not first:
            result["kept_by_everywhere"].append(row)
        elif (row["where"], row["branch"]) != ("local", branch):
            after = [text.format(reason=row["reason"]) for text in first if text]
            work.append({"does": f"judge {row['branch']} {place} again", "after": after})
    if other_work:
        for item in work:
            item["after"].append(f"the work on {branch or 'the detached HEAD'} is done")
    return work


def tidy(github, default, local_only, after_merge, repo, result):
    main_ref = f"refs/remotes/origin/{default}"
    main_oid = run("git", "rev-parse", main_ref)
    if after_merge:
        result["stayed"] = None
        result["for_everywhere"] = None
        result["kept_by_everywhere"] = []
        try:
            result["stayed"] = reason_to_stay(github, default, after_merge, repo)
            if not result["stayed"]:
                switch_and_update(default, main_ref, result)
        except CommandError as error:
            result["problems"].append(f"could not switch to {default} or update it: {error}")
    elif local_only:
        try:
            pull(default, result)
        except CommandError as error:
            result["problems"].append(f"could not pull the current branch: {error}")
    else:
        try:
            switch_and_update(default, main_ref, result)
        except CommandError as error:
            result["problems"].append(f"could not switch to {default} or update it: {error}")

    remotes = heads("refs/remotes/origin/")
    others = {name: tip for name, tip in remotes.items() if name != default}
    on_remote = set(others)
    protected = set()
    if github:
        if github.parent and not contains(main_oid, github.parent_head()):
            result["problems"].append(
                f"origin/{default} is behind {github.parent}, so {default} may lack the merged "
                "work until the fork is synced"
            )
        protected = github.protected_branches()

    def judge_on_origin(name, tip):
        return judge_remote(github, name, tip, remotes, protected)

    if github and not local_only:
        delete_remote(split("remote", judge_all(judge_on_origin, others), result), result)
        on_remote = {row["branch"] for row in result["kept"]}

    locals_ = {name: tip for name, tip in heads("refs/heads/").items() if name != default}

    def judge(name, tip):
        if after_merge and WATCH_BRANCH_RE.fullmatch(name):
            return False, "a babysit watch may still use it", None
        return judge_local(github, name, tip, main_oid, remotes, protected, name in on_remote)

    delete_local(
        split(
            "local",
            judge_all(judge, locals_),
            result,
        ),
        result,
    )
    if github and after_merge:
        names = github.heads_of(after_merge, repo)
        names.pop(default, None)
        pushed = {name for name, on_origin in names.items() if on_origin}
        deletable = judge_left_on_origin(pushed, judge_on_origin, others, result)
        result["for_everywhere"] = work_for_everywhere(names, default, main_oid, deletable, result)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--everywhere",
        action="store_true",
        help="return to the default branch and delete merged branches, on origin too",
    )
    mode.add_argument(
        "--local",
        action="store_true",
        help="pull the current branch and delete only local branches; leave origin alone",
    )
    mode.add_argument(
        "--after-merge",
        type=int,
        nargs="+",
        metavar="NUMBER",
        help="return from the branch of one of these merged PRs and delete only local branches",
    )
    parser.add_argument(
        "--repo",
        metavar="OWNER/REPO",
        help="the repository of the PRs of --after-merge, when it is not origin",
    )
    args = parser.parse_args()
    if args.repo and not args.after_merge:
        parser.error("--repo goes with --after-merge only")
    after_merge = args.after_merge
    local_only = args.local or bool(after_merge)
    try:
        run("git", "rev-parse", "--show-toplevel")
        if not args.local and in_linked_worktree():
            raise CommandError("this is a linked worktree; run it in the main checkout instead")
        run("git", "fetch", "--quiet", "--prune", "origin")
    except CommandError as error:
        sys.exit(f"nothing was changed: {error}")

    result = {
        "started_on": run("git", "branch", "--show-current"),
        "problems": [],
        "deleted_local": [],
        "deleted_remote": [],
        "kept": [],
    }
    github = repo = None
    try:
        github = GitHub()
        repo = f"{github.host}/{args.repo}" if args.repo else github.origin
        default = github.default
    except (CommandError, OSError) as error:
        result["problems"].append(
            f"GitHub could not be read, so branches merged by squash or rebase are kept: {error}"
            if local_only
            else f"GitHub could not be read, so no remote branch was deleted: {error}"
        )
        head = execute("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
        default = head.stdout.strip().removeprefix("origin/") or "main"
    result["default_branch"] = default
    if not succeeds("git", "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{default}"):
        sys.exit(f"nothing was changed: origin/{default} does not exist")

    try:
        tidy(github, default, local_only, after_merge, repo, result)
    except CommandError as error:
        result["problems"].append(f"stopped partway: {error}")
    finally:
        result["now_on"] = (
            execute("git", "branch", "--show-current").stdout.strip() or "detached HEAD"
        )
        result["head"] = execute("git", "log", "-1", "--format=%h %s").stdout.strip()
        result["uncommitted"] = execute("git", "status", "--porcelain").stdout.splitlines()
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
