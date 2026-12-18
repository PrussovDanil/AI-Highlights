import json
import unittest

from app.recording_model import BASE, STYLES, evaluate, train


class RecordingModelTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(source=i, rating=r, x=[i]*len(BASE), voice=[.2]*6)
                     for i, r in enumerate([1, 7, 5], 1)]
        self.samples = [(1, k, [i/3]*6) for i, k in enumerate(STYLES)]

    def test_source_isolation(self):
        model = train(self.rows, self.samples, 3)
        self.rows[-1].update(rating=10, x=[999]*len(BASE))
        again = train(self.rows, self.samples + [(3, "dark", [1]*6)], 3)
        self.assertEqual(model, again)
        self.assertEqual(model["rated"], 2)
        self.assertEqual(model["examples"], 3)
        with self.assertRaises(ValueError):
            evaluate(model, self.rows)

    def test_no_rating_and_roundtrip(self):
        self.rows.append(dict(source=1, rating=None))
        for samples in [[], self.samples]:
            model = train(self.rows, samples, 3)
            test = [dict(self.rows[2], voice=None)]
            self.assertEqual(model["rated"], 2)
            self.assertEqual(evaluate(model, test),
                             evaluate(json.loads(json.dumps(model)), test))

    def test_malformed_features(self):
        with self.assertRaises(ValueError):
            train(self.rows, self.samples + [(1, "dark", [1])], 3)
        model = train(self.rows, self.samples, 3)
        for change in [dict(x=[]), dict(voice=[float("nan")]*6)]:
            with self.assertRaises(ValueError):
                evaluate(model, [dict(self.rows[2], **change)])
