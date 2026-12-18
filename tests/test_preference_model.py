import json
import unittest

from app.preference_model import NAMES, features, fit, predict


class PreferenceTests(unittest.TestCase):
    def test_training_only_and_roundtrip(self):
        rows = [[i]+[0]*(len(NAMES)-1) for i in range(6)]
        model = fit(rows, [1, 3, 5, 6, 7, 8])
        self.assertEqual(model["center"][0], 2.5)
        scores = predict(json.loads(json.dumps(model)), rows)
        self.assertTrue(all(a < b for a, b in zip(scores, scores[1:])))
        self.assertAlmostEqual(predict(model, [rows[0]])[0], scores[0])

    def test_no_signal(self):
        row = [0]*len(NAMES)
        m = fit([row]*4, [5, 5, 5, 6])
        self.assertAlmostEqual(predict(m, [row])[0], .25)
        for labels in ([5, 5], [True, 7], [7], [0, 7]):
            with self.assertRaises(ValueError):
                fit([row]*2, labels)
        with self.assertRaises(ValueError):
            predict(dict(m, scale=row), [row])
        with self.assertRaises(ValueError):
            predict(m, [[float("nan")]*len(NAMES)])

    def test_audio(self):
        scene = dict(start=1, end=5, peak=3, score=50)
        lines = [dict(start=1, end=2, text="Что?", role="microphone")]
        laugh = dict(role="discord", category="laughter", start=2, end=4, peak=3, score=.3)
        events = [laugh, dict(laugh, start=3, peak=4, end=6),
                  dict(laugh, role="microphone", feedback="rejected"),
                  dict(laugh, role="game")]
        data = dict(zip(NAMES, features(scene, lines, events, .1)))
        self.assertEqual(data["laugh_tracks"], 1)
        self.assertEqual(data["laugh_seconds"], 3)
        self.assertEqual(data["other_laugh"], 1)
        self.assertEqual(data["question"], 1)

    def test_hidden_block(self):
        from app.preference_model import cross_validate

        scenes = [dict(peak=i) for i in range(11)]
        rows = [[i]*len(NAMES) for i in range(11)]
        labels = {i: 6 if i % 2 else 1 for i in range(10)}
        scores = cross_validate(scenes, rows, labels, 11)
        self.assertEqual(scores.keys(), labels.keys())
        labels[0] = 8
        self.assertEqual(scores[0], cross_validate(scenes, rows, labels, 11)[0])
