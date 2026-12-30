"""Test the decisions of burndown.py: which issues it takes and when a PR may be merged."""

import importlib.util
import math
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins/harness/skills/fix-issues/scripts/burndown.py"
spec = importlib.util.spec_from_file_location("burndown", SCRIPT)
burndown = importlib.util.module_from_spec(spec)
spec.loader.exec_module(burndown)

ME, OTHER = {"login": "me"}, {"login": "other"}
QUESTION = {
    "user": ME,
    "author_association": "OWNER",
    "body": "1. Which?\n<!-- burndown-question -->",
}
NOTE = {"user": ME, "author_association": "OWNER", "body": "Reverted.\n<!-- burndown -->"}
REPLY = {"user": ME, "author_association": "OWNER", "body": "1a"}
STRANGER = {"user": OTHER, "author_association": "NONE", "body": "1b"}
CLOSED = {"user": ME, "author_association": "OWNER", "body": "Kept.\n<!-- burndown-closed -->"}


def trusted(item):
    return item["author_association"] == "OWNER"


def status(comments=(), claims=(), our_prs=(), association="OWNER", labels=()):
    issue = {
        "number": 7,
        "author_association": association,
        "labels": [{"name": label} for label in labels],
        "comments": len(comments),
    }
    return burndown.status(issue, list(our_prs), list(claims), lambda _: list(comments), trusted)


def pr(**fields):
    return {
        "number": 9,
        "title": "fix: x",
        "closingIssuesReferences": [],
        "isCrossRepository": False,
        "author": {"login": "me"},
        "headRefName": "burndown/12",
        **fields,
    }


def reference(number, repo):
    return {"number": number, "repository": {"name": repo, "owner": {"login": "o"}}}


class StatusTest(unittest.TestCase):
    def test_issue_without_question_or_claim_is_ready(self):
        self.assertEqual(status(), "ready")
        self.assertEqual(status([REPLY]), "ready")

    def test_issue_from_a_stranger_is_not_taken(self):
        self.assertEqual(status(association="NONE"), "untrusted_author")

    def test_claimed_issue_is_in_progress(self):
        self.assertEqual(status(claims=["PR #9"]), "in_progress")
        self.assertEqual(status(our_prs=[9]), "our_pr")

    def test_question_waits_until_a_trusted_person_replies(self):
        self.assertEqual(status([QUESTION]), "waiting")
        self.assertEqual(status([QUESTION, STRANGER]), "waiting")
        self.assertEqual(status([QUESTION, NOTE]), "waiting")
        self.assertEqual(status([QUESTION, REPLY]), "answered")

    def test_answer_to_an_earlier_question_does_not_answer_a_later_one(self):
        self.assertEqual(status([QUESTION, REPLY, QUESTION]), "waiting")

    def test_closed_answer_is_set_aside_until_somebody_replies(self):
        self.assertEqual(status([QUESTION, REPLY, CLOSED]), "set_aside")
        self.assertEqual(status([QUESTION, REPLY, CLOSED, REPLY]), "answered")

    def test_marker_in_a_comment_by_somebody_else_means_nothing(self):
        forged = {**STRANGER, "body": QUESTION["body"]}
        self.assertEqual(status([forged]), "ready")
        self.assertEqual(status([QUESTION, REPLY, forged]), "answered")

    def test_label_without_a_question_keeps_the_issue_out(self):
        self.assertEqual(status(labels=[burndown.LABEL]), "waiting")


