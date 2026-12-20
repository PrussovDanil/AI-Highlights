import unittest

from app.video_events import jobs, verdict


class EventTests(unittest.TestCase):
    def test_identical_prompt_across_conditions(self):
        tasks = jobs([[1, 2, "Smoke?", "a"], [2, 1, "Menu?", "b"]])
        self.assertEqual([n for _, n, _ in tasks], [1, 2, 1, 2])
        self.assertEqual(tasks[0][2], tasks[1][2])
        self.assertEqual(tasks[2][2], tasks[3][2])

    def test_reject_invalid_pairs(self):
        for rows in ([], [[1, 1, "x", ""]], [[1, "2", "x", ""]], [[1, 2, "", ""]]):
            with self.assertRaises(ValueError):
                jobs(rows)

    def test_unclear_is_not_no(self):
        self.assertEqual(verdict(" YES. A red flag"), "yes")
        self.assertEqual(verdict("No, not visible"), "no")
        for phrase in ("Unknown", "Nope", "Possibly yes", ""):
            self.assertEqual(verdict(phrase), "unknown")
