import unittest

from app.story_eval import Agreement, agreement


class StoryEvalTests(unittest.TestCase):
    def test_scope_and_order(self):
        rows = [("a", 9, 8), ("b", 7, 8), ("a", 6, 9)]
        for data in (rows, reversed(rows)):
            result = agreement(data, within_recording=False)
            self.assertEqual(result, Agreement(0, 1, 2))
            self.assertAlmostEqual(result.rate, 1 / 6)
        self.assertEqual(agreement(rows, within_recording=True), Agreement(0, 0, 1))

    def test_exclusions_and_zero_baseline(self):
        rows = [("a", 8, 1), ("a", 8, 2), ("a", None, 3), ("a", 7, None)]
        self.assertIsNone(agreement(rows, within_recording=False).rate)
        rows.append(("a", 6, 0))
        self.assertEqual(agreement(rows, within_recording=True).rate, 1)

    def test_bad_data(self):
        for row in [("", 7, 8), ("a", 0, 2), ("a", 8, float("nan"))]:
            with self.assertRaises(ValueError):
                agreement([row], within_recording=False)