class RangeTest(unittest.TestCase):
    def test_argument_names_one_issue_or_a_range(self):
        args = burndown.arguments(["queue", "--repo", "o/r", "7", "2661-", "-12", "20-30"])
        self.assertEqual(args.issues, [(7, 7), (2661, math.inf), (0, 12), (20, 30)])

    def test_argument_that_names_no_issue_is_refused(self):
        for value in ("-", "", "30-20", "1.5", "bug", "7-x"):
            with self.subTest(value), mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                burndown.arguments(["queue", "--repo", "o/r", value])

    def test_queue_holds_the_open_issues_in_a_range(self):
        def queued(*values):
            issues = [
                {"number": n, "title": "", "created_at": "", "user": ME, "body": "", "labels": [],
                 "assignees": []}
                for n in (5, 7, 9, 12)
            ]  # fmt: skip
            answers = {"pr": [], "api": ME}
            with (
                mock.patch.object(burndown, "paginated", return_value=issues),
                mock.patch.object(burndown, "gh_json", side_effect=lambda *a: answers[a[0]]),
                mock.patch.object(burndown, "claimed_by_branches", return_value={}),
                mock.patch.object(burndown, "status", return_value="ready"),
            ):
                result = burndown.queue(burndown.arguments(["queue", "--repo", "o/r", *values]))
            return [i["number"] for i in result["issues"]], result["not_open"]

        self.assertEqual(queued("7-"), ([7, 9, 12], []))
        self.assertEqual(queued("-7"), ([5, 7], []))
        self.assertEqual(queued("6-9", "12", "13"), ([7, 9, 12], [13]))
        self.assertEqual(queued("20-"), ([], []))
        self.assertEqual(queued(), ([5, 7, 9, 12], []))


class AddedIssuesTest(unittest.TestCase):
    def test_only_issues_that_people_opened_after_the_start_join(self):
        def opened(number, time, user=ME, body="It crashes."):
            return {"number": number, "created_at": time, "user": user, "body": body}

        filed = "It crashes.\n<!-- burndown -->"
        issues = [
            opened(1, "2026-01-01T08:59:59Z"),
            opened(2, "2026-01-01T09:00:01Z"),
            opened(3, "2026-01-01T09:00:01Z", body=filed),
            opened(4, "2026-01-01T09:00:01Z", OTHER, filed),
            opened(5, "2026-01-01T09:00:01Z", OTHER, None),
        ]
        start = burndown.parse_time("2026-01-01T09:00:00Z")
        added = burndown.added_since(issues, start, "me")
        self.assertEqual([i["number"] for i in added], [2, 4, 5])


class TrustTest(unittest.TestCase):
    def test_only_people_who_may_push_are_trusted(self):
        def item(association, user):
            return {"author_association": association, "user": {"login": user}}

        with mock.patch.object(burndown, "can_write", lambda _, user: user == "writer"):
            self.assertTrue(burndown.is_trusted("o/r", item("OWNER", "me")))
            self.assertTrue(burndown.is_trusted("o/r", item("MEMBER", "writer")))
            self.assertFalse(burndown.is_trusted("o/r", item("MEMBER", "reader")))
            self.assertFalse(burndown.is_trusted("o/r", item("COLLABORATOR", "reader")))
            self.assertFalse(burndown.is_trusted("o/r", item("CONTRIBUTOR", "writer")))


class ClaimTest(unittest.TestCase):
    def test_pr_claims_issues_by_title_tag_and_closing_keyword(self):
        tagged = pr(
            title="[#12 1/2] [#15 partial] fix: x (#99)",
            closingIssuesReferences=[reference(20, "repo"), reference(30, "docs")],
        )
        self.assertEqual(set(burndown.claimed_by_prs([tagged], "o/repo")), {12, 15, 20})

    def test_only_our_branch_in_the_same_repository_is_ours(self):
        self.assertTrue(burndown.is_ours(pr(), "me"))
        self.assertFalse(burndown.is_ours(pr(isCrossRepository=True), "me"))
        self.assertFalse(burndown.is_ours(pr(author={"login": "stranger"}), "me"))
        self.assertFalse(burndown.is_ours(pr(headRefName="bug-12"), "me"))

    def claims(self, branches=(), worktrees=()):
        outputs = {
            "worktree": "".join(f"worktree {w}\ndetached\n" for w in ["/repo-5", *worktrees]),
            "for-each-ref": "".join(f"{b}\n" for b in branches),
        }
        with mock.patch.object(burndown, "run", lambda _, command, *rest: outputs[command]):
            return set(burndown.claimed_by_branches())

    def test_branches_and_worktrees_claim_issues_except_our_own(self):
        branches = ["main", "worktree-bug-1276", "fix/12", "issue40-crash", "burndown/1364"]
        self.assertEqual(self.claims(branches), {1276, 12, 40})
        worktrees = ["/w/issue-42", "/w/burndown", "/w/burndown-1", "/w/burndown-fix-8"]
        self.assertEqual(self.claims(worktrees=worktrees), {42, 8})

    def test_versions_and_dates_claim_nothing(self):
        branches = ["release/2.0", "python-3.12", "feature/oauth2", "backup-2026-12-26"]
        self.assertEqual(self.claims(branches), set())


