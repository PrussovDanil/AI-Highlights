import unittest

from app.blind_review import compare, draw


class BlindTests(unittest.TestCase):
    scenes = [dict(start=i*3, end=i*3+2, peak=i*3+1, score=30-i) for i in range(30)]

    def test_disjoint(self):
        scores = list(range(30))
        key = draw(self.scenes, scores, 1)
        self.assertEqual(key, draw(self.scenes, scores, 1))
        self.assertEqual({r["index"] for r in key}, set(range(10)) | set(range(20, 30)))
        self.assertNotEqual([r["index"] for r in key], sorted(r["index"] for r in key))
        reviews = [dict(r, edit=7 if r["index"] < 10 else 5, humor=4) for r in key]
        result = compare(key, reviews)
        self.assertEqual(result["baseline"]["edit"]["hits"], 10)
        self.assertEqual(result["personal"]["edit"]["hits"], 0)
        self.assertEqual(result["personal"]["edit"]["reserve"], 10)
        self.assertNotIn("reserve", result["personal"]["humor"])
        with self.assertRaises(ValueError):
            compare(key, reviews[::-1])

    def test_shared_and_extras(self):
        key = draw(self.scenes, [r["score"] for r in self.scenes], 2)
        self.assertEqual(len({r["index"] for r in key}), 20)
        reviews = [dict(r, edit=8 if r["index"] < 10 else 1, humor=3) for r in key]
        result = compare(key, reviews)
        self.assertEqual(result["baseline"], result["personal"])
        self.assertEqual(result["personal"]["edit"]["average"], 8)
        next(r for r in reviews if r["index"] == 1)["edit"] = None
        with self.assertRaises(ValueError):
            compare(key, reviews)

    def test_invalid(self):
        for rows in [self.scenes[:19], self.scenes + self.scenes[:1]]:
            with self.assertRaises(ValueError):
                draw(rows, [1]*len(rows), 1)
        with self.assertRaises(ValueError):
            draw(self.scenes, [float("nan")]*30, 1)
