import unittest

from app.edit_coverage import compare
from app.reaction_review import reactions


def cut(t, a, b, n=1):
    return dict(start=t, end=t+10, a=a, b=b, source=n, enabled=True, exact=True, track="v1")


class CoverageTests(unittest.TestCase):
    def test_union_and_hold(self):
        t = dict(start=0, fps=10, items=[cut(0, 0, 10), cut(10, 10, 10), cut(20, 20, 10)])
        row, = compare(t, {1: [dict(start=0, end=1.5), dict(start=1, end=2)]})
        self.assertEqual(row["length"], 2)
        self.assertEqual(row["covered"], 2)
        self.assertEqual(row["match"]["rank"], 1)

    def test_no_duplicate_assignment_or_cross_source(self):
        t = dict(start=0, fps=10, items=[cut(0, 0, 10), cut(10, 0, 10, 2), cut(20, 0, 10)])
        a, b, c = compare(t, {1: [dict(start=0, end=1)], 2: []})
        self.assertEqual(a["match"]["iou"], 1)
        self.assertIsNone(b["match"])
        self.assertIsNone(c["match"])

    def test_reaction_in_gap(self):
        a = dict(start=1, end=1.5, role="microphone", text="О!")
        b = dict(start=2, end=3, role="microphone", text="Как красиво!")
        self.assertEqual(reactions([a, b], [], 4), [dict(start=0, end=4, peak=2, role="microphone")])
        self.assertFalse(reactions([a, b], [dict(start=2, end=4)], 4))
        self.assertFalse(reactions([a, dict(b, role="discord")], [], 4))
        self.assertFalse(reactions([a, dict(b, review=True)], [], 4))
        self.assertFalse(reactions([a, dict(b, start=5, end=6)], [], 7))