class ReadingTest(unittest.TestCase):
    def test_unusual_line_separator_in_a_body_does_not_split_the_record(self):
        line = '{"body": "a\u0085b"}\n'
        with mock.patch.object(burndown, "run", lambda *args: line):
            self.assertEqual(burndown.paginated("x"), [{"body": "a\u0085b"}])


def check_run(conclusion, run=1, status="COMPLETED"):
    return {
        "__typename": "CheckRun",
        "name": "test",
        "status": status,
        "conclusion": conclusion,
        "startedAt": "2026-01-01T00:00:00Z",
        "completedAt": "2026-01-01T00:00:00Z",
        "detailsUrl": f"https://github.com/o/r/actions/runs/{run}/job/5",
    }


class ChecksTest(unittest.TestCase):
    def test_only_success_counts_as_passed(self):
        for conclusion, group in {
            "SUCCESS": "passed",
            "SKIPPED": "not_run",
            "NEUTRAL": "not_run",
            "STALE": "failing",
            "TIMED_OUT": "failing",
            "": "failing",
        }.items():
            self.assertEqual(burndown.bucket(check_run(conclusion)), group)

    def test_newer_run_of_the_same_workflow_and_event_replaces_a_result(self):
        runs = {
            1: ("ci", "pull_request", "b"),
            2: ("ci", "pull_request", "b"),
            3: ("ci", "push", "b"),
            4: ("ci", "pull_request", "c"),
        }
        for old in (check_run("FAILURE"), check_run("CANCELLED")):
            passed, queued = check_run("SUCCESS", 2), check_run("", 2, status="QUEUED")
            self.assertEqual(burndown.without_replaced([old, passed], runs), [passed])
            self.assertEqual(burndown.without_replaced([old, queued], runs), [queued])
            for other in (
                check_run("SKIPPED", 2),
                check_run("SUCCESS", 3),
                check_run("SUCCESS", 4),
            ):
                self.assertEqual(burndown.without_replaced([old, other], runs), [old, other])
            self.assertEqual(burndown.without_replaced([old, passed], {}), [old, passed])

    def test_result_of_a_merge_commit(self):
        failed, cancelled = {"result": "FAILURE"}, {"result": "CANCELLED"}

        def result(settled=1000, **groups):
            checks = {"failing": [], "pending": [], "not_run": [], "passed": [], **groups}
            return burndown.commit_result(checks, settled)

        self.assertEqual(result(passed=[{}]), "green")
        self.assertEqual(result(failing=[failed, cancelled], pending=[{}]), "red")
        self.assertEqual(result(passed=[{}], failing=[cancelled]), "cancelled")
        self.assertEqual(result(passed=[{}], pending=[{}]), "pending")
        self.assertEqual(result(passed=[{}], settled=299), "pending")
        self.assertEqual(result(not_run=[{}]), "no_checks")

    def commit(self, *checks, runs=lambda *_: {}):
        with mock.patch.multiple(
            burndown, workflow_runs=runs, commit_checks=lambda *_: list(checks)
        ):
            found = burndown.commit(mock.Mock(repo="o/r", sha="abc"))
        return found["ci"], len(found["scheduled_failures"]), len(found["scheduled_pending"])

    def test_scheduled_workflow_does_not_decide_the_result_of_a_commit(self):
        def result(*checks):
            runs = {1: ("ci", "push", "main"), 2: ("nightly", "schedule", "main")}
            return self.commit(*checks, runs=lambda *_: runs)

        passed, failed = check_run("SUCCESS"), check_run("FAILURE")
        self.assertEqual(result(passed, check_run("FAILURE", 2)), ("green", 1, 0))
        self.assertEqual(result(passed, check_run("", 2, status="IN_PROGRESS")), ("green", 0, 1))
        self.assertEqual(result(failed, check_run("SUCCESS", 2)), ("red", 0, 0))
        self.assertEqual(result(check_run("FAILURE", 9)), ("red", 0, 0))
        status = {
            "__typename": "StatusContext",
            "context": "nightly",
            "state": "FAILURE",
            "createdAt": "2026-01-01T00:00:00Z",
            "targetUrl": "https://github.com/o/r/actions/runs/2",
        }
        self.assertEqual(result(passed, status), ("green", 1, 0))
        self.assertEqual(result(passed, {**status, "targetUrl": "https://ci"}), ("red", 0, 0))

    def test_time_until_checks_are_settled(self):
        self.assertEqual(burndown.settles_in({"pending": []}, 100.5), 200)
        self.assertEqual(burndown.settles_in({"pending": []}, 1000), 0)
        self.assertIsNone(burndown.settles_in({"pending": [{}]}, 100))
        self.assertIsNone(burndown.settles_in({"pending": []}, None))

    def test_scheduled_workflow_that_passed_is_not_ci(self):
        runs = {2: ("nightly", "schedule", "main")}
        found = self.commit(check_run("SUCCESS", 2), runs=lambda *_: runs)
        self.assertEqual(found, ("no_checks", 0, 0))

    def test_unreadable_workflow_runs_matter_only_when_a_check_did_not_pass(self):
        unreadable = mock.Mock(side_effect=SystemExit)
        self.assertEqual(self.commit(check_run("SUCCESS"), runs=unreadable), ("green", 0, 0))
        with self.assertRaises(SystemExit):
            self.commit(check_run("FAILURE"), runs=unreadable)

    def test_age_is_unknown_when_a_check_has_no_time(self):
        now = datetime(2026, 1, 1, 0, 5, tzinfo=timezone.utc)
        timed = check_run("SUCCESS")
        untimed = {"__typename": "StatusContext", "context": "x", "state": "SUCCESS"}
        self.assertEqual(burndown.seconds_since_last_check([timed], now), 300)
        self.assertIsNone(burndown.seconds_since_last_check([timed, untimed], now))


