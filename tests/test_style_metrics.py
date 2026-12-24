import unittest

from app.style_metrics import internal_pauses


class PauseTests(unittest.TestCase):
    def test_overlap_nested_and_unsorted(self):
        spans = [(4, 5), (1, 3), (1.2, 1.4), (2, 3.5)]
        self.assertEqual(internal_pauses(spans, 0, 7), [(3.5, 4)])

    def test_clip_ignore_empty_and_short(self):
        spans = [(-1, 1), (1, 2), (2.25, 3), (4, 4), (6, 9)]
        self.assertEqual(internal_pauses(spans, 0, 7), [(3, 6)])
        self.assertEqual(internal_pauses(spans, 4, 6), [])
        self.assertEqual(internal_pauses([], 0, 1), [])

    def test_invalid_values(self):
        for args in [([], 2, 1), ([], 0, 1, -1), ([(3, 2)], 0, 1),
                     ([(0, float("nan"))], 0, 1), ([], 0, float("inf"))]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                internal_pauses(*args)
