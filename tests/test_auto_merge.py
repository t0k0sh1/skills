"""Test when auto_merge.py hands a pull request to GitHub and which one it updates next."""

import importlib.util
import json
import unittest
from datetime import datetime, timezone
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


NOW = datetime(2026, 1, 1, 0, 10, tzinfo=timezone.utc)


def review_status(state="SUCCESS", description=""):
    return {
        "__typename": "StatusContext",
        "context": "reviewed",
        "state": state,
        "description": description,
        "createdAt": "2026-01-01T00:00:00Z",
        "isRequired": True,
    }


def pull_request(
    *contexts,
    draft=False,
    resolved=(),
    mergeable="MERGEABLE",
    decision=None,
    base="main",
    events=(),
    body="",
    reserved=False,
):
    pr = {
        "id": "PR_1",
        "number": 1,
        "state": "OPEN",
        "isDraft": draft,
        "headRefOid": "abc",
        "baseRefName": base,
        "mergeable": mergeable,
        "reviewDecision": decision,
        "body": body,
        "autoMergeRequest": {"enabledAt": "2026-01-01T00:00:00Z"} if reserved else None,
        "timelineItems": {
            "nodes": [{"__typename": e, "createdAt": "2026-01-01T00:05:00Z"} for e in events]
        },
    }
    return auto_merge.summary(pr, contexts, [{"isResolved": r} for r in resolved], NOW)


def lacks(*args, **fields):
    return pull_request(*args, **fields)["lacks"]


def candidate(number, behind=True, lacks=(), reviewed_for=60):
    return {
        "number": number,
        "behind": behind,
        "lacks": list(lacks),
        "reviewed_for": reviewed_for,
    }


class GateTest(unittest.TestCase):
    def test_gated_only_with_every_setting(self):
        self.assertEqual(auto_merge.missing_settings(True, rules()), [])
        self.assertEqual(len(auto_merge.missing_settings(False, rules())), 1)
        self.assertEqual(len(auto_merge.missing_settings(True, rules(contexts=("test",)))), 1)
        self.assertEqual(len(auto_merge.missing_settings(True, rules(conversations=False))), 1)
        self.assertEqual(len(auto_merge.missing_settings(True, [])), 2)

    def test_the_required_status_is_seen_while_auto_merge_is_off(self):
        self.assertEqual(self.missing(0, json.dumps([rules()])), ["auto-merge is not allowed"])

    def test_a_repository_without_rulesets_is_not_gated(self):
        self.assertEqual(len(self.missing(1, "", "gh: Upgrade to GitHub Pro (HTTP 403)")), 3)
        with self.assertRaises(SystemExit):
            self.missing(1, "", "gh: API rate limit exceeded (HTTP 403)")

    def missing(self, code, stdout, stderr=""):
        answer = mock.Mock(returncode=code, stdout=stdout, stderr=stderr)
        with mock.patch.object(auto_merge, "run", lambda *_: answer):
            return auto_merge.branch_missing("o/r", {"autoMergeAllowed": False}, "main")