class OverlapTest(unittest.TestCase):
    def overlap(self, ours, theirs):
        answers = {"main...head": ours, "fork...main": theirs}

        def compare(_, path):
            files = answers[path.rsplit("/", 1)[1]]
            return {"merge_base_commit": {"sha": "fork"}, "files": files}

        with mock.patch.object(burndown, "gh_json", compare):
            return burndown.overlap_with_base("o/r", "main", "head")

    def test_rename_on_the_base_overlaps_with_an_edit(self):
        renamed = {"filename": "b.py", "previous_filename": "a.py"}
        self.assertEqual(self.overlap([{"filename": "a.py"}], [renamed]), ["a.py"])
        self.assertEqual(self.overlap([{"filename": "c.py"}], [renamed]), [])

    def test_cut_off_list_is_unknown_unless_the_base_did_not_move(self):
        many = [{"filename": f"{n}.py"} for n in range(300)]
        self.assertIsNone(self.overlap([{"filename": "a.py"}], many))
        self.assertEqual(self.overlap(many, []), [])


def gate(
    passed=1, failing=0, pending=0, settled=1000, findings=(), objectors=(), foreign=(), **fields
):
    checks = {"passed": [{}] * passed, "failing": [{}] * failing, "pending": [{}] * pending}
    state = {
        "mergeable": "MERGEABLE",
        "mergeStateStatus": "CLEAN",
        "reviewDecision": "",
        "isDraft": False,
        "headRefOid": "abc",
        "body": "Closes #7\n<!-- burndown-reviewed abc -->",
        "reviewed_status": False,
        **fields,
    }
    return burndown.blockers(state, checks, settled, findings, objectors, foreign)


class ReviewedStatusTest(unittest.TestCase):
    def test_the_status_counts_as_a_review_of_the_head(self):
        self.assertEqual(gate(body=""), ([], ["unreviewed"]))
        self.assertEqual(gate(body="", reviewed_status=True), ([], []))

    def test_the_status_is_not_a_ci_result(self):
        status = {"__typename": "StatusContext", "context": "reviewed", "state": "SUCCESS"}
        ci = {**status, "context": "build"}
        self.assertEqual(burndown.split_reviewed([status, ci]), ([ci], True))
        self.assertEqual(burndown.split_reviewed([{**status, "state": "PENDING"}]), ([], False))


