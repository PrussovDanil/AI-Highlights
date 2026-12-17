import unittest

from app.color_study import evaluate, features, intervals, train


class ColorStudyTests(unittest.TestCase):
    def test_source_clock_and_exclusions(self):
        def row(a, b, color="Tan", source=1, enabled=True):
            return dict(source=source, enabled=enabled, a=a, b=b, color=color)

        rows = [row(60, 0), row(60, 120), row(120, 120), row(120, 180, "Apricot"),
                row(180, 240, "Lime"), row(180, 240, "Brown"), row(240, 300, source=2),
                row(300, 360, enabled=False), row(360, 420, "Brown")]
        self.assertEqual(intervals([dict(rows=rows)] * 2, 1, 60),
                         [(0., 2., "dialogue"), (6., 7., "dark")])

    def test_speech_and_laughter_boundaries(self):
        line = dict(role="discord", start=0, end=2, text="Hey?")
        event = dict(category="laughter", peak=2, score=.8)
        self.assertIsNone(features(0, 1, [line], [event]))
        self.assertEqual(features(1, 2, [line], [event]), (0, .25, 1, 0, 0, 0))
        self.assertIsNone(features(0, 2, [dict(line, review=["timing"])], []))

    def test_training_and_baseline(self):
        rows = [(k, (i / 3,) * 6) for i, k in enumerate(["dialogue", "calm", "dark"])]
        with self.assertRaises(ValueError):
            train(rows[:2])
        model = train(rows)
        metrics = evaluate(model, rows)
        self.assertEqual(metrics["correct"], 3)
        self.assertEqual(metrics["balanced"], 1)
        self.assertEqual(metrics["baseline"], 1)

    def test_voice_cannot_add_sensitive_label_or_override_abstention(self):
        from app.color_study import combine
        model = {"calm": (0,) * 6, "dialogue": (1,) * 6, "dark": (.8,) * 6}
        self.assertEqual(combine(model, model["dark"], "dialogue"), "dialogue")
        self.assertEqual(combine(model, model["calm"], "unknown"), "unknown")
        self.assertEqual(combine(model, model["calm"], "dark"), "dark")
        self.assertEqual(combine(model, None, "dialogue"), "dialogue")
        with self.assertRaises(ValueError):
            combine(model, (float("nan"),) * 6, "dialogue")
