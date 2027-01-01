"""Run tidy.py against real git repositories, with a stand-in for `gh`."""

import itertools
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIDY = ROOT / "plugins/harness/skills/merged/scripts/tidy.py"
ME = "me"

FAKE_GH = f"""#!{sys.executable}
import json, os, sys

args = sys.argv[1:]
with open(os.environ["FAKE_GH_STATE"]) as file:
    state = json.load(file)
if state["down"]:
    sys.exit("gh: not logged in")


def option(name):
    return args[args.index(name) + 1] if name in args else None


if args[:2] == ["repo", "view"] and "--jq" in args:
    print("main")
elif args[:2] == ["repo", "view"]:
    print(json.dumps({{"nameWithOwner": "me/repo", "owner": {{"login": "me"}},
                      "parent": {{"name": "repo", "owner": {{"login": "up"}}}}
                      if state["parent_head"] else None,
                      "defaultBranchRef": {{"name": "main"}}}}))
elif args[:2] == ["pr", "list"]:
    head, base = option("--head"), option("--base")
    print(json.dumps([pr for pr in state["prs"] if option("-R").lower().endswith(pr["repo"])
                      if head in (None, pr["headRefName"]) and base in (None, pr["baseRefName"])]))
elif args[:2] == ["pr", "view"]:
    print(json.dumps(next(pr for pr in state["prs"] if pr["number"] == int(args[2])
                          and option("-R").lower().endswith(pr["repo"]))))
elif args[0] == "api" and any("/commits/" in arg for arg in args):
    print(state["parent_head"])
elif args[0] == "api" and "user" in args:
    print("me")
elif args[0] == "api" and any("protected=true" in arg for arg in args):
    print("\\n".join(state["protected"]))
else:
    sys.exit(f"unexpected gh call: {{args}}")
"""


class TidyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.prs, self.protected, self.gh_down, self.parent_head = [], [], False, None

        gh = self.tmp / "bin/gh"
        gh.parent.mkdir()
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env |= {
            "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}",
            "FAKE_GH_STATE": str(self.tmp / "gh.json"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }

        self.origin = self.tmp / "origin.git"
        self.work = self.tmp / "work"
        self.server = self.tmp / "server"
        self.git(self.tmp, "init", "--quiet", "--bare", "-b", "main", str(self.origin))
        # tidy.py needs a host in the URL; git ignores the host of a file URL.
        url = f"file://github.com{self.origin}"
        self.git(self.tmp, "clone", "--quiet", url, str(self.work))
        self.git(self.work, "switch", "--quiet", "-C", "main")
        self.commit(self.work, "initial")
        self.git(self.work, "push", "--quiet", "-u", "origin", "main")
        self.git(self.tmp, "clone", "--quiet", url, str(self.server))

    def git(self, cwd, *args):
        done = subprocess.run(
            ("git", *args), cwd=cwd, env=self.env, capture_output=True, text=True, check=False
        )
        self.assertEqual(done.returncode, 0, f"git {args}: {done.stderr}")
        return done.stdout.strip()

    def commit(self, repo, name):
        (repo / name).write_text(name)
        self.git(repo, "add", name)
        self.git(repo, "commit", "--quiet", "-m", name)

    def push_branch(self, name, start="main"):
        """Create a branch with two commits, push it, and stay on it."""
        self.git(self.work, "switch", "--quiet", "-c", name, start)
        for part in ("a", "b"):
            self.commit(self.work, f"{name.replace('/', '-')}-{part}")
        self.git(self.work, "push", "--quiet", "-u", "origin", name)

    def add_pr(self, branch, state, base="main", merge_commit=None, by=ME):
        self.prs.append(
            {
                "number": len(self.prs) + 1,
                "repo": "me/repo",
                "url": f"https://github.com/me/repo/pull/{len(self.prs) + 1}",
                "state": state,
                "headRefName": branch,
                "baseRefName": base,
                "headRefOid": self.git(self.work, "rev-parse", branch),
                "headRepositoryOwner": {"login": ME},
                "mergeCommit": {"oid": merge_commit} if merge_commit else None,
                "author": {"login": by},
                "mergedBy": {"login": by} if state == "MERGED" else None,
            }
        )

    def merge(self, branch, method, base="main", by=ME):
        """Merge the branch on the server the way GitHub's three buttons do."""
        self.git(self.server, "fetch", "--quiet", "origin")
        self.git(self.server, "switch", "--quiet", "-C", "target", f"origin/{base}")
        head = f"origin/{branch}"
        if method == "merge":
            self.git(self.server, "merge", "--quiet", "--no-ff", "-m", f"Merge {branch}", head)
        elif method == "squash":
            self.git(self.server, "merge", "--quiet", "--squash", head)
            self.git(self.server, "commit", "--quiet", "-m", f"Squash {branch}")
        else:
            self.commit(self.server, f"before-{branch}")
            self.git(self.server, "cherry-pick", f"origin/{base}..{head}")
        self.git(self.server, "push", "--quiet", "origin", f"target:{base}")
        self.add_pr(branch, "MERGED", base, self.git(self.server, "rev-parse", "HEAD"), by)

    def tidy(self, *args, cwd=None):
        Path(self.env["FAKE_GH_STATE"]).write_text(
            json.dumps(
                {
                    "prs": self.prs,
                    "protected": self.protected,
                    "down": self.gh_down,
                    "parent_head": self.parent_head,
                }
            )
        )
        done = subprocess.run(
            (sys.executable, str(TIDY), *(args or ("--everywhere",))),
            cwd=cwd or self.work,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def branches(self, repo):
        return set(
            self.git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/").splitlines()
        )

    def assert_branches(self, local, remote):
        self.assertEqual(self.branches(self.work), {"main", *local}, "local branches")
        self.assertEqual(self.branches(self.origin), {"main", *remote}, "branches on origin")

    def assert_kept(self, result, branch, where, reason):
        rows = [row for row in result["kept"] if (row["branch"], row["where"]) == (branch, where)]
        self.assertEqual(len(rows), 1, result)
        self.assertIn(reason, rows[0]["reason"])

    def test_deletes_a_merged_branch_however_it_was_merged(self):
        for method in ("merge", "squash", "rebase"):
            with self.subTest(method):
                self.push_branch(method)
                self.merge(method, method)
                result = self.tidy()
                self.assertEqual(result["problems"], [])
                self.assert_branches(local=[], remote=[])
                self.assertEqual(result["now_on"], "main")
                self.assertEqual(
                    self.git(self.work, "rev-parse", "main"),
                    self.git(self.origin, "rev-parse", "main"),
                )

    def test_keeps_a_branch_without_a_pr(self):
        self.push_branch("wip")
        result = self.tidy()
        self.assert_branches(local=["wip"], remote=["wip"])
        self.assert_kept(result, "wip", "local", "2 commit(s) not known to be merged")
        self.assert_kept(result, "wip", "remote", "no merged PR")

    def test_keeps_a_branch_whose_pr_was_closed_unmerged(self):
        self.push_branch("rejected")
        self.add_pr("rejected", "CLOSED")
        self.tidy()
        self.assert_branches(local=["rejected"], remote=["rejected"])

    def test_keeps_a_branch_with_an_open_pr(self):
        self.push_branch("open")
        self.add_pr("open", "OPEN")
        result = self.tidy()
        self.assert_branches(local=["open"], remote=["open"])
        self.assert_kept(result, "open", "local", "has an open PR")
        self.assert_kept(result, "open", "remote", "has an open PR")

    def test_keeps_only_the_side_with_commits_made_after_the_merge(self):
        self.push_branch("later")
        self.merge("later", "squash")
        self.commit(self.work, "unpushed")
        result = self.tidy()
        self.assert_branches(local=["later"], remote=[])
        self.assert_kept(result, "later", "local", "not known to be merged")

    def test_keeps_commits_pushed_after_the_merge(self):
        self.push_branch("later")
        self.merge("later", "squash")
        self.commit(self.work, "pushed")
        self.git(self.work, "push", "--quiet")
        result = self.tidy()
        self.assert_branches(local=["later"], remote=["later"])
        self.assert_kept(result, "later", "remote", "commits that are not in its merged PR")

    def test_keeps_a_stacked_branch_whose_base_never_reached_main(self):
        self.push_branch("parent")
        self.push_branch("child", "parent")
        self.merge("child", "squash", base="parent")
        self.git(self.server, "push", "--quiet", "origin", ":parent")
        result = self.tidy()
        self.assertIn("child", self.branches(self.work))
        self.assertIn("child", self.branches(self.origin))
        self.assert_kept(result, "child", "remote", "never reached the default branch")

    def test_keeps_someone_elses_branch_on_origin(self):
        self.push_branch("theirs")
        self.merge("theirs", "squash", by="someone")
        result = self.tidy()
        self.assert_branches(local=[], remote=["theirs"])
        self.assert_kept(result, "theirs", "remote", "someone else's merged PR")

    def test_keeps_merged_branches_that_are_meant_to_stay(self):
        self.protected = ["guarded"]
        for name, reason in (("release/1.0", "long-lived branch"), ("guarded", "protected")):
            with self.subTest(name):
                self.push_branch(name)
                self.merge(name, "squash")
                result = self.tidy()
                self.assertIn(name, self.branches(self.work))
                self.assertIn(name, self.branches(self.origin))
                self.assert_kept(result, name, "remote", reason)

    def test_keeps_a_new_branch_without_commits(self):
        self.git(self.work, "switch", "--quiet", "-c", "fresh")
        result = self.tidy()
        self.assert_branches(local=["fresh"], remote=[])
        self.assert_kept(result, "fresh", "local", "no commits of its own yet")

    def test_deletes_nothing_unproven_when_github_cannot_be_read(self):
        self.push_branch("squashed")
        self.merge("squashed", "squash")
        self.gh_down = True
        result = self.tidy()
        self.assert_branches(local=["squashed"], remote=["squashed"])
        self.assertIn("GitHub could not be read", result["problems"][0])

    def test_local_pulls_the_current_branch_first(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.git(self.work, "switch", "--quiet", "main")
        before = self.git(self.work, "rev-parse", "--short", "main")
        result = self.tidy("--local")
        self.assertEqual(result["problems"], [])
        self.assert_branches(local=[], remote=["done"])
        self.assertEqual(
            self.git(self.work, "rev-parse", "main"), self.git(self.origin, "rev-parse", "main")
        )
        after = self.git(self.work, "rev-parse", "--short", "main")
        self.assertEqual(result["pulled"], f"{before}..{after}")
        self.assertEqual(self.tidy("--local")["pulled"], "already up to date")

    def test_local_reports_a_diverged_branch_and_still_deletes(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.git(self.work, "switch", "--quiet", "main")
        self.commit(self.work, "unpushed")
        main = self.git(self.work, "rev-parse", "main")
        result = self.tidy("--local")
        self.assertIn("could not pull the current branch", result["problems"][0])
        self.assertEqual(self.git(self.work, "rev-parse", "main"), main)
        self.assert_branches(local=[], remote=["done"])

    def test_local_skips_the_pull_when_the_upstream_is_gone(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.git(self.server, "push", "--quiet", "origin", ":done")
        result = self.tidy("--local")
        self.assertEqual(result["problems"], [])
        self.assertEqual(result["pulled"], "nothing: the upstream branch is gone")

    def test_local_pulls_a_branch_whose_upstream_is_a_url(self):
        self.push_branch("fork")
        url = self.git(self.work, "remote", "get-url", "origin")
        self.git(self.work, "config", "branch.fork.remote", url)
        self.git(self.server, "fetch", "--quiet", "origin")
        self.git(self.server, "switch", "--quiet", "fork")
        self.commit(self.server, "more")
        self.git(self.server, "push", "--quiet", "origin", "fork")
        self.assertEqual(self.tidy("--local")["problems"], [])
        self.assertEqual(
            self.git(self.work, "rev-parse", "fork"), self.git(self.server, "rev-parse", "fork")
        )

    def test_never_stashes_uncommitted_changes(self):
        self.git(self.work, "config", "merge.autoStash", "true")
        (self.server / "initial").write_text("theirs")
        self.git(self.server, "commit", "--quiet", "-am", "theirs")
        self.git(self.server, "push", "--quiet", "origin", "HEAD:main")
        (self.work / "initial").write_text("mine")
        for args in (("--everywhere",), ("--local",)):
            with self.subTest(args):
                self.assertEqual(len(self.tidy(*args)["problems"]), 1)
                self.assertEqual((self.work / "initial").read_text(), "mine")

    def test_local_does_not_move_a_merged_branch_onto_the_default_branch(self):
        self.push_branch("done")
        self.git(self.work, "branch", "--quiet", "--set-upstream-to=origin/main")
        self.merge("done", "merge")
        tip = self.git(self.work, "rev-parse", "done")
        result = self.tidy("--local")
        self.assertIn("its upstream is main", result["pulled"])
        self.assertEqual(self.git(self.work, "rev-parse", "done"), tip)
        self.git(self.work, "switch", "--quiet", "main")
        self.tidy("--local")
        self.assert_branches(local=[], remote=["done"])

    def test_local_leaves_origin_and_other_branches_alone(self):
        for name in ("done", "current"):
            self.push_branch(name, "main")
            self.merge(name, "squash")
        main = self.git(self.work, "rev-parse", "main")
        result = self.tidy("--local")
        self.assert_branches(local=["current"], remote=["done", "current"])
        self.assertEqual(result["now_on"], "current")
        self.assertEqual(self.git(self.work, "rev-parse", "main"), main)
        self.assert_kept(result, "current", "local", "checked out in a worktree")

    def test_after_merge_returns_to_the_default_branch_and_leaves_origin_alone(self):
        self.push_branch("done")
        self.merge("done", "squash")
        result = self.tidy("--after-merge", "1")
        self.assertEqual((result["problems"], result["stayed"]), ([], None))
        self.assertEqual(result["now_on"], "main")
        self.assert_work(result, [("delete done on origin", [])])
        self.assert_branches(local=[], remote=["done"])
        self.assertEqual(
            self.git(self.work, "rev-parse", "main"), self.git(self.origin, "rev-parse", "main")
        )

    def test_after_merge_names_only_branches_on_origin_that_are_left_to_delete(self):
        self.push_branch("earlier")
        self.merge("earlier", "squash")
        self.push_branch("theirs")
        self.merge("theirs", "squash", by="someone")
        self.push_branch("done")
        self.merge("done", "squash")
        self.git(self.server, "push", "--quiet", "origin", ":done")
        result = self.tidy("--after-merge", "2", "3")
        self.assertEqual(result["problems"], [])
        self.assert_work(result, [], keeps=["theirs"])
        self.assertEqual(result["now_on"], "main")
        self.assert_branches(local=[], remote=["earlier", "theirs"])

    def test_after_merge_reports_commits_pushed_to_origin_after_the_merge(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.git(self.server, "switch", "--quiet", "-C", "late", "origin/done")
        self.commit(self.server, "late")
        self.git(self.server, "push", "--quiet", "origin", "late:done")
        result = self.tidy("--after-merge", "1")
        self.assert_work(result, [], keeps=["done"])
        self.assert_kept(result, "done", "remote", "commits that are not in its merged PR")
        self.assert_branches(local=[], remote=["done"])

    def test_after_merge_does_not_name_a_branch_that_github_deletes_meanwhile(self):
        self.push_branch("done")
        self.merge("done", "squash")
        delete = (
            "import subprocess\n"
            f"subprocess.run(['git', '-C', {str(self.origin)!r}, 'update-ref', '-d',"
            " 'refs/heads/done'], capture_output=True)\n"
        )
        (self.tmp / "bin/gh").write_text(
            FAKE_GH.replace("if args[:2] ==", f"exec({delete!r})\nif args[:2] ==", 1)
        )
        result = self.tidy("--after-merge", "1")
        self.assertEqual(result["problems"], [])
        self.assert_work(result, [])
        self.assert_branches(local=[], remote=[])

    def test_after_merge_does_not_call_origin_clean_when_github_cannot_be_read(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.gh_down = True
        result = self.tidy("--after-merge", "1")
        self.assertIsNone(result["for_everywhere"])
        self.assertIn("GitHub could not be read", result["problems"][0])

    def merge_and_delete_on_origin(self, branch):
        self.push_branch(branch)
        self.merge(branch, "squash")
        self.git(self.server, "push", "--quiet", "origin", f":{branch}")

    def test_after_merge_says_which_worktree_holds_a_merged_branch(self):
        self.merge_and_delete_on_origin("done")
        self.git(self.work, "switch", "--quiet", "main")
        self.git(self.work, "worktree", "add", "--quiet", str(self.tmp / "linked"), "done")
        result = self.tidy("--after-merge", "1")
        after = ["that worktree is removed or on another branch"]
        self.assert_work(result, [("judge done locally again", after)])
        self.git(self.work, "worktree", "remove", str(self.tmp / "linked"))
        self.tidy("--everywhere")
        self.assert_branches(local=[], remote=[])

    def test_after_merge_needs_nothing_more_when_other_work_is_checked_out(self):
        self.merge_and_delete_on_origin("done")
        self.push_branch("other")
        self.assert_work(self.tidy("--after-merge", "1"), [])

    def test_after_merge_puts_what_is_left_after_other_work(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.push_branch("other")
        result = self.tidy("--after-merge", "1")
        self.assert_work(result, [("delete done on origin", ["the work on other is done"])])

    def test_after_merge_asks_to_settle_uncommitted_changes_first(self):
        self.merge_and_delete_on_origin("done")
        (self.work / "initial").write_text("mine")
        after = ["settled: tracked files have uncommitted changes"]
        self.assert_work(self.tidy("--after-merge", "1"), [("switch to main and update it", after)])

    def test_after_merge_keeps_new_commits_like_everywhere_does(self):
        self.merge_and_delete_on_origin("done")
        self.commit(self.work, "unpushed")
        result = self.tidy("--after-merge", "1")
        after = ["settled: done has commits that are not in its merged PR"]
        self.assert_work(result, [("switch to main and update it", after)], keeps=["done"])

    def test_after_merge_reports_only_its_own_branch_that_could_not_be_checked(self):
        for number, work in (
            (
                "1",
                [
                    (
                        "judge done locally again",
                        ["this is solved: could not be checked: rate limit"],
                    )
                ],
            ),
            ("2", []),
        ):
            with self.subTest(number):
                if number == "1":
                    self.merge_and_delete_on_origin("done")
                    self.merge_and_delete_on_origin("second")
                    self.git(self.work, "switch", "--quiet", "main")
                    (self.tmp / "bin/gh").write_text(
                        FAKE_GH.replace(
                            "if args[:2] ==",
                            "if args[:2] == ['pr', 'list'] and option('--head') == 'done':\n"
                            "    sys.exit('rate limit')\n"
                            "if args[:2] ==",
                            1,
                        )
                    )
                self.assert_work(self.tidy("--after-merge", number), work)

    def test_after_merge_needs_everywhere_when_the_current_branch_cannot_be_checked(self):
        self.merge_and_delete_on_origin("done")
        self.fail_first_pr_list()
        result = self.tidy("--after-merge", "1")
        self.assertIn("rate limit", result["problems"][0])
        fixed = ["what `problems` says about it is fixed"]
        self.assert_work(result, [("switch to main and update it", fixed)])

    def fail_first_pr_list(self):
        seen = self.tmp / "seen"
        (self.tmp / "bin/gh").write_text(
            FAKE_GH.replace(
                "if args[:2] ==",
                f"if args[:2] == ['pr', 'list'] and not os.path.exists({str(seen)!r}):\n"
                f"    open({str(seen)!r}, 'w').close()\n"
                "    sys.exit('rate limit')\n"
                "if args[:2] ==",
                1,
            )
        )

    def test_after_merge_puts_what_is_left_after_work_that_could_not_be_checked(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.push_branch("other")
        self.fail_first_pr_list()
        result = self.tidy("--after-merge", "1")
        self.assertEqual(result["now_on"], "other")
        self.assert_work(result, [("delete done on origin", ["the work on other is done"])])

    def test_after_merge_does_not_call_a_rewritten_branch_of_a_contributor_done(self):
        self.merge_and_delete_on_origin("patch")
        self.prs[0]["headRepositoryOwner"] = {"login": "someone"}
        self.git(self.work, "switch", "--quiet", "main")
        self.git(self.work, "branch", "--quiet", "-D", "patch")
        self.git(self.work, "switch", "--quiet", "-c", "patch")
        self.commit(self.work, "before-the-force-push")
        self.git(self.work, "switch", "--quiet", "main")
        self.assert_work(self.tidy("--after-merge", "1"), [], keeps=["patch"])

    def test_after_merge_counts_the_local_branch_of_a_pr_from_another_fork(self):
        self.merge_and_delete_on_origin("done")
        self.prs[0]["headRepositoryOwner"] = {"login": "someone"}
        (self.work / "initial").write_text("mine")
        after = ["settled: tracked files have uncommitted changes"]
        self.assert_work(self.tidy("--after-merge", "1"), [("switch to main and update it", after)])

    def test_after_merge_takes_the_numbers_from_the_named_repository(self):
        for name in ("mine", "theirs"):
            self.push_branch(name)
            self.merge(name, "squash")
        self.prs[1] |= {"number": 1, "repo": "up/repo"}
        self.parent_head = self.git(self.origin, "rev-parse", "main")
        self.git(self.work, "switch", "--quiet", "main")
        for repo, branch in (("Me/Repo", "mine"), ("up/repo", "theirs")):
            with self.subTest(repo):
                result = self.tidy("--after-merge", "1", "--repo", repo)
                self.assertEqual(result["problems"], [])
                self.assert_work(result, [(f"delete {branch} on origin", [])])

    def assert_work(self, result, work, keeps=()):
        found = [(item["does"], item["after"]) for item in result["for_everywhere"]]
        self.assertEqual(found, work, result)
        self.assertEqual([row["branch"] for row in result["kept_by_everywhere"]], list(keeps))

    def assert_stays(self, branch, reason):
        head = self.git(self.work, "rev-parse", "HEAD")
        result = self.tidy("--after-merge", "1")
        self.assertIn(reason, result["stayed"])
        self.assertEqual(result["now_on"], branch)
        self.assertEqual(self.git(self.work, "rev-parse", "HEAD"), head)
        self.assertIn(branch, self.branches(self.work))

    def test_after_merge_stays_on_a_merged_branch_with_new_commits(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.commit(self.work, "unpushed")
        self.assert_stays("done", "commits that are not in its merged PR")

    def test_after_merge_stays_with_uncommitted_changes_to_tracked_files(self):
        self.push_branch("done")
        self.merge("done", "squash")
        (self.work / "initial").write_text("mine")
        self.assert_stays("done", "uncommitted changes")
        self.assertEqual((self.work / "initial").read_text(), "mine")

    def test_after_merge_does_not_pull_a_branch_of_other_work(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.push_branch("other")
        self.git(self.work, "reset", "--quiet", "--hard", "HEAD~1")
        self.assert_stays("other", "not known to be the branch of a merged PR")
        self.assertNotIn("done", self.branches(self.work))

    def test_after_merge_does_not_overwrite_an_ignored_file(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.commit(self.server, "notes")
        self.git(self.server, "push", "--quiet", "origin", "HEAD:main")
        self.git(self.work, "fetch", "--quiet")
        self.git(self.work, "branch", "--quiet", "-f", "main", "origin/main")
        (self.work / ".git/info/exclude").write_text("notes\n")
        (self.work / "notes").write_text("mine")
        result = self.tidy("--after-merge", "1")
        self.assertIn("could not switch to main", result["problems"][0])
        fixed = ["what `problems` says about it is fixed"]
        self.assertIn(
            {"does": "switch to main and update it", "after": fixed}, result["for_everywhere"]
        )
        self.assertEqual((self.work / "notes").read_text(), "mine")

    def test_after_merge_leaves_the_branches_of_another_watch(self):
        self.git(self.work, "switch", "--quiet", "-c", "babysit/1")
        self.commit(self.work, "fix")
        self.git(self.work, "push", "--quiet", "origin", "babysit/1:main")
        self.git(self.work, "switch", "--quiet", "main")
        result = self.tidy("--after-merge", "1")
        self.assert_kept(result, "babysit/1", "local", "a babysit watch may still use it")
        self.assertIn("babysit/1", self.branches(self.work))

    def test_after_merge_deletes_a_merged_branch_named_like_a_watch_branch(self):
        self.push_branch("babysit/tidy")
        self.merge("babysit/tidy", "squash")
        self.tidy("--after-merge", "1")
        self.assert_branches(local=[], remote=["babysit/tidy"])

    def test_keeps_a_branch_that_moved_while_it_was_judged(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.git(self.work, "switch", "--quiet", "main")
        old = self.git(self.work, "rev-parse", "done")
        new = self.git(self.work, "commit-tree", "-p", old, "-m", "late", f"{old}^{{tree}}")
        gh = self.tmp / "bin/gh"
        move = f"import subprocess\nsubprocess.run(['git', 'branch', '-f', 'done', '{new}'])\n"
        gh.write_text(
            FAKE_GH.replace(
                'elif args[:2] == ["pr", "list"]:\n',
                f"""\
elif args[:2] == ["pr", "list"]:
    if option("--base"):
        exec({move!r})
""",
            )
        )
        result = self.tidy("--local")
        self.assert_kept(result, "done", "local", "changed while it was being checked")
        self.assertEqual(self.git(self.work, "rev-parse", "done"), new)

    def test_changes_nothing_without_a_mode(self):
        self.push_branch("done")
        self.merge("done", "squash")
        done = subprocess.run(
            (sys.executable, str(TIDY)),
            cwd=self.work,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assert_branches(local=["done"], remote=["done"])

    def test_refuses_to_run_in_a_linked_worktree(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.git(self.work, "switch", "--quiet", "main")
        linked = self.tmp / "linked"
        self.git(self.work, "worktree", "add", "--quiet", "-b", "other", str(linked))
        (linked / "sub").mkdir()
        refs = self.git(self.work, "for-each-ref")
        modes = (["--everywhere"], ["--after-merge", "1"])
        for cwd, mode in itertools.product((linked, linked / "sub"), modes):
            with self.subTest(cwd.name, mode=mode[0]):
                done = subprocess.run(
                    (sys.executable, str(TIDY), *mode),
                    cwd=cwd,
                    env=self.env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(done.returncode, 1)
                self.assertIn("nothing was changed: this is a linked worktree", done.stderr)
        self.assertEqual(self.git(self.work, "for-each-ref"), refs)
        self.assert_branches(local=["done", "other"], remote=["done"])

    def test_local_runs_in_a_linked_worktree(self):
        self.push_branch("done")
        self.merge("done", "squash")
        self.git(self.work, "switch", "--quiet", "main")
        linked = self.tmp / "linked"
        self.git(self.work, "worktree", "add", "--quiet", "-b", "other", str(linked))
        self.tidy("--local", cwd=linked)
        self.assert_branches(local=["other"], remote=["done"])


if __name__ == "__main__":
    unittest.main()
