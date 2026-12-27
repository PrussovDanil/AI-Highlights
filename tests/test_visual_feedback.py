import json
import unittest

from app.visual_gags import comparison, inspect_answer, verdict


class VisualFeedbackTests(unittest.TestCase):
    rows = [dict(change=i, arm="motion" if i >= 8 else "random") for i in range(16)]

    def answer(self, score, start, payoff):
        return dict(answer=json.dumps(dict(score=score, start=start, payoff=payoff,
                                           before="a", after="a")), reached_limit=False)

    def test_only_secondary_score_recovered(self):
        for b in [0, 5]:
            r = self.answer(1, 0, b)
            self.assertIsNone(verdict(r))
            self.assertEqual(inspect_answer(r), dict(score=1, issue="unexpected_times", unchanged=True))
            self.assertIsNone(verdict(r))

    def test_invalid_remains_unknown(self):
        for r in [self.answer(2, 4, 1), self.answer(1, 0, 6), self.answer(1, -1, 3),
                  self.answer(True, 0, 1), dict(self.answer(1, 0, 0), reached_limit=True)]:
            self.assertIsNone(inspect_answer(r)["score"])

    def test_partial_and_undefined(self):
        result = comparison(self.rows, [None, 3] + [1]*14, [True, None] + [False]*14)
        self.assertEqual(result["evaluated"], 14)
        self.assertEqual(result["tn"], 14)
        for field in ("precision", "recall", "top5", "motion_top5", "visual_top5"):
            self.assertIsNone(result[field])
        self.assertEqual(result["false_positives"], [])
        self.assertEqual(result["misses"], [])

    def test_ties_and_errors(self):
        result = comparison(self.rows, [3, 1]+[2]*14, [False, True]+[True]*14)
        self.assertEqual(result["top5"]["visual"], [1, 16, 15, 14, 13])
        self.assertEqual(result["top5"]["tied_at_cutoff"], 14)
        self.assertEqual(result["top5"]["selected_from_tie"], 4)
        self.assertEqual(result["top5"]["overlap"], 4)
        self.assertEqual(result["false_positives"], [1])
        self.assertEqual(result["misses"], [2])
        self.assertEqual(result["by_arm"]["motion"]["tp"], 8)
        self.assertEqual(result["visual_top5"], 4)
        self.assertEqual(result["motion_top5"], 5)
        self.assertAlmostEqual(result["recall"], 14/15)
        self.assertAlmostEqual(result["precision"], 14/15)
