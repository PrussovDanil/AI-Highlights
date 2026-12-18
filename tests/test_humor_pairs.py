import unittest

from app.humor_pairs import compare


class PairTests(unittest.TestCase):
    texts = [["низкая"], ["высокая"], ["один"], ["два"], []]
    train = {0: 1, 1: 7}

    def test_reversal_and_blinding(self):
        calls = []

        def chat(prompt, data, schema):
            calls.append(data)
            return {"winner": "A" if data["A"] == ["один"] else "B"}

        result = compare(chat, 2, 3, self.texts, self.train)
        self.assertEqual(result["winner"], 2)
        self.assertEqual(calls, [
            {"примеры": [["высокая", "низкая"]], "A": ["один"], "B": ["два"]},
            {"примеры": [["высокая", "низкая"]], "A": ["два"], "B": ["один"]}])

    def test_position_bias(self):
        for key in "AB":
            result = compare(lambda *args: {"winner": key}, 2, 3, self.texts, self.train)
            self.assertIsNone(result["winner"])
            self.assertEqual(set(result["votes"]), {2, 3})

    def test_abstain(self):
        for b, train in [(4, self.train), (3, {}), (3, {0: 2, 1: 3})]:
            self.assertFalse(compare(self.fail, 2, b, self.texts, train)["votes"])

    def test_invalid(self):
        for a, b in [(2, 2), (1, 2), (2, 0), (-1, 3), (2, 5)]:
            with self.assertRaises(ValueError):
                compare(self.fail, a, b, self.texts, self.train)
        with self.assertRaises(ValueError):
            compare(lambda *args: {"winner": "C"}, 2, 3, self.texts, self.train)

    def test_pairs_disjoint(self):
        from app.humor_pairs import validation_pairs

        rows = [dict(peak=i) for i in range(11)]
        labels = {i: i + 1 for i in range(10)}
        pairs = list(validation_pairs(rows, labels, 12))
        seen = set()
        for slot, a, b, training in pairs:
            self.assertFalse({a, b} & (seen | training.keys()))
            self.assertTrue(all(int(i*5/12) != slot for i in training))
            seen.update([a, b])
        self.assertEqual(len(seen), 8)
        self.assertFalse(list(validation_pairs(rows, dict.fromkeys(labels, 5), 12)))

    def test_classify_first(self):
        from app.humor_pairs import compare_with_context

        def chat(prompt, data, schema):
            self.assertEqual(data["примеры"], [{"лучше": "высокая", "хуже": "низкая"}])
            self.assertNotIn("первый", prompt)
            return dict(A="подкол", B="контраст", winner="A")

        reply = compare_with_context(chat, 2, 3, self.texts, self.train)
        self.assertEqual(len(reply["observations"]), 2)
        self.assertIsNone(reply["winner"])
        with self.assertRaises(ValueError):
            compare_with_context(lambda *args: {}, 2, 3, self.texts, self.train)
