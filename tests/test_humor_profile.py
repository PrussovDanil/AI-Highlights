import unittest

from app.humor_profile import combine, dialogue, examples, predict, splits


class HumorTests(unittest.TestCase):
    def test_dialogue(self):
        scene = dict(start=1, peak=3, end=5)
        line = dict(role="microphone", start=2, end=3, text="да")
        lines = [dict(line, role="discord", start=3, end=4), line,
                 dict(line, review=True), dict(line, role="game"),
                 dict(line, start=5, end=6)]
        self.assertEqual(dialogue(scene, lines), ["М да", "Д да"])
        self.assertEqual(len(dialogue(scene, [line]*20)), 12)
        with self.assertRaises(ValueError):
            dialogue(dict(scene, end=122), [])

    def test_bands(self):
        texts = [["мимо"], ["утка"], ["гусь"], ["птица"], ["рыба"], ["утка"], ["утка"]]
        labels = dict(enumerate([1, 2, 4, 5, 6, 8]))
        self.assertEqual(examples(6, texts, labels), [1, 2, 3, 4, 5])
        with self.assertRaises(ValueError):
            examples(1, texts, labels)
        with self.assertRaises(ValueError):
            examples(6, texts, {1: True})

    def test_response(self):
        answer = dict(method="подкол", line=1, edit=1, score=7)
        def chat(prompt, payload, schema):
            self.assertEqual(payload["примеры"], [[5, "текст"]])
            return answer
        texts = [["текст"], ["сцена"], []]
        self.assertIsNone(predict(self.fail, 2, texts, {0: 5})["score"])
        self.assertEqual(predict(chat, 1, texts, {0: 5})["score"], 7)
        for key, value in [("line", 2), ("edit", True), ("score", 11), ("method", "")]:
            with self.assertRaises(ValueError):
                predict(lambda *args: dict(answer, **{key: value}), 1, texts, {0: 5})

    def test_splits(self):
        rows = [dict(peak=i) for i in range(10)]
        labels = {0: 7, 1: 2, 2: 4}
        parts = list(splits(rows, labels, 10))
        self.assertEqual(parts[0], (0, [0, 1], {2: 4}))
        self.assertEqual(parts[-1], (5, list(range(3, 10)), labels))
        with self.assertRaises(ValueError):
            list(splits(rows, labels, 9))

    def test_order(self):
        rows = [dict(position=1, priority=10), dict(position=2, priority=9)]
        replies = {1: dict(method="нужен экран", score=1),
                   2: dict(method="подкол", score=6, edit=2)}
        result = combine(rows, replies)
        self.assertEqual([r["priority"] for r in result], [16, 10])
        self.assertEqual(rows[1]["priority"], 9)
        with self.assertRaises(ValueError):
            combine(rows, {})

    def test_mask_before_ranking(self):
        from unittest.mock import patch
        from app.humor_profile import evaluate_block

        reviews = [{"rating": 2}, {"rating": 8}]
        with patch("app.review_rank.rerank", return_value=[dict(position=1, priority=9)]) as rank:
            reply = dict(score=None, examples=[1])
            evaluate_block([{}, {}], [], reviews, .1, [0], {1: reply})
            self.assertEqual(rank.call_args.args[2], [{"rating": None}, {"rating": 8}])
            self.assertEqual(reviews[0]["rating"], 2)
            with self.assertRaises(ValueError):
                evaluate_block([{}, {}], [], reviews, .1, [0], {1: dict(reply, examples=[0])})
