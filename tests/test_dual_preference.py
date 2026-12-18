import json
import unittest

from app.dual_preference import fit, predict, validate, vector
from app.preference_model import NAMES


class DualTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(x=vector([i]*len(NAMES), ["слово"] if i else []),
                          humor=i+1, edit=10-i, block=i//2,
                          tags=["Подкол", "Сарказм"] if i%2 else [])
                     for i in range(8)]

    def test_holdout(self):
        expected = validate(self.rows)
        for r in self.rows[:2]:
            r.update(humor=10, edit=1, tags=["История"])
        self.assertEqual(expected[:2], validate(self.rows)[:2])

    def test_two_scales_and_reload(self):
        model = fit(self.rows)
        self.assertEqual(model["tagged"], 4)
        x = [dict(x=r["x"]) for r in self.rows]
        p = predict(json.loads(json.dumps(model)), x)
        self.assertEqual(p, predict(model, self.rows))
        self.assertLess(p[0]["typed"]["humor"], p[-1]["typed"]["humor"])
        self.assertGreater(p[0]["typed"]["edit"], p[-1]["typed"]["edit"])
        self.assertNotIn("слово", json.dumps(model, ensure_ascii=False))

    def test_missing_labels(self):
        rows = [dict(r, tags=[]) for r in self.rows]
        model = fit(rows)
        self.assertEqual(model["tagged"], 0)
        for p in predict(model, rows):
            self.assertEqual(p["plain"], p["typed"])

    def test_invalid(self):
        for change in [dict(humor=True), dict(edit=0), dict(tags=["Без шутки", "Подкол"]),
                       dict(tags=["тост"]), dict(x=[1])]:
            with self.assertRaises(ValueError):
                fit([dict(self.rows[0], **change)])
        with self.assertRaises(ValueError):
            validate(self.rows[:2])
        with self.assertRaises(ValueError):
            vector([float("nan")]*len(NAMES), [])
