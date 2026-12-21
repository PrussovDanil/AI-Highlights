import unittest

from app.humor_strength import beats, fit, predict, tier, validate


def sample(score=7):
    return dict(scene=dict(start=0, peak=8, end=12), x=[1]*11, context_x=[0]*5,
                humor=score, turns=[
                    dict(start=1, end=3, role="discord", text="Ты точно попадёшь?"),
                    dict(start=4, end=6, role="microphone", text="Промахнулся!")])


class StrengthTest(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual([tier(x) for x in (1, 3, 4, 6, 7, 10)], [0, 0, 1, 1, 2, 2])
        with self.assertRaises(ValueError):
            tier(11)

    def test_order_and_timing(self):
        row = sample()
        row["turns"].reverse()
        times = beats(row)
        self.assertEqual((times["setup"], times["contrast"], times["payoff"]), (1, 4, 8))
        row["scene"]["peak"] = 11
        self.assertNotIn("payoff", beats(row))
        row["turns"][0]["review"] = ["noise"]
        self.assertNotIn("setup", beats(row))

    def test_no_labels_required_and_ties(self):
        rows = [sample(i) for i in (1, 5, 8)]
        with self.assertRaises(ValueError):
            fit(rows[:2])
        model = fit(rows)
        query = sample()
        del query["humor"]
        self.assertEqual(predict(model, [query], margin=.1), [1])

    def test_recordings_held_out(self):
        rows = [dict(sample(i), recording=j) for i in (1, 5, 8) for j in (0, 1)]
        checks = []
        self.assertEqual(len(validate(rows, lambda: checks.append(True))), 6)
        self.assertEqual(len(checks), 2)
        rows[0]["humor"] = 7
        with self.assertRaises(ValueError):
            validate(rows, lambda: None)
