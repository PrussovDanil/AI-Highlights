import unittest

from app.edit_classifier import held_out_scores


class EditClassifierTests(unittest.TestCase):
    def test_held_out_labels_cannot_change_predictions(self):
        x = [[0], [1], [2], [3], [4], [5]]
        r = ["a", "b", "c"] * 2
        y = [False, False, False, True, True, True]
        first = held_out_scores(x, y, r)
        y[0], y[3] = True, False
        self.assertEqual(first[::3], held_out_scores(x, y, r)[::3])
        self.assertLess(first[0], first[3])
        x[3] = [500]
        self.assertEqual(first[0], held_out_scores(x, y, r)[0])

    def test_constant_and_single_class(self):
        self.assertEqual(held_out_scores([[1], [1], [1]], [True, False, False],
                                         ["a", "b", "b"]), [0.25, 2/3, 2/3])

    def test_invalid_inputs(self):
        for x, y, r in [([[0]], [True], ["a"]), ([[1], [2]], [None, True], ["a", "b"]),
                        ([[1], [float("nan")]], [True, False], ["a", "b"])]:
            with self.assertRaises(ValueError):
                held_out_scores(x, y, r)
