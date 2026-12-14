import unittest
from reference import REQUIRED, validate, review_errors, source_checks


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.review = "Reference revision `RabbitDot@" + "a"*40 + "`\nReviewed tree `abc`\n"
        self.review += "\n".join(
            f"| {name} | auth.py | auth.py | none | unchanged | compared source | tests/test_accounts.py |"
            for name in sorted(REQUIRED))

    def test_complete(self):
        self.assertEqual(validate(self.review, "abc", ""), [])

    def test_missing_stale_and_unapproved(self):
        for review in ("", self.review.replace("abc", "old"), self.review.replace("Profile", "Something"),
                       self.review.replace("unchanged", "open"), self.review.replace("none", "extra"),
                       self.review.replace("unchanged", "approved"), self.review.replace("auth.py", "absent.py")):
            with self.subTest(review=review):
                self.assertTrue(validate(review, "abc", ""))

    def test_manual_zone_even_if_marked_unchanged(self):
        self.assertTrue(validate(self.review, "abc", '<input name="zone">'))

    def test_review_binding(self):
        record = """Reviewer: independent_review
Decision: pass
Source: source1
Comparison: comparison1
Open blockers: none"""
        self.assertFalse(review_errors(record, "source1", "comparison1"))
        self.assertTrue(review_errors("", "source1", "comparison1"))
        self.assertTrue(review_errors(record, "source2", "comparison1"))
        self.assertTrue(review_errors(record, "source1", "comparison2"))
        self.assertTrue(review_errors(record.replace("pass", "blocked"), "source1", "comparison1"))

    def test_unlisted_difference(self):
        changed = self.review.replace("none | unchanged | compared source", "settings | requested | User asked")
        self.assertTrue(validate(changed, "abc", ""))

    def test_shared_drift(self):
        from unittest.mock import patch
        from shared import shared_sources
        from pathlib import Path
        shared = shared_sources(Path("."), False)
        shared["login"] += "unexpected change"
        with patch("shared.shared_sources", return_value=shared):
            self.assertTrue(any("login" in e for e in source_checks()))
