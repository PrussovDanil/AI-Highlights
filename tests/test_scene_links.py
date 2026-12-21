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

    def test_recover_setup_after_ranking(self):
        from app.scene_links import restore_setups
        first = dict(start=18, end=21, role="discord", text="Мостик справа занят")
        reply = dict(start=38, end=43, role="microphone", text="Мостик справа освободился")
        prior = dict(self.a, start=16, peak=34, end=44, trusted_laugh=True, lines=[first])
        scene = dict(self.b, lines=[reply])
        restored, = restore_setups([scene], [prior])
        self.assertEqual((restored["start"], restored["original_start"]), (16, 37))
        self.assertEqual(restored["lines"], [first, reply])
        self.assertEqual(scene["lines"], [reply])
        self.assertEqual(restore_setups([scene], [prior], blocked=((20, 22),)), [scene])
        self.assertEqual(restore_setups([self.a, scene], [prior]), [self.a, scene])
        for change in (dict(source="b"), dict(peak=25), dict(trusted_laugh=False),
                       dict(lines=[dict(first, review=True)]),
                       dict(lines=[dict(first, text="Мостик свободен")])):
            self.assertEqual(restore_setups([scene], [dict(prior, **change)]), [scene])
        long = dict(scene, end=137)
        self.assertEqual(restore_setups([long], [prior]), [long])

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
