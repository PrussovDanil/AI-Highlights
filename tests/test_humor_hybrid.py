import unittest

from app.humor_hybrid import combine, opinion


class HybridTest(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(combine(3, 2), 0)
        self.assertEqual(combine(4.49, 0), 0)
        self.assertEqual(combine(4.5, 0), 1)
        self.assertEqual(combine(5.49, 2), 1)
        self.assertEqual(combine(5.5, 2), 2)
        self.assertEqual(combine(6.5, 0, require_reply=True), 2)
        with self.assertRaises(ValueError):
            combine(5, True)

    def test_requires_ordered_pair(self):
        for response in (None, dict(level=2, setup=2, turn=1),
                         dict(level=2, setup=0, turn=2), dict(level=1, setup=1, turn=2)):
            self.assertEqual(combine(6, 2, require_reply=True, reply=response), 1)
        self.assertEqual(combine(6, 2, require_reply=True,
                                 reply=dict(level=2, setup=1, turn=2)), 2)

    def test_blind_opinion(self):
        def row(group, text):
            return dict(recording=group, scene=dict(start=0, peak=3, end=5),
                        turns=[dict(role="discord", text=text, start=i, end=i+1)
                               for i in (1, 2)])
        rows = [row("x", "target"), row("x", "excluded"), dict(row("y", "example"), humor=8)]
        answer = dict(level=2, setup=1, turn=2)

        def chat(prompt, payload, schema):
            self.assertNotIn("excluded", str(payload))
            self.assertNotIn("target", str(payload["примеры"]))
            self.assertIn("example", str(payload["примеры"]))
            return answer

        self.assertEqual(opinion(chat, rows, 0), answer)
        answer["turn"] = 3
        with self.assertRaises(ValueError):
            opinion(chat, rows, 0)
        self.assertIsNone(opinion(chat, rows[:2], 0))
