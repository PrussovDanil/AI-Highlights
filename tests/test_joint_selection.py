import unittest

from app.dual_preference import fit, predict, vector
from app.joint_selection import context_features, joint_order
from app.preference_model import NAMES


class JointTests(unittest.TestCase):
    def test_shared_first(self):
        self.assertEqual(joint_order([4, 3, 2, 1], [1, 3, 4, 2], 2)[0], 1)
        self.assertEqual(joint_order([1, 1], [1, 1], 1), [0, 1])
        with self.assertRaises(ValueError):
            joint_order([2], [], 1)

    def test_context(self):
        scene = dict(start=1, end=8, peak=5)
        lines = [dict(role="microphone", start=2, end=4, text="Вопрос?"),
                 dict(role="discord", start=6, end=9, text="Ответ")]
        self.assertEqual(context_features(scene, lines, [], .1), [0, 0, 3, 3, 1])
        with self.assertRaises(ValueError):
            context_features(dict(scene, peak=9), lines, [], .1)

    def test_context_model(self):
        rows = [dict(x=vector([0]*len(NAMES), []), context_x=[i]*5, humor=4, edit=i+1)
                for i in range(8)]
        m = fit(rows, context=True)
        p = predict(m, rows)
        self.assertGreater(p[-1]["typed"]["edit"], p[0]["typed"]["edit"])
        with self.assertRaises(ValueError):
            predict(m, [dict(x=rows[0]["x"])])
