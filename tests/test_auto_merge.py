"""Test when auto_merge.py hands a pull request to GitHub and which one it updates next."""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins/harness/skills/pr/scripts/auto_merge.py"
spec = importlib.util.spec_from_file_location("auto_merge", SCRIPT)
auto_merge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auto_merge)


def rules(contexts=("test", "reviewed"), conversations=True):
    return [
        {"type": "deletion"},
        {
            "type": "required_status_checks",
            "parameters": {"required_status_checks": [{"context": c} for c in contexts]},
        },
        {
            "type": "pull_request",
            "parameters": {"required_review_thread_resolution": conversations},
        },
    ]


def check(conclusion, at="2026-01-01T00:00:00Z", name="test"):
    return {
        "__typename": "CheckRun",
        "name": name,
        "status": "COMPLETED",
        "conclusion": conclusion,
        "startedAt": at,
        "isRequired": True,
    }


def review_status(state="SUCCESS"):
    return {
        "__typename": "StatusContext",
        "context": "reviewed",
        "state": state,
        "createdAt": "2026-01-01T00:00:00Z",
        "isRequired": True,
    }


def pull_request(*checks, draft=False, resolved=(), mergeable="MERGEABLE", state="OPEN"):
    rollup = {"contexts": {"nodes": list(checks)}}
    return {
        "id": "PR_1",
        "number": 1,
        "state": state,
        "isDraft": draft,
        "headRefOid": "abc",
        "baseRefName": "main",
        "mergeable": mergeable,
        "autoMergeRequest": None,
        "reviewThreads": {
            "totalCount": len(resolved),
            "nodes": [{"isResolved": r} for r in resolved],
        },
        "commits": {"nodes": [{"commit": {"oid": "abc", "statusCheckRollup": rollup}}]},
    }


def lacks(*args, **fields):
    return auto_merge.summary(pull_request(*args, **fields))["lacks"]


def candidate(number, behind=True, lacks=()):
    return {"number": number, "behind": behind, "lacks": list(lacks)}


class GateTest(unittest.TestCase):
    def test_gated_only_with_every_setting(self):
        self.assertEqual(auto_merge.missing_settings(True, rules()), [])
        self.assertEqual(len(auto_merge.missing_settings(False, rules())), 1)
        self.assertEqual(len(auto_merge.missing_settings(True, rules(contexts=("test",)))), 1)
        self.assertEqual(len(auto_merge.missing_settings(True, rules(conversations=False))), 1)
        self.assertEqual(len(auto_merge.missing_settings(True, [])), 2)


class WriteTest(unittest.TestCase):
    def write(self, name, *extra, checks=(), gated=("main",), base="main", sha="abc", draft=False):
        """Run a command, and list its writes in order."""
        writes = []
        pr = pull_request(*checks, draft=draft)
        pr["baseRefName"] = base
        settings = {
            "autoMergeAllowed": True,
            "viewerDefaultMergeMethod": "MERGE",
            "defaultBranchRef": {"name": "main"},
        }
        with mock.patch.multiple(
            auto_merge,
            load_repo=lambda _: settings,
            load_pr=lambda *_: auto_merge.summary(pr),
            branch_missing=lambda _repo, _settings, branch: [] if branch in gated else ["x"],
            graphql=lambda _, **v: writes.append(("reserve", v["sha"], v["method"])),
            gh=lambda *args, payload: writes.append((payload["state"], args[3].split("/")[-1])),
        ):
            args = auto_merge.arguments([name, "--repo", "o/r", "1", "--sha", sha, *extra])
            result = args.handler(args)
        return result, writes

    def test_nothing_is_written_without_a_gate(self):
        for name in ("reviewed", "reserve"):
            result, writes = self.write(name, gated=())
            self.assertEqual((result["reserved"], writes), (False, []))

    def test_the_status_follows_the_reservation(self):
        result, writes = self.write("reviewed")
        self.assertTrue(result["marked"] and result["reserved"])
        self.assertEqual(writes, [("reserve", "abc", "MERGE"), ("success", "abc")])

    def test_a_status_that_is_there_is_held_back_while_reserving(self):
        _, writes = self.write("reserve", "--method", "squash", checks=[review_status()])
        self.assertEqual(
            writes, [("pending", "abc"), ("reserve", "abc", "SQUASH"), ("success", "abc")]
        )

    def test_an_unreviewed_commit_is_not_reserved(self):
        with self.assertRaises(SystemExit):
            self.write("reserve")

    def test_stacked_pr_is_marked_but_not_reserved(self):
        result, writes = self.write("reviewed", base="parent")
        self.assertEqual((result["reserved"], writes), (False, [("success", "abc")]))

    def test_no_reserve_and_draft_are_not_reserved(self):
        self.assertEqual(self.write("reviewed", "--no-reserve")[1], [("success", "abc")])
        self.assertEqual(self.write("reviewed", draft=True)[1], [("success", "abc")])

    def test_a_push_after_the_review_is_refused(self):
        with self.assertRaises(SystemExit):
            self.write("reviewed", sha="old")


class SummaryTest(unittest.TestCase):
    def test_what_a_pr_lacks(self):
        ok = (check("SUCCESS"), review_status())
        self.assertEqual(lacks(*ok, resolved=[True]), [])
        self.assertEqual(lacks(check("SUCCESS")), ["not_reviewed"])
        self.assertEqual(lacks(check("SUCCESS"), review_status("PENDING")), ["not_reviewed"])
        self.assertEqual(lacks(*ok, resolved=[True, False]), ["unresolved_threads"])
        self.assertEqual(lacks(*ok, mergeable="CONFLICTING"), ["conflict"])
        self.assertEqual(lacks(*ok, draft=True), ["draft"])
        self.assertEqual(lacks(check("FAILURE"), review_status()), ["checks_failing"])

    def test_a_rerun_replaces_the_failure(self):
        rerun = check("SUCCESS", at="2026-01-02T00:00:00Z")
        self.assertEqual(lacks(rerun, check("FAILURE"), review_status()), [])


class ChooseTest(unittest.TestCase):
    def test_only_the_oldest_pr_that_lacks_nothing_is_updated(self):
        prs = [candidate(3), candidate(2), candidate(1, lacks=["checks_failing"])]
        self.assertEqual(auto_merge.choose(prs), (prs[1], None))

    def test_nothing_is_updated_while_another_is_about_to_merge(self):
        self.assertEqual(auto_merge.choose([candidate(1), candidate(2, behind=False)]), (None, 2))

    def test_a_blocked_pr_does_not_hold_up_the_others(self):
        prs = [candidate(1, behind=False, lacks=["unresolved_threads"]), candidate(2)]
        self.assertEqual(auto_merge.choose(prs), (prs[1], None))

    def test_nothing_to_do(self):
        self.assertEqual(auto_merge.choose([]), (None, None))


if __name__ == "__main__":
    unittest.main()
