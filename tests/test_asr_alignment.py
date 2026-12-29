import unittest

from app.asr_alignment import missing_segments


class AlignmentTests(unittest.TestCase):
    def test_offset_and_boundary(self):
        intervals = [(62, 63), (60, 61), (61, 62)]
        self.assertEqual(missing_segments(intervals, [(1, 2)], offset=60, duration=3), [0, 1])
        self.assertEqual(missing_segments(intervals, [(1, 2)], offset=60, duration=3,
                                          tolerance=.25), [])

    def test_empty_and_overlapping(self):
        intervals = [(0, 1), (.5, 1.5)]
        self.assertEqual(missing_segments(intervals, [], offset=0, duration=2), [0, 1])
        self.assertEqual(missing_segments(intervals, [(.6, .8)], offset=0, duration=2), [])

    def test_invalid_times(self):
        for words in [[(0, 3)], [(1, 2), (0, 1)], [(0, float("nan"))], [(1, 1)]]:
            with self.assertRaises(ValueError):
                missing_segments([], words, offset=0, duration=2)
        with self.assertRaises(ValueError):
            missing_segments([(0, 1)], [], offset=2, duration=1)
        with self.assertRaises(ValueError):
            missing_segments([], [], offset=0, duration=1, tolerance=-1)