class WriteTest(unittest.TestCase):
    def write(
        self, name, *extra, checks=(), gated=("main",), base="main", sha="abc", draft=False,
        events=(),
        body="",
        reserved=False,
        moved_to=None,
    ):  # fmt: skip
        """Run a command, and list its writes in order."""
        writes = []
        pr = pull_request(
            *checks, draft=draft, base=base, events=events, body=body, reserved=reserved
        )
        settings = {
            "autoMergeAllowed": True,
            "viewerDefaultMergeMethod": "MERGE",
            "defaultBranchRef": {"name": "main"},
        }
        with mock.patch.multiple(
            auto_merge,
            load_repo=lambda _: settings,
            load_pr=lambda *_: pr,
            gh_json=lambda *_: {"base": {"ref": moved_to or base}, "body": body},
            branch_missing=lambda _repo, _settings, branch: [] if branch in gated else ["x"],
            graphql=lambda _, **v: writes.append(("reserve", v["sha"], v["method"])),
            gh=lambda *args, payload=None: writes.append(
                args[-1]
                if payload is None
                else ("body", payload["body"])
                if "body" in payload
                else (payload["state"], args[3].split("/")[-1])
            ),
        ):
            args = auto_merge.arguments(
                [name, "--repo", "o/r", "1", *([] if name == "hold" else ["--sha", sha]), *extra]
            )
            self.writes = writes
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

    def test_a_run_that_was_cut_off_while_reserving_can_be_repeated(self):
        held = review_status("PENDING", auto_merge.HELD)
        _, writes = self.write("reserve", checks=[held])
        self.assertEqual(writes, [("reserve", "abc", "MERGE"), ("success", "abc")])

    def test_a_reservation_is_taken_back_when_the_base_changed_meanwhile(self):
        with self.assertRaises(SystemExit):
            self.write("reviewed", moved_to="other")
        self.assertEqual(
            self.writes, [("reserve", "abc", "MERGE"), "--disable-auto", ("success", "abc")]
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

    def test_a_reservation_that_somebody_took_back_stays_so(self):
        _, writes = self.write("reviewed", events=["AutoMergeDisabledEvent"])
        self.assertEqual(writes, [("success", "abc")])
        _, writes = self.write(
            "reserve", "--again", events=["AutoMergeDisabledEvent"], checks=[review_status()]
        )
        self.assertIn(("reserve", "abc", "MERGE"), writes)

    def test_a_reservation_goes_before_the_status_when_another_pr_comes_first(self):
        _, writes = self.write("hold", body="Text", reserved=True)
        self.assertRegex(writes[0][1], r"^Text\n\n<!-- merge-on-hold \S+Z -->\n$")
        self.assertEqual(writes[1:], ["--disable-auto"])
        result, writes = self.write("reviewed", "--hold", body="Text", reserved=True)
        self.assertEqual(writes[1:], ["--disable-auto", ("success", "abc")])
        self.assertFalse(result["reserved"])

    def test_a_reservation_that_a_person_made_is_left_alone(self):
        result, writes = self.write("reviewed", "--no-reserve", reserved=True)
        self.assertEqual((result["reserved"], writes), (True, [("success", "abc")]))
        _, writes = self.write("reviewed", "--hold", reserved=True, gated=())
        self.assertEqual(writes, [])

    def test_a_pr_on_hold_is_reserved_when_its_turn_comes(self):
        result, writes = self.write(
            "reserve",
            checks=[review_status()],
            events=["AutoMergeDisabledEvent"],
            body="Text\n\n<!-- merge-on-hold 2026-01-01T00:04:58Z -->\n",
        )
        self.assertTrue(result["reserved"])
        self.assertEqual(
            writes,
            [("pending", "abc"), ("reserve", "abc", "MERGE"), ("body", "Text"), ("success", "abc")],
        )

    def test_a_cancellation_that_is_not_the_hold_is_somebody_elses(self):
        for body in (
            "Text",
            "Text\n\n<!-- merge-on-hold 2025-12-31T00:00:00Z -->",
            "It writes `<!-- merge-on-hold 2026-01-01T00:05:00Z -->` to the body.",
            "<!-- merge-on-hold later -->",
        ):
            pr = pull_request(events=["AutoMergeDisabledEvent"], body=body)
            self.assertEqual((pr["on_hold"], pr["taken_back"]), (False, True))

    def test_nothing_is_written_when_a_reservation_is_not_made(self):
        taken = self.write("reserve", checks=[review_status()], events=["AutoMergeDisabledEvent"])
        draft = self.write("reserve", checks=[review_status()], draft=True)
        self.assertEqual((taken[0]["why"], taken[1]), ("taken back", []))
        self.assertEqual((draft[0]["why"], draft[1]), ("draft", []))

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

    def test_a_missing_or_refused_approval(self):
        ok = (check("SUCCESS"), review_status())
        for decision in ("REVIEW_REQUIRED", "CHANGES_REQUESTED"):
            self.assertEqual(lacks(*ok, decision=decision), ["approval"])
        self.assertEqual(lacks(*ok, decision="APPROVED"), [])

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

    def test_a_pr_that_never_merges_does_not_hold_up_the_others(self):
        prs = [candidate(1, behind=False, reviewed_for=4000), candidate(2)]
        self.assertEqual(auto_merge.choose(prs), (prs[1], None))

    def test_nothing_to_do(self):
        self.assertEqual(auto_merge.choose([]), (None, None))


class CarryOverTest(unittest.TestCase):
    def test_nothing_is_updated_when_the_result_could_not_be_checked(self):
        writes = []
        with (
            mock.patch.multiple(
                auto_merge,
                run=lambda *_: mock.Mock(returncode=129),
                gh=lambda *args, **_: writes.append(args),
            ),
            self.assertRaises(SystemExit),
        ):
            auto_merge.update("o/r", {"number": 1, "head": "abc", "base": "main"})
        self.assertEqual(writes, [])

    def took_in_base(self, parents=("old", "base"), committer="web-flow", **fields):
        answers = {"verified": True, "compared": "ahead", "reviewed": "success", "tree": "clean"}
        answers.update(fields)

        def gh_json(_, path):
            if path.endswith("/status?per_page=100"):
                self.assertIn("/old/", path)
                return {"statuses": [{"context": "reviewed", "state": answers["reviewed"]}]}
            return {
                "parents": [{"sha": p} for p in parents],
                "committer": {"login": committer},
                "commit": {
                    "verification": {"verified": answers["verified"]},
                    "tree": {"sha": answers["tree"]},
                },
            }

        with mock.patch.multiple(
            auto_merge,
            gh_json=gh_json,
            gh=lambda *_: answers["compared"] + "\n",
            clean_merge_tree=lambda *_: "clean",
        ):
            return auto_merge.only_took_in_base("o/r", "new", "main")

    def test_the_review_follows_only_a_merge_of_the_base_by_github(self):
        self.assertTrue(self.took_in_base())
        self.assertFalse(self.took_in_base(parents=("old",)))
        self.assertFalse(self.took_in_base(committer="me"))
        self.assertFalse(self.took_in_base(verified=False))

    def test_a_conflict_resolved_on_the_website_is_not_the_plain_merge(self):
        self.assertFalse(self.took_in_base(tree="edited"))

    def test_a_merge_of_something_that_is_not_in_the_base(self):
        for compared in ("behind", "diverged"):
            self.assertFalse(self.took_in_base(compared=compared))

    def test_a_commit_before_that_was_not_reviewed(self):
        self.assertFalse(self.took_in_base(reviewed="failure"))


if __name__ == "__main__":
    unittest.main()
