import unittest

from app.humor_reactions import reaction, fuse


class ReactionTests(unittest.TestCase):
    row = dict(position=1, start=2, peak=7, end=10, baseline=12, priority=22,
               prediction=dict(line=2, method="подкол"))
    lines = [dict(start=3, end=4, role="discord", text="вопрос"),
             dict(start=4, end=6, role="microphone", text="ответ")]
    laugh = dict(category="laughter", role="discord", peak=7, score=.2)

    def test_turn_mapping_and_duplicate(self):
        lines = self.lines + [dict(self.lines[0], review=True)]
        data = reaction(self.row, lines, [self.laugh, self.laugh], .1)
        self.assertEqual(data["delays"], {"discord": 1})
        self.assertTrue(data["exchange"])
        self.assertEqual(data["bonus"], 8)
        both = [self.laugh, dict(self.laugh, role="microphone")]
        self.assertEqual(reaction(self.row, lines, both, .1)["bonus"], 10)

    def test_filter(self):
        events = [dict(self.laugh, **change) for change in (
            dict(role="game"), dict(category="gasp"), dict(peak=5.9), dict(peak=10),
            dict(feedback="rejected"), dict(feedback="uncertain"), dict(score=.04))]
        self.assertFalse(reaction(self.row, self.lines, events, .1)["bonus"])
        with self.assertRaises(ValueError):
            reaction(dict(self.row, prediction=dict(line=3)), self.lines, events, .1)
        unknown = dict(self.row, prediction=dict(line=0))
        self.assertFalse(reaction(unknown, self.lines, [self.laugh], .1)["bonus"])

    def test_orders(self):
        args = ([self.row], self.lines, [self.laugh], .1)
        self.assertEqual(fuse(*args)[0]["priority"], 20)
        self.assertEqual(fuse(*args, include_rating=True)[0]["priority"], 30)
        self.assertEqual(self.row["priority"], 22)
