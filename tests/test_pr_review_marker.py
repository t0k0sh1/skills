"""Test the pr-review marker: what review.py writes and what merge_state.py believes."""

import argparse
import importlib.util
import unittest
from pathlib import Path

PLUGINS = Path(__file__).resolve().parent.parent / "plugins"


def load(path):
    spec = importlib.util.spec_from_file_location(Path(path).stem, PLUGINS / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


review = load("pr-review/skills/pr-review/scripts/review.py")
merge_state = load("merge-check/skills/merge-check/scripts/merge_state.py")

ME = {"login": "me"}
LENGTHS = {"SHA-1": 40, "SHA-256": 64}


def a_review(body, commit, association="OWNER"):
    return {
        "state": "COMMENTED",
        "body": "",
        "author": ME,
        "authorAssociation": association,
        "commit": {"oid": commit},
        "comments": {"totalCount": 1, "nodes": [{"body": body, "replyTo": None}]},
        "submittedAt": "2026-01-01T00:00:00Z",
        "url": "https://github.com/o/r/pull/1",
    }


def refuse_lookup(user):
    raise AssertionError(f"looked up {user}")


class ShaFormatTest(unittest.TestCase):
    def test_full_sha_is_accepted(self):
        for name, length in LENGTHS.items():
            with self.subTest(name):
                self.assertEqual(review.full_sha("a" * length), "a" * length)

    def test_other_values_are_refused(self):
        for value in ("a" * 39, "a" * 41, "a" * 63, "a" * 65, "g" * 40, "a" * 40 + "\n", ""):
            with self.subTest(value), self.assertRaises(argparse.ArgumentTypeError):
                review.full_sha(value)

    def test_review_reads_the_marker_it_writes(self):
        for name, length in LENGTHS.items():
            for reviewed in (None, "b" * length):
                with self.subTest(name, reviewed=reviewed):
                    body = review.with_marker("Wrong result.", "a" * length, "open", reviewed)
                    found = review.marker({"author": ME, "body": body}, "me")
                    self.assertEqual(found.groups(), ("a" * length, "open", reviewed))

    def test_merge_check_recognizes_a_pr_review(self):
        for name, length in LENGTHS.items():
            with self.subTest(name):
                head = "b" * length
                body = review.with_marker("Wrong result.", "a" * length, "open", head)
                [found] = merge_state.reviewers(
                    [a_review(body, "a" * length)], head, "other", refuse_lookup
                )
                self.assertEqual((found["by"], found["on_head"]), ("pr-review", True))

    def test_both_scripts_use_the_last_marker_of_a_comment(self):
        head, covered = "b" * 40, "a" * 40
        quoted = review.with_marker("Still wrong.", "c" * 64, "open")
        body = review.with_marker(quoted, head, "open", covered)
        comment = {"author": ME, "body": body}
        [found] = merge_state.reviewers([a_review(body, head)], head, "other", refuse_lookup)
        self.assertEqual(review.marker(comment, "me").group(3), covered)
        self.assertEqual((found["commit"], found["on_head"]), (covered, False))


class ClaimTest(unittest.TestCase):
    def reviewed_by(self, association, may_write, pr_author="other"):
        body = review.with_marker("Wrong result.", "a" * 40, "open", "a" * 40)
        [found] = merge_state.reviewers(
            [a_review(body, "a" * 40, association)], "a" * 40, pr_author, may_write
        )
        return found["by"], found["can_write"], found["is_pr_author"]

    def test_write_access_decides_for_everyone_but_the_owner(self):
        self.assertEqual(self.reviewed_by("OWNER", refuse_lookup), ("pr-review", True, False))
        for access in (True, False, None):
            with self.subTest(access):
                found = self.reviewed_by("COLLABORATOR", lambda user, access=access: access)
                self.assertEqual(found, ("pr-review", access, False))

    def test_the_pr_author_is_named(self):
        self.assertEqual(self.reviewed_by("OWNER", refuse_lookup, "me")[2], True)

    def test_a_review_without_a_marker_makes_no_claim(self):
        [found] = merge_state.reviewers(
            [a_review("Looks good.", "a" * 40)], "a" * 40, "other", refuse_lookup
        )
        self.assertEqual(found["by"], "person")
        self.assertNotIn("can_write", found)


if __name__ == "__main__":
    unittest.main()
