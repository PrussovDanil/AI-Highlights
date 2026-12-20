import unittest

from app.edit_style import analyze


def clip(start, a, b, source=1, track="v1"):
    return dict(start=start, end=start+10, a=a, b=b, exact=source is not None,
                source=source, track=track, enabled=True)


class StyleTests(unittest.TestCase):
    def test_reverse_loop_and_detached_extra(self):
        items = [clip(100, 20, 30), clip(110, 30, 40), clip(120, 200, 210),
                 clip(130, 209, 199), clip(140, 200, 210), clip(300, 0, 10),
                 clip(100, 20, 30, track="v2")]
        result = analyze(dict(start=100, fps=10, items=items[::-1]))
        self.assertEqual(result["lengths"], [2])
        self.assertEqual(result["repeat_count"], 3)
        self.assertEqual(result["detached"], 1)
        self.assertEqual(result["v1_seconds"], 5)

    def test_breaks_and_ignored_media(self):
        items = [clip(0, 0, 10), clip(10, 30, 40), clip(20, 40, 50, 2),
                 clip(30, None, None, None), clip(40, 50, 60, 2)]
        data = dict(start=0, fps=10, items=items)
        self.assertEqual(analyze(data)["lengths"], [2, 1, 1])
        self.assertEqual(analyze(data, gap_seconds=1)["sequences"], 4)
        with self.assertRaises(ValueError):
            analyze(data, gap_seconds=-1)

    def test_no_footage(self):
        data = dict(start=0, fps=10, items=[clip(0, None, None, None)])
        self.assertIsNone(analyze(data)["sequence_median"])
