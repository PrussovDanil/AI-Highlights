import unittest

from app.profile_eval import summarize


class ProfileEvalTests(unittest.TestCase):
    def setUp(self):
        self.ref = dict(high=[1, 2], low=[3], controls=[2, 3])
        self.rows = [dict(clip=i, game_profile="test", options=["hit", "miss", "other"],
                          answer=a) for i, a in [(3, "A"), (1, "D"), (2, "?")]]

    def test_flags_are_not_humor_or_ground_truth(self):
        stats = summarize(self.ref, self.rows, "test")
        self.assertEqual(stats["controls"], dict(total=2, flagged=1, invalid=1))
        self.assertEqual(stats["high"]["flagged"], 0)
        self.assertEqual(stats["low"]["flagged"], 1)

    def test_reject_unmatched_results(self):
        for rows in (self.rows[:-1], self.rows * 2, [*self.rows[:2], dict(self.rows[2], clip=8)]):
            with self.assertRaises(ValueError):
                summarize(self.ref, rows, "test")
        with self.assertRaises(ValueError):
            summarize(self.ref, self.rows, "wrong")
        with self.assertRaises(ValueError):
            summarize(dict(self.ref, low=[2, 3]), self.rows, "test")

    def test_skipped_scene_is_not_a_model_response(self):
        self.rows[0].update(answer=None, checked=False)
        stats = summarize(self.ref, self.rows, "test")
        self.assertEqual(stats["low"], dict(total=1, flagged=0, invalid=0))
