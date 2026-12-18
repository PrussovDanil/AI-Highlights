import unittest

from app.backwards import backwards


class BackwardsTests(unittest.TestCase):
    scene = dict(start=1, end=12)
    question = dict(role="discord", start=1, end=3, text="Ты начал записывать?")
    reply = dict(role="microphone", start=4, end=8, text="Нет, блефую. Позже",
                 words=[dict(start=4, end=5, word="Нет,"),
                        dict(start=5, end=5.8, word=" блефую."),
                        dict(start=5.8, end=8, word=" Позже")])
    peak = dict(peak=6, role="discord", score=.4, category="laughter")

    def test_cut_at_peak(self):
        lines = [self.reply, self.question]
        args = self.scene, lines, [self.peak, self.peak], .1
        item, = backwards(*args)
        self.assertEqual(item["answer"]["text"], "Нет, блефую.")
        self.assertTrue(item["answer"]["partial"])
        self.assertEqual(item["setup"]["text"], self.question["text"])
        self.assertIsNone(backwards(*args, partial=False)[0]["setup"])
        self.assertEqual(self.reply["end"], 8)

    def test_no_invented_text(self):
        for words in [None, [], [dict(start=3, end=5, word="Ошибка")]]:
            item, = backwards(self.scene, [dict(self.reply, words=words)], [self.peak], .1)
            self.assertIsNone(item["answer"])
        item, = backwards(self.scene, [self.question], [dict(self.peak, peak=11)], .1)
        self.assertEqual(item["link"], "unknown")

    def test_scope(self):
        events = [dict(self.peak, **v) for v in [dict(role="game"), dict(peak=12),
                  dict(peak=.5), dict(feedback="rejected"), dict(category="gasp")]]
        self.assertEqual(backwards(self.scene, [], events, .1), [])
        with self.assertRaises(ValueError):
            backwards(self.scene, [], events, 0)
