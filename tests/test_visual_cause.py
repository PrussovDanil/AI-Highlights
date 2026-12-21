import unittest
from unittest.mock import patch
from pathlib import Path

from app.visual_cause import attach, observe, window


class VisualCauseTest(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(window(5, 15, 6), 5)
        self.assertEqual(window(5, 15, 14), 9)
        with self.assertRaises(ValueError):
            window(5, 9, 6)

    @patch("app.visual_cause.time.sleep")
    def test_agreement_is_not_causality(self, sleep):
        replies = iter(["B", "E"])
        votes = observe(Path("test.rgb"), lambda *args: {"answer": next(replies)}, lambda: None)
        result = attach(dict(onset=5), votes, 1)
        self.assertEqual(result["visual"]["event"], "attack")
        self.assertFalse(result["visual"]["cause_confirmed"])

    def test_abstention(self):
        self.assertEqual(attach(dict(onset=4), ["death", "attack"], 0)["visual"]["event"], "unknown")
        with self.assertRaises(ValueError):
            attach(dict(onset=10), ["death", "death"], 0)