class ForeignCommitsTest(unittest.TestCase):
    def test_only_a_merge_by_github_for_the_user_is_our_own(self):
        web = {"login": "web-flow"}
        commits = [
            {"sha": "mine", "committer": ME, "author": ME},
            {"sha": "update", "committer": web, "author": ME},
            {"sha": "edit", "committer": web, "author": OTHER},
            {"sha": "push", "committer": OTHER, "author": ME},
        ]
        with mock.patch.object(burndown, "paginated", lambda _: commits):
            self.assertEqual(burndown.foreign_commits("o/r", 1, "me"), ["edit", "push"])


class GateTest(unittest.TestCase):
    def test_green_pr_without_findings_is_ready(self):
        self.assertEqual(gate(), ([], []))

    def test_things_to_fix(self):
        self.assertEqual(gate(findings=["x"])[0], ["open_findings"])
        self.assertEqual(gate(failing=1)[0], ["checks_failing"])
        self.assertEqual(gate(mergeable="CONFLICTING")[0], ["conflict"])

    def test_head_that_no_review_saw_is_not_ready(self):
        self.assertEqual(gate(headRefOid="abcd"), ([], ["unreviewed"]))
        self.assertEqual(gate(body=None), ([], ["unreviewed"]))
        self.assertEqual(gate(body="Reviews pending: code-review"), ([], ["unreviewed"]))

    def test_things_to_wait_for(self):
        self.assertEqual(gate(pending=1)[1], ["checks_pending"])
        self.assertEqual(gate(passed=0)[1], ["no_checks"])
        self.assertEqual(gate(settled=299)[1], ["settling"])
        self.assertEqual(gate(settled=None)[1], ["settling"])
        self.assertEqual(gate(settled=300)[1], [])
        self.assertEqual(gate(objectors=["maintainer"]), ([], ["changes_requested"]))
        self.assertEqual(gate(foreign=["abc"]), ([], ["foreign_commits"]))
        self.assertEqual(gate(mergeable="UNKNOWN")[1], ["mergeable_unknown"])
        self.assertEqual(gate(mergeStateStatus="BLOCKED")[1], ["blocked_by_branch_rule"])


def finding(number, body, author="bot", state="COMMENTED"):
    user = {"login": author} if author else None
    return {
        "id": number,
        "user": user,
        "author_association": "NONE",
        "html_url": "u",
        "body": body,
        "state": state,
    }


def ack(kind, item, author="me"):
    return finding(99, f"<!-- burndown-ack {burndown.ack_value(kind, item)} -->", author)


def open_ids(comments=(), reviews=()):
    items = burndown.unanswered(list(reviews), list(comments), "me", trusted)
    return [item["ack"].split("@")[0] for item in items]


class FindingsTest(unittest.TestCase):
    def test_only_our_own_ack_answers_a_finding(self):
        item = finding(1, "missed mutant")
        self.assertEqual(open_ids([item]), ["comment:1"])
        self.assertEqual(open_ids([item, ack("comment", item)]), [])
        self.assertIn("comment:1", open_ids([item, ack("comment", item, "stranger")]))

    def test_edited_comment_or_review_is_open_again(self):
        old, new = finding(1, "summary"), finding(1, "summary and a finding")
        self.assertEqual(open_ids([new, ack("comment", old)]), ["comment:1"])
        self.assertEqual(open_ids([ack("review", old)], [new]), ["review:1"])

    def test_deleted_account_and_unsubmitted_review(self):
        self.assertEqual(open_ids(reviews=[finding(1, "x", author=None)]), ["review:1"])
        self.assertEqual(open_ids(reviews=[finding(1, "x", state="PENDING")]), [])

    def test_unsubmitted_thread_is_not_a_finding(self):
        def thread(state):
            comment = {
                "databaseId": 1,
                "url": "u",
                "body": "x",
                "state": state,
                "author": None,
                "authorAssociation": "NONE",
            }
            return {
                "id": "t",
                "isResolved": False,
                "path": "a",
                "line": 1,
                "comments": {"nodes": [comment]},
            }

        self.assertEqual(burndown.open_threads([thread("PENDING")], trusted), [])
        self.assertEqual(len(burndown.open_threads([thread("SUBMITTED")], trusted)), 1)


if __name__ == "__main__":
    unittest.main()
