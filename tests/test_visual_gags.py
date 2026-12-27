import json
import unittest

from app.visual_gags import compare, sample_windows, verdict


class SilentPilotTests(unittest.TestCase):
    def test_sampling(self):
        motion = [1.] * 12000
        motion[495:505] = [50.] * 10
        chosen = sample_windows(motion, [(40, 60)])
        self.assertEqual(chosen, sample_windows(motion, [(40, 60)]))
        self.assertEqual(sum(r["arm"] == "motion" for r in chosen), 8)
        times = sorted(r["start"] for r in chosen)
        self.assertTrue(all(b-a >= 18 for a, b in zip(times, times[1:])))
        self.assertTrue(all(t+6 <= 35 or t >= 65 for t in times))
        self.assertEqual(len(times), 16)

    def test_short_input(self):
        with self.assertRaises(ValueError):
            sample_windows([1.] * 300, [])

    def test_no_truncation_or_imaginary_timing(self):
        v = dict(score=2, start=1, payoff=4, before="a", after="b")
        self.assertEqual(verdict(dict(answer=json.dumps(v), reached_limit=False)), v)
        self.assertIsNone(verdict(dict(answer=json.dumps(v), reached_limit=True)))
        for patch in (dict(payoff=6), dict(start=5), dict(score=False), dict(score=0)):
            self.assertIsNone(verdict(dict(answer=json.dumps(v | patch), reached_limit=False)))
        self.assertIsNone(verdict(dict(answer="?", reached_limit=False)))

    def test_same_budget_and_missing_labels(self):
        rows = [dict(change=i) for i in range(16)]
        labels = [True]*5 + [False]*11
        scores = [3]*5 + [0]*11
        result = compare(rows, scores, labels)
        self.assertEqual((result["motion_top5"], result["visual_top5"]), (0, 5))
        scores[1] = None
        labels[2] = None
        result = compare(rows, scores, labels)
        self.assertIsNone(result["motion_top5"])
        self.assertEqual((result["invalid"], result["missing"], result["missed"]), (1, 1, 0))
