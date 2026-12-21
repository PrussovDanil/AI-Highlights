import unittest

from app.scene_links import join_related


class SceneLinksTest(unittest.TestCase):
    def setUp(self):
        self.a = dict(start=0, end=30, peak=23, score=5, source="a", lines=[])
        self.b = dict(start=37, end=59, peak=45, score=7, source="a", lines=[])
        self.lines = [
            dict(start=29, end=33, text="Что выпало? Картошка!", role="microphone"),
            dict(start=30, end=31, text="Что?", role="discord"),
            dict(start=35, end=38, text="Ого!", role="discord"),
        ]

    def test_bridge(self):
        scene, = join_related([self.b, self.a], self.lines[::-1] + self.lines)
        self.assertEqual(scene["lines"], self.lines)
        self.assertEqual(scene["parts"], [(0, 30, 23), (37, 59, 45)])
        self.assertEqual(scene["peak"], 45)
        self.assertEqual(self.a["lines"], [])
        self.assertEqual(self.b["start"], 37)

    def test_guards(self):
        for change in (dict(source="b"), dict(end=121), dict(start=39)):
            self.assertEqual(len(join_related([self.a, dict(self.b, **change)], self.lines)), 2)
        pair = [self.a, self.b]
        self.assertEqual(join_related(pair, self.lines, blocked=((31, 32),)), pair)
        for lines in ([], self.lines[:2], self.lines[:2]+[dict(self.lines[2], review=True)],
                      self.lines[:2]+[dict(self.lines[2], text="Кстати, привет")]):
            self.assertEqual(join_related(pair, lines), pair)

    def test_repeat(self):
        lines = [dict(self.lines[0], text="Потерял золотую картошку"),
                 dict(self.lines[2], start=37, text="Нашёл золотую картошку")]
        self.assertEqual(len(join_related([self.a, dict(self.b, end=120)], lines)), 1)
        lines[1]["text"] = "Нашёл картошку"
        self.assertEqual(len(join_related([self.a, self.b], lines)), 2)
