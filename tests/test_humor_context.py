import unittest

from app.humor_context import review_groups
from app.settings import Laughter


def laugh(t, role="microphone", score=0.2):
    return dict(peak=t, role=role, score=score, category="laughter")


def line(t, text):
    return dict(start=t, end=t+1, role="discord", text=text)


class ContextTests(unittest.TestCase):
    def groups(self, speech, events):
        return review_groups(speech, events, 1, 30, Laughter())

    def test_late_response_and_credit(self):
        lines = [line(4, "Ты уверен?"), line(10, "Субтитры сделал Nobody"),
                 line(15, "Только до этого момента.")]
        group, = self.groups(lines, [laugh(10)])
        self.assertEqual(group["end"], 16)
        self.assertEqual(len(group["beats"][0]["dialogue"]), 2)
        self.assertFalse(group["priority"])

    def test_merge_context_keep_beats(self):
        group, = self.groups([line(12, "Ладно")], [laugh(17), laugh(10), laugh(10)])
        self.assertEqual([b["first"] for b in group["beats"]], [10, 17])
        self.assertFalse(group["priority"])

    def test_separate_and_sustained(self):
        a, b = self.groups([], [laugh(2), laugh(5), laugh(29)])
        self.assertTrue(a["priority"])
        self.assertFalse(b["priority"])
        self.assertEqual((a["start"], b["end"]), (1, 30))

    def test_distinct_tracks(self):
        group, = self.groups([], [laugh(10), laugh(10, "discord")])
        self.assertTrue(group["beats"][0]["shared"])
        self.assertTrue(group["priority"])

    def test_thresholds_and_clip_limits(self):
        self.assertEqual(self.groups([], [laugh(0), laugh(30), laugh(10, "game"),
                                          laugh(4, score=0.09)]), [])
        self.assertEqual(len(self.groups([], [laugh(10, score=0.1)])), 1)

    def test_corrections_without_laughter(self):
        lines = [line(3, "Беру бананы"), line(5, "Бараны, а не бананы"),
                 line(20, "Это ракета"), line(22, "Карета, а не ракета")]
        groups = self.groups(lines, [])
        self.assertEqual(len(groups), 2)
        self.assertTrue(all(x["priority"] for x in groups))
        self.assertEqual(self.groups(lines[1:2], []), [])

    def test_bad_intervals(self):
        for end in (1, 122, float("nan")):
            with self.assertRaises(ValueError):
                review_groups([], [], 1, end, Laughter())
        with self.assertRaises(ValueError):
            self.groups([], [laugh(3, score=2)])
