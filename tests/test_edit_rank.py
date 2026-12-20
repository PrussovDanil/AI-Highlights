import unittest

from app.edit_rank import order, similarity


class RankTest(unittest.TestCase):
    def setUp(self):
        self.train = [dict(source=1, signals=[i, 0], color=i == 0, final=i == 0)
                      for i in range(4)]
        self.test = [dict(source=2, signals=[i, 0], humor=6, edit=4) for i in (3, 1, 0)]

    def test_distinct_recordings(self):
        for invalid in ([], self.test, [dict(r, final=False) for r in self.train]):
            with self.assertRaises(ValueError):
                similarity(invalid, self.test, "final")

    def test_constant_columns_and_no_reference_leakage(self):
        scores = similarity(self.train, self.test, "color")
        self.assertEqual(scores[-1], 0)
        self.assertLess(scores[0], scores[1])
        changed = [dict(x, final=True, color=True, rating=10) for x in self.test]
        self.assertEqual(order(self.train, self.test), order(self.train, changed))

    def test_ties_preserve_order(self):
        self.assertEqual(order([], self.test, editorial=False), [0, 1, 2])
        with self.assertRaises(ValueError):
            order([], [dict(self.test[0], edit=float("nan"))], editorial=False)
