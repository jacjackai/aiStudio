#!/usr/bin/env python3
"""Regression tests for collab_review (no network, no gh).

Run: python3 test_collab_review.py   (stdlib unittest)
Covers the gh argument builders of both subcommands: commit status must
target /statuses/{sha}; inline comments must carry integer line + side +
commit_id. Body/file input and repo resolution are checked too.
"""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("collab_review", HERE / "collab_review.py")
cr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cr)


class StatusArgs(unittest.TestCase):
    def test_status_targets_commit_status_endpoint(self):
        args = cr.build_status_args("o/r", "abc123", "success", "dev-collab/verify", "all green")
        self.assertEqual(args[:4], ["api", "-X", "POST", "repos/o/r/statuses/abc123"])
        self.assertIn("state=success", args)
        self.assertIn("context=dev-collab/verify", args)
        self.assertIn("description=all green", args)

    def test_status_target_url_optional(self):
        args = cr.build_status_args("o/r", "abc", "failure", "ctx", "bad", "https://ci/1")
        self.assertIn("target_url=https://ci/1", args)
        without = cr.build_status_args("o/r", "abc", "failure", "ctx", "bad")
        self.assertFalse(any(a.startswith("target_url=") for a in without))


class ReviewCommentArgs(unittest.TestCase):
    def test_inline_comment_shape(self):
        args = cr.build_review_comment_args("o/r", 7, "deadbeef", "src/x.py", 42, "RIGHT", "P1: fix")
        self.assertEqual(args[:4], ["api", "-X", "POST", "repos/o/r/pulls/7/comments"])
        self.assertIn("line=42", args)
        self.assertIn("side=RIGHT", args)
        self.assertIn("path=src/x.py", args)
        self.assertIn("commit_id=deadbeef", args)
        self.assertIn("body=P1: fix", args)

    def test_inline_comment_left_side(self):
        args = cr.build_review_comment_args("o/r", 7, "sha", "f", 1, "LEFT", "why")
        self.assertIn("side=LEFT", args)


class Inputs(unittest.TestCase):
    def test_body_or_file_required(self):
        class A:
            body = None
            body_file = None
        body, err = cr.read_body(A())
        self.assertIsNone(body)
        self.assertIn("--body", err)

    def test_repo_flag_wins(self):
        class A:
            repo = "o/r"
            config = None
        self.assertEqual(cr.resolve_repo(A()), ("o/r", None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
