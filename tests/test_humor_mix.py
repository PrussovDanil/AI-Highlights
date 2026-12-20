import unittest

from app.humor_mix import bonus, callbacks, diversify, pair_weights


class MixTests(unittest.TestCase):
    def test_pair_support_and_missing_tags(self):
        a = dict(tags=["Подкол", "Облом"], humor=8, edit=6)
        b = dict(tags=["Реакция"], humor=1, edit=2)
        self.assertEqual(pair_weights([a, a, b]), {})
        weights = pair_weights([a, a, a, b])
        self.assertGreater(bonus({"Подкол": .6, "Облом": .5}, weights), 0)
        self.assertEqual(bonus({"Облом": .5}, weights), 0)
        self.assertEqual(pair_weights([dict(tags=[])]), {})

    def test_two_reserves(self):
        rows = [dict(start=i*60, types={"a": 1}) for i in range(22)]
        rows[-1]["types"] = {"b": 1}
        order = list(range(len(rows)))
        ranked = diversify(order, rows)
        self.assertEqual(ranked[:18], order[:18])
        self.assertEqual(ranked[18], 21)
        self.assertEqual(sorted(ranked), order)

    def test_pointers_exclude_future_and_credits(self):
        scene = dict(start=200, end=210)
        line = dict(role="microphone", text="солнечный зайчик", start=202, end=204)
        earlier = dict(line, start=50, end=53)
        link, = callbacks([scene], [line, earlier])
        self.assertEqual((link["earlier"], link["response"]), (50, 202))
        for start in (1, 175, 215):
            self.assertEqual(callbacks([scene], [line, dict(earlier, start=start, end=start+2)]), [None])
        rows = [dict(r, text="Субтитры сделал TestName") for r in (earlier, line)]
        self.assertEqual(callbacks([scene], rows), [None])
